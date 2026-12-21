"""个人错题、课程资料、考前计划和本机接口，均使用临时档案。"""
import base64
import http.client
import io
import json
import os
import secrets
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode
from zipfile import ZipFile

from cuoti import access, app
from cuoti.core import db, llm, materials, study
from cuoti.core.kg import KnowledgeGraph
from cuoti.core.plan import get_plan, task_for_record
from cuoti.core.scheduler import grade_review

SUBJECT = "数据结构"
ARRAY, COMPLEXITY = "cs_ds_array", "cs_ds_complexity"


def slides():
    # 播放顺序为 2、3、1。中间一页没有可检索文字。
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr("ppt/presentation.xml", '<p xmlns:r="rel"><sldIdLst>' +
                   "".join(f'<sldId r:id="s{i}"/>' for i in (2, 3, 1)) + "</sldIdLst></p>")
        z.writestr("ppt/_rels/presentation.xml.rels", "<Relationships>" + "".join(
            f'<Relationship Id="s{i}" Type="rel/slide" Target="slides/slide{i}.xml"/>'
            for i in (1, 2, 3)) + "</Relationships>")
        for i, s in enumerate(("顺序表删除需要移动元素", "树的遍历", ""), 1):
            z.writestr(f"ppt/slides/slide{i}.xml", f"<slide><p><r><t>{s}</t></r></p></slide>")
    return {"name": "复习.pptx", "data": base64.b64encode(buf.getvalue()).decode()}


class StudyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, CUOTI_SEED_HISTORY="0", LLM_API_KEY="", CUOTI_WEB_SEARCH="0")
        env.start()
        self.addCleanup(env.stop)
        self.path = Path(tmp.name) / "test.db"
        db.init_db(self.path)
        self.c = db.get_conn(self.path)
        self.addCleanup(self.c.close)
        self.kg = KnowledgeGraph.load(self.c)

    def test_every_subject_lists_all_course_questions(self):
        for subject in ("数学", "物理", "数据结构", "分布式计算"):
            plan = get_plan(self.c, self.kg, subject=subject)
            expected = self.c.execute(
                "SELECT count(*) FROM questions WHERE subject=?", (subject,)
            ).fetchone()[0]
            self.assertEqual(len(plan["course_items"]), expected)
        math = get_plan(self.c, self.kg, subject="数学")["course_items"]
        seed_item = next(q for q in math if q["qid"] == "Q033")
        task = task_for_record(self.c, self.kg, seed_item["qid"], seed_item["kp"], "数学")
        self.assertTrue(task["personal"])
        self.assertTrue(task["stem"])

    def note(self, qid="Q139", part="第 2 问", kp=ARRAY, **kwargs):
        body = dict(qid=qid, part=part, kp=kp, work="1000 × 4", correction="移动 999 个")
        body.update(kwargs)
        return study.save_note(self.c, self.kg, SUBJECT, body)["notes"]

    def overview(self):
        data = study.overview(self.c, self.kg, SUBJECT)
        return {n["id"]: n for n in data["topics"]}, data["errors"]

    def exam(self, minutes=30, days=1, chapters=None):
        return study.save_goal(self.c, self.kg, SUBJECT, {
            "minutes": minutes, "deadline": (date.today() + timedelta(days=days)).isoformat(),
            "chapters": chapters or [],
        })

    def plan(self):
        return get_plan(self.c, self.kg, subject=SUBJECT)

    def test_no_prior_and_idempotent_upgrade(self):
        topics, errors = self.overview()
        self.assertEqual(errors, [])
        self.assertTrue(all(n["mastery"] is None for n in topics.values()))
        self.note()
        self.c.commit()
        db.init_db(self.path)
        self.assertEqual(len(study.notes(self.c, "Q139")), 1)
        self.assertEqual(study.assessed(self.c), set())

    def test_group_subparts_across_chapters(self):
        self.note()
        self.note(part="第 3 问", kp=COMPLEXITY)
        self.note("Q039", "整题", COMPLEXITY)
        self.note("Q139", "第 3 问", COMPLEXITY, work="O(1)")
        topics, rows = self.overview()
        self.assertEqual(len(rows), 3)
        self.assertEqual({r["chapter"] for r in rows if r["kp"] == COMPLEXITY}, {"线性表", "算法基础"})
        self.assertEqual(topics[COMPLEXITY]["errors"], 2)
        self.assertEqual(topics[ARRAY]["errors"], 1)
        self.assertEqual(self.note(remove=True)[0]["work"], "O(1)")
        self.assertEqual(self.overview()[0][ARRAY]["errors"], 0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM reviews").fetchone()[0], 0)

    def test_user_error_replaced_by_confirmed_part(self):
        self.c.execute("UPDATE questions SET source='user' WHERE id='Q139'")
        self.c.execute("UPDATE questions SET source='user',question_type='例题' WHERE id='Q140'")
        self.assertEqual([e["qid"] for e in self.overview()[1]], ["Q139"])
        self.note(kp=COMPLEXITY)
        self.assertEqual([e["kp"] for e in self.overview()[1]], [COMPLEXITY])
        self.assertNotIn(ARRAY, study.assessed(self.c))
        self.note(remove=True)
        self.assertEqual([e["kp"] for e in self.overview()[1]], [ARRAY])

    def test_prerequisite_needs_evidence(self):
        self.assertEqual(self.overview()[0][ARRAY]["path"], [ARRAY])
        grade_review(self.c, self.kg, COMPLEXITY, 1, "Q039")
        topics, _ = self.overview()
        self.assertEqual(topics[ARRAY]["path"], [COMPLEXITY, ARRAY])
        self.assertEqual(topics[COMPLEXITY]["history"][0]["question_id"], "Q039")
        self.c.execute("UPDATE mastery SET p_mastery=.99 WHERE kp_id=?", (COMPLEXITY,))
        self.assertEqual(self.overview()[0][ARRAY]["path"], [ARRAY])

    def test_model_needs_verbatim_evidence_and_confirmation(self):
        body = dict(qid="Q139", work="先算 1000 × 4")
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json") as reply:
            reply.return_value = dict(quote="1001 × 4", reason="少减一个", kp=ARRAY)
            self.assertTrue(study.analyze_work(self.c, self.kg, SUBJECT, body)["uncertain"])
            reply.return_value["quote"] = "1000 × 4"
            self.assertEqual(study.analyze_work(self.c, self.kg, SUBJECT, body)["kp"], ARRAY)
            reply.return_value["kp"] = "dx_xianxingdaishu"
            self.assertTrue(study.analyze_work(self.c, self.kg, SUBJECT, body)["uncertain"])
        self.assertFalse(study.notes(self.c, "Q139"))

    def test_exam_budget_scope_and_removal(self):
        self.note()
        self.note(part="第 3 问", kp=COMPLEXITY)
        self.note("Q039", "整题", COMPLEXITY)
        self.note("Q140", "整题", "cs_ds_link")
        self.exam(chapters=["线性表"])
        p = self.plan()
        task_ids = {t["question_id"] for t in p["tasks"]}
        self.assertTrue({"Q139", "Q140"} <= task_ids)
        self.assertGreater(len(task_ids), 2)
        self.exam(minutes=10)
        p = self.plan()
        self.assertLessEqual(p["minutes"], 10)
        self.assertGreater(p["exam"]["shortage"], 0)
        self.assertEqual(p["total"], 1)
        study.save_goal(self.c, self.kg, SUBJECT, {"remove": True})
        self.assertIsNone(self.plan()["exam"])

    def test_exam_spreads_load_and_measures_same_day_work(self):
        self.note()
        self.note("Q039", "整题", COMPLEXITY)
        self.note("Q140", "整题", "cs_ds_link")
        self.exam(minutes=30, days=5)
        self.assertGreater(self.plan()["total"], 0)
        self.exam(minutes=30, days=0)
        self.assertGreater(self.plan()["total"], 0)
        self.assertGreater(self.plan()["exam"]["unscheduled"], 0)

    def test_missing_answer_and_invalid_requests(self):
        self.note()
        self.c.execute("UPDATE questions SET answer='' WHERE id='Q139'")
        self.exam()
        self.assertEqual(self.plan()["exam"]["missing"], 1)
        self.assertGreater(self.plan()["total"], 0)
        for action in (lambda: self.note(kp="dx_xianxingdaishu"), lambda: self.note(work="", correction=""),
                       lambda: self.exam(minutes=1), lambda: self.exam(days=-1),
                       lambda: self.exam(chapters=["无关章节"]),
                       lambda: task_for_record(self.c, self.kg, "Q139", ARRAY, SUBJECT),
                       lambda: task_for_record(self.c, self.kg, "Q039", ARRAY, SUBJECT)):
            with self.assertRaises(ValueError):
                action()

    def test_original_page_numbers_and_subject_isolation(self):
        body = slides()
        result = materials.upload(self.c, SUBJECT, body)
        self.assertEqual(result["indexed"], 2)
        self.assertTrue(materials.upload(self.c, SUBJECT, body)["duplicate"])
        self.assertEqual(materials.catalog(self.c, SUBJECT)[0]["total"], 3)
        hits = materials.search(self.c, self.kg, SUBJECT, kid=ARRAY)
        self.assertEqual([r["seq"] for r in hits["pages"]], [3])
        result_id = result["id"]
        page = materials.search(self.c, self.kg, SUBJECT, doc_id=result_id, seq=3)
        self.assertIn("移动元素", page["pages"][0]["content"])
        self.assertFalse(materials.search(self.c, self.kg, "物理", doc_id=result_id)["pages"])
        self.assertFalse(materials.search(self.c, self.kg, SUBJECT, "不存在的短语")["pages"])
        with self.assertRaises(ValueError):
            materials.remove(self.c, "物理", result_id)
        materials.remove(self.c, SUBJECT, result_id)
        self.assertEqual(self.c.execute("SELECT count(*) FROM course_pages").fetchone()[0], 0)

    def test_material_points_use_model_and_remove(self):
        body = slides()
        doc = materials.upload(self.c, SUBJECT, body)
        outcome = {"nodes": [
            dict(name="顺序表删除", chapter="线性表", description="删除顺序表元素后需要移动后续元素。",
                 aliases=["删除移动"], prerequisites=[], pages=[3],
                 evidence="顺序表删除需要移动元素", confidence=0.9),
            dict(name="树的遍历", chapter="树", description="按某种次序访问树中的每个结点。",
                 aliases=[], prerequisites=["顺序表删除"], pages=[1],
                 evidence="树的遍历", confidence=0.85),
        ]}
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json", return_value=outcome) as model:
            result = materials.analyze(self.c, self.kg, SUBJECT, doc["id"])
        model.assert_called_once()
        self.assertEqual(result["engine"], "模型提取")
        self.assertEqual({point["name"] for point in result["points"]}, {"顺序表删除", "树的遍历"})
        catalog = materials.catalog(self.c, SUBJECT)[0]
        self.assertEqual(len(catalog["topics"]), 2)
        self.assertEqual(catalog["topics"][0]["engine"], "模型提取")
        self.assertTrue(catalog["topics"][0]["pages"])
        self.assertEqual(self.c.execute(
            "SELECT count(*) FROM knowledge_points WHERE subject=? AND name IN ('顺序表删除','树的遍历')",
            (SUBJECT,)).fetchone()[0], 2)
        materials.remove(self.c, SUBJECT, doc["id"])
        self.assertEqual(self.c.execute("SELECT count(*) FROM course_topics").fetchone()[0], 0)
        self.assertEqual(self.c.execute(
            "SELECT count(*) FROM knowledge_points WHERE subject=? AND name IN ('顺序表删除','树的遍历')",
            (SUBJECT,)).fetchone()[0], 0)

    def test_material_model_extracts_more_than_eight_points(self):
        names = [f"模型概念{i:02d}" for i in range(1, 13)]
        text = "；".join(f"{name}是课件中需要掌握的概念" for name in names)
        doc = materials.upload(self.c, SUBJECT, {
            "name": "多知识点.md",
            "data": base64.b64encode(text.encode()).decode(),
        })
        outcome = {"nodes": [
            {"name": name, "chapter": "综合", "description": f"{name}的定义与用法。",
             "aliases": [], "prerequisites": [], "pages": [1],
             "evidence": f"{name}是课件中需要掌握的概念", "confidence": 0.9}
            for name in names
        ]}
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json", return_value=outcome) as model:
            result = materials.analyze(self.c, self.kg, SUBJECT, doc["id"])
        model.assert_called_once()
        self.assertEqual(len(result["points"]), 12)
        self.assertEqual(result["points"][0]["confidence"], 0.9)
        self.assertTrue(result["points"][0]["evidence"])
        catalog = materials.catalog(self.c, SUBJECT)[0]
        self.assertEqual(len(catalog["topics"]), 12)
        self.assertTrue(catalog["topics"][0]["pages"])
        materials.remove(self.c, SUBJECT, doc["id"])

    def test_material_evidence_mismatch_is_pending_and_page_is_corrected(self):
        doc = materials.upload(self.c, SUBJECT, {
            "name": "证据核对.md",
            "data": base64.b64encode("第一段证据Alpha。\n\n第二段证据Beta。".encode()).decode(),
        })
        outcome = {"nodes": [
            {"name": "纠错概念", "chapter": "核对", "description": "引文实际位于第二段。",
             "pages": [1], "evidence": "第二段证据Beta", "confidence": 0.9},
            {"name": "无依据概念", "chapter": "核对", "description": "没有原文依据的概念。",
             "pages": [1], "evidence": "原文完全没有这句话", "confidence": 0.99},
        ]}
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json", return_value=outcome):
            result = materials.analyze(self.c, self.kg, SUBJECT, doc["id"])
        by_name = {point["name"]: point for point in result["points"]}
        self.assertTrue(by_name["纠错概念"]["verified"])
        self.assertEqual(by_name["纠错概念"]["pages"], [2])
        self.assertFalse(by_name["无依据概念"]["verified"])
        catalog = materials.catalog(self.c, SUBJECT)[0]
        self.assertEqual(catalog["pending_count"], 1)
        self.assertEqual(self.c.execute(
            "SELECT count(*) FROM knowledge_points WHERE subject=? AND name='纠错概念'", (SUBJECT,)
        ).fetchone()[0], 1)
        self.assertEqual(self.c.execute(
            "SELECT count(*) FROM knowledge_points WHERE subject=? AND name='无依据概念'", (SUBJECT,)
        ).fetchone()[0], 0)
        materials.remove(self.c, SUBJECT, doc["id"])

    def test_material_windows_cover_every_page_and_long_page(self):
        pages = [{"seq": i, "content": f"第{i}页的短文本。"} for i in range(1, 121)]
        windows = materials._page_windows(pages)
        seen = {item["seq"] for window in windows for item in window}
        self.assertEqual(seen, set(range(1, 121)))
        long_page = [{"seq": 1, "content": "长" * 5000}]
        self.assertEqual(len(materials._page_windows(long_page)[0][0]["text"]), 5000)

    def test_material_partial_analysis_can_resume(self):
        text = "\n\n".join(f"第{i}页的课件内容。" for i in range(1, 25))
        doc = materials.upload(self.c, SUBJECT, {
            "name": "续提取.md", "data": base64.b64encode(text.encode()).decode(),
        })
        first = {"nodes": [{
            "name": "第一窗口概念", "chapter": "续提取", "description": "第一窗口找到的知识点。",
            "pages": [1], "evidence": "第1页的课件内容", "confidence": 0.8,
        }]}
        second = {"nodes": [{
            "name": "第二窗口概念", "chapter": "续提取", "description": "第二窗口找到的知识点。",
            "pages": [13], "evidence": "第13页的课件内容", "confidence": 0.8,
        }]}
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json", side_effect=[first, llm.LLMError("timeout")]):
            partial = materials.analyze(self.c, self.kg, SUBJECT, doc["id"])
        self.assertTrue(partial["partial"])
        self.assertTrue(partial["covered_pages"])
        catalog = materials.catalog(self.c, SUBJECT)[0]
        self.assertTrue(catalog["analysis"]["partial"])
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json", return_value=second) as model:
            resumed = materials.analyze(self.c, self.kg, SUBJECT, doc["id"])
        self.assertFalse(resumed["partial"])
        model.assert_called_once()
        self.assertEqual(materials.catalog(self.c, SUBJECT)[0]["pending_count"], 0)
        self.assertTrue(self.c.execute(
            "SELECT 1 FROM knowledge_points WHERE subject=? AND name='第二窗口概念'", (SUBJECT,)
        ).fetchone())
        materials.remove(self.c, SUBJECT, doc["id"])

    def test_material_shared_and_reextracted_nodes_are_cleaned(self):
        first = materials.upload(self.c, SUBJECT, {
            "name": "共享A.md",
            "data": base64.b64encode("共享概念Alpha出现在A。".encode()).decode(),
        })
        second = materials.upload(self.c, SUBJECT, {
            "name": "共享B.md",
            "data": base64.b64encode("共享概念Alpha出现在B。".encode()).decode(),
        })
        outcome = {"nodes": [{
            "name": "共享概念", "chapter": "共享", "description": "两份资料共同使用的概念。",
            "pages": [1], "evidence": "共享概念Alpha", "confidence": 0.9,
        }]}
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json", return_value=outcome):
            materials.analyze(self.c, self.kg, SUBJECT, first["id"])
            materials.analyze(self.c, self.kg, SUBJECT, second["id"])
        materials.remove(self.c, SUBJECT, first["id"])
        self.assertEqual(self.c.execute(
            "SELECT count(*) FROM knowledge_points WHERE subject=? AND name='共享概念'", (SUBJECT,)
        ).fetchone()[0], 1)
        materials.remove(self.c, SUBJECT, second["id"])
        self.assertEqual(self.c.execute(
            "SELECT count(*) FROM knowledge_points WHERE subject=? AND name='共享概念'", (SUBJECT,)
        ).fetchone()[0], 0)

        doc = materials.upload(self.c, SUBJECT, {
            "name": "重新提取.md",
            "data": base64.b64encode("旧概念证据old。\n\n新概念证据new。".encode()).decode(),
        })
        old = {"nodes": [{
            "name": "旧概念", "chapter": "重提", "description": "旧的一次提取结果。",
            "pages": [1], "evidence": "旧概念证据old", "confidence": 0.8,
        }]}
        new = {"nodes": [{
            "name": "新概念", "chapter": "重提", "description": "新的一次提取结果。",
            "pages": [2], "evidence": "新概念证据new", "confidence": 0.8,
        }]}
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json", return_value=old):
            materials.analyze(self.c, self.kg, SUBJECT, doc["id"])
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json", return_value=new):
            materials.analyze(self.c, self.kg, SUBJECT, doc["id"])
        self.assertEqual(self.c.execute(
            "SELECT count(*) FROM knowledge_points WHERE subject=? AND name='旧概念'", (SUBJECT,)
        ).fetchone()[0], 0)
        self.assertEqual(self.c.execute(
            "SELECT count(*) FROM knowledge_points WHERE subject=? AND name='新概念'", (SUBJECT,)
        ).fetchone()[0], 1)
        materials.remove(self.c, SUBJECT, doc["id"])

    def test_material_model_failure_falls_back(self):
        doc = materials.upload(self.c, SUBJECT, slides())
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json", side_effect=llm.LLMError("timeout")):
            failed = materials.analyze(self.c, self.kg, SUBJECT, doc["id"])
        self.assertIn(failed["engine"], {"本地匹配", "本地提取"})
        self.assertTrue(failed["points"])
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json", return_value={"nodes": [{"name": "坏输出"}]}):
            malformed = materials.analyze(self.c, self.kg, SUBJECT, doc["id"])
        self.assertIn(malformed["engine"], {"本地匹配", "本地提取"})
        self.assertTrue(self.c.execute("SELECT count(*) FROM course_topics").fetchone()[0] > 0)

    def test_local_fallback_without_evidence_is_pending(self):
        before = self.c.execute(
            "SELECT COUNT(*) FROM knowledge_points WHERE subject='物理'").fetchone()[0]
        doc = materials.upload(self.c, "物理", {
            "name": "无匹配.md",
            "data": base64.b64encode("这里讨论一个题库中尚不存在的全新主题。".encode()).decode(),
        })
        with patch.object(llm, "status", return_value={"enabled": False}):
            result = materials.analyze(self.c, self.kg, "物理", doc["id"])
        self.assertFalse(result["points"][0]["verified"])
        self.assertEqual(self.c.execute(
            "SELECT COUNT(*) FROM knowledge_points WHERE subject='物理'").fetchone()[0], before)
        catalog = materials.catalog(self.c, "物理")[0]
        self.assertEqual(catalog["pending_count"], 1)
        materials.remove(self.c, "物理", doc["id"])

    def test_text_and_unreadable_material(self):
        self.assertEqual(materials.extract("test.md", "第一行\n\n第二行".encode()), ("段", ["第一行", "第二行"]))
        for name in ("a.pptx", "a.ppt", "a.exe"):
            with self.assertRaises(ValueError):
                materials.extract(name, b"unknown")


class StudyHTTPTests(unittest.TestCase):
    def test_personal_review_flow(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        users = {n: secrets.token_urlsafe(20) for n in ("owner", "student")}
        for item in (patch.object(access, "_login", users), patch.object(app, "_ctx", {}),
                     patch.object(db, "DB_PATH", root / "app.db"), patch.object(app, "DATA_DIR", root),
                     patch.dict(os.environ, LLM_API_KEY="", CUOTI_WEB_SEARCH="0", CUOTI_SEED_HISTORY="0")):
            item.start()
            self.addCleanup(item.stop)
        for account in users:
            token = access.profile.set(account)
            try:
                db.init_db()
            finally:
                access.profile.reset(token)
        server = access.Server(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def call(path, body=None, status=200, user="owner"):
            with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=15)) as client:
                headers = {"Content-Type": "application/json", "X-API-Key": users.get(user, "")}
                client.request("GET" if body is None else "POST", path,
                               None if body is None else json.dumps(body).encode(), headers)
                response = client.getresponse()
                result = json.loads(response.read())
                self.assertEqual(response.status, status, (path, result.get("error")))
                return result

        query = "?" + urlencode({"subject": SUBJECT})
        call("/api/study" + query, status=401, user="")
        state = call("/api/state")
        self.assertIsNone(state["stats"]["avg_mastery"])
        self.assertFalse(state["recent_questions"])
        self.assertFalse(state["weak_points"])
        self.assertFalse(state["recent_traces"])
        self.assertFalse(any(n["assessed"] or n["weak"] for n in call("/api/kg")["nodes"]))
        saved = call("/api/questions", dict(subject=SUBJECT, kp_ids=[ARRAY], answer="4",
                     question_type="错题",
                     stem="顺序表共有 5 个元素，删除首元素需要移动几个元素？"), user="student")
        home = call("/api/state", user="student")
        self.assertEqual(home["recent_traces"][0]["question_id"], saved["question"]["id"])
        self.assertEqual(home["recent_questions"][0]["id"], saved["question"]["id"])
        body = dict(qid="Q139", subject=SUBJECT, kp=COMPLEXITY, part="第 3 问", work="O(1)")
        call("/api/study/note", body)
        call("/api/study/note", {**body, "subject": "物理"}, status=400)
        self.assertEqual(call("/api/questions/Q139")["notes"][0]["kp"], COMPLEXITY)
        other = call("/api/study" + query, user="student")["errors"]
        self.assertEqual([r["qid"] for r in other], [saved["question"]["id"]])
        call("/api/study/materials", {**slides(), "subject": SUBJECT})
        self.assertFalse(call("/api/study/materials" + query, user="student")["documents"])
        self.assertEqual(call("/api/study/pages" + query + "&kp=" + ARRAY)["pages"][0]["seq"], 3)
        unique = "课件质量检查点"
        doc = call("/api/study/materials", {
            "subject": SUBJECT, "name": "质量检查.md",
            "data": base64.b64encode((unique + "：顺序表删除需要移动元素。").encode()).decode(),
        })
        outcome = {"nodes": [{
            "name": unique, "chapter": "检查章节", "description": "用于验证课件知识点提取和缓存刷新。",
            "aliases": [], "prerequisites": [], "pages": [1],
            "evidence": unique + "：顺序表删除需要移动元素", "confidence": 0.9,
        }]}
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json", return_value=outcome):
            analyzed = call("/api/study/materials/analyze", {"subject": SUBJECT, "doc": doc["id"]})
        self.assertEqual(analyzed["engine"], "模型提取")
        graph = call("/api/kg")
        self.assertTrue(any(node["name"] == unique for node in graph["nodes"]))
        call("/api/study/exam", dict(subject=SUBJECT, deadline=date.today().isoformat(), minutes=10))
        state = call("/api/state")
        self.assertEqual(call("/api/state", user="student")["study_counts"],
                         [{"subject": SUBJECT, "total": 1}])
        self.assertEqual(state["due_preview"][0]["kp_id"], COMPLEXITY)
        grade = dict(kp_id=COMPLEXITY, question_id="Q139", grade=1, personal=True)
        call("/api/review/grade", grade)
        call("/api/review/grade", grade, status=409)
        call("/api/study/note", {**body, "qid": "Q039", "part": "整题"})
        plan = call("/api/review/today" + query)["plan"]
        self.assertEqual((plan["done"], plan["total"]), (1, 1))
        self.assertEqual(plan["done_minutes"], plan["minutes"])
        self.assertGreater(plan["exam"]["unscheduled"], 0)
        self.assertTrue(call("/api/study/task" + query + "&qid=Q139&kp=" + COMPLEXITY)["done"])
        self.assertEqual(call("/api/state")["weak_points"][0]["id"], COMPLEXITY)
        call("/api/review/grade", {**grade, "question_id": "Q141"}, status=400)


if __name__ == "__main__":
    unittest.main()
