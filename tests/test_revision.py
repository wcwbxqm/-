"""仅对隔离的临时数据库测试。模型和联网请求由受控样例代替。"""

import http.client
import io
import json
import os
import secrets
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from cuoti import access, ai_api, app
from cuoti.core import (
    db,
    importer,
    llm,
    ocr,
    personal,
    quality,
    question_gen,
    trace,
    understand,
    webkb,
)
from cuoti.core import static_vectors as semantic
from cuoti.core.kg import KnowledgeGraph
from cuoti.core.plan import _pick
from cuoti.core.retrieve import HybridIndex, ProjectionIndex
from cuoti.core.scheduler import grade_review
from scripts.evaluate import labeled

ROOT = Path(__file__).resolve().parents[1]
FORMULA = ROOT / "tests" / "fixtures" / "fraction.png"


class DataTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict(
            os.environ,
            CUOTI_SEED_HISTORY="0",
            LLM_API_KEY="",
            CUOTI_WEB_SEARCH="0",
            WEB_ALLOWED_DOMAINS="",
            WEB_SEARCH_MIN_INTERVAL="0",
            LLM_VERIFY="0",
        )
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "check.db"
        db.init_db(self.path)
        self.conn = db.get_conn(self.path)
        self.addCleanup(self.conn.close)
        self.kg = KnowledgeGraph.load(self.conn)
        self.idx = HybridIndex(self.conn, self.kg)

    def test_seed_history(self):
        self.assertNotIn("shu_youli", db.mastery_map(self.conn))
        with patch.dict(os.environ, CUOTI_SEED_HISTORY="1"):
            path = self.path.with_name("seed.db")
            db.init_db(path)
            with closing(db.get_conn(path)) as c:
                m = db.mastery_map(c)
                self.assertNotIn("shu_youli", m)
                self.assertIsNone(m["cs_ds_stack"]["last_review"])
                self.assertEqual(personal.parameters(c)["n"], 0)

    def test_retrieval(self):
        self.assertIsNotNone(semantic.model())
        self.assertEqual(self.idx.search_kps("queue", subject="新科"), [])
        for term, kp in [
            ("binary search tree", "cs_ds_bst"),
            ("后进来的先出去", "cs_ds_stack"),
            ("time complexity", "cs_ds_complexity"),
        ]:
            hits = self.idx.search_kps(term, subject="数据结构")
            self.assertEqual(hits[0]["id"], kp)
            self.assertGreater(hits[0]["parts"]["semantic"], 0)
            self.assertTrue(all(h["subject"] == "数据结构" for h in hits))

    def test_large_group(self):
        import numpy as np

        rng = np.random.default_rng(124)
        matrix = rng.normal(size=(1800, 300)).astype(np.float32)
        buckets = ProjectionIndex(list(range(len(matrix))), matrix)
        hits = buckets.candidates(matrix[17], [1622])
        self.assertTrue({17, 1622} <= set(hits))
        self.assertLessEqual(len(hits), 193)

    def test_trace_branches(self):
        ids = ["dx_yiyuanweiji", "dx_duoyuanweiji", "dx_yiyuanweiji", "cs_ds_stack"]
        t = trace.infer(self.conn, self.kg, ids)
        self.assertEqual(len(t["branches"]), 2)
        self.assertIn("未经", t["confidence_note"])
        for b in t["branches"]:
            self.assertAlmostEqual(sum(x["weight"] for x in b["weights"]), 1, delta=0.003)
            self.assertEqual(b["chain"][-1]["kp"], b["target_kp"])
        u = trace.apply_error_evidence(self.conn, self.kg, t)
        self.assertTrue(all(u[k]["after"] < u[k]["before"] for k in ids[:2]))
        self.assertNotIn("cs_ds_stack", u)
        self.assertEqual(db.mastery_map(self.conn)["dx_yiyuanweiji"]["lapses"], 1)

    def test_out_of_scope_model(self):
        payload = dict(
            subject="数学",
            stem="改写",
            answer="5",
            error_type="概念性错误",
            difficulty=0.5,
            error_cause="计算步骤",
            knowledge_points=[dict(name="栈", id="cs_ds_stack")],
        )
        for obj in (payload, {**payload, "difficulty": 5}, {**payload, "extra": "字段"}):
            with (
                patch.object(llm, "status", return_value={"enabled": True}),
                patch.object(llm, "chat_json", return_value=obj),
            ):
                u = understand.understand(
                    self.conn, self.kg, self.idx, "求二次函数的顶点", subject_hint="数学"
                )
                self.assertEqual(u["subject"], "数学")
                self.assertNotIn("llm", u["engine"])
                self.assertEqual(u["stem"], "求二次函数的顶点")

    def test_answer_quality_and_duplicates(self):
        self.assertEqual(quality.solve("解方程2x-1=8"), "x=9/2")
        self.assertEqual(quality.solve("计算 2/3 + 1/6"), "5/6")
        self.assertEqual(quality.check_answer("计算 1+1", "3"), "冲突")
        self.assertEqual(quality.check_answer("概述牛顿第二定律", ""), "待补答案")
        self.assertEqual(quality.check_answer("说明栈", "后进先出"), "待人工核对")
        new = dict(stem="计算 120 + 125", answer="245", difficulty=0.5, error_type="计算性错误")
        with (
            patch.object(llm, "status", return_value={"enabled": True}),
            patch.object(llm, "chat_json", return_value=new),
        ):
            generate = lambda: question_gen.generate_question(self.conn, self.kg, "dx_xianxingdaishu")
            self.assertEqual(generate()["verification"], "本地验算")
            self.assertNotEqual(generate()["stem"], new["stem"])
            new.update(stem="计算 220+120", answer="1256")
            self.assertNotEqual(generate()["stem"], new["stem"])
        new.update(stem="给出有理数的定义", answer="说明文字")
        with (
            patch.object(llm, "status", return_value={"enabled": True}),
            patch.object(llm, "chat_json", side_effect=[new, {"answer": "不一致"}]),
        ):
            self.assertNotEqual(generate()["stem"], new["stem"])

    def test_knowledge_proposal_and_cycle(self):
        c = self.conn
        c.execute(
            "INSERT INTO questions(id,subject,stem,source) VALUES('draft','数学','线性无关与矩阵秩','user')"
        )
        with (
            patch.object(llm, "status", return_value={"enabled": True}),
            patch.object(llm, "chat_json") as call,
        ):

            def propose(nodes):
                call.return_value = {
                    "nodes": [
                        dict(name=n, description="题目中的概念", chapter="线性代数", prerequisites=pre)
                        for n, pre in nodes
                    ]
                }
                return webkb.enrich_subject(c, self.kg, "数学")

            def count():
                return c.execute("SELECT count(*) FROM knowledge_points").fetchone()[0]

            old = count()
            p = propose([("线性无关", ["矩阵秩"]), ("矩阵秩", ["线性无关"]), ("未出现的词", [])])
            self.assertEqual(len(p["nodes"]), 2)
            self.assertEqual(count(), old)
            with self.assertRaises(ValueError):
                webkb.confirm(c, "数学", p["proposal_id"])
            self.assertEqual(count(), old)
            p = propose([("线性无关", []), ("矩阵秩", ["线性无关"])])
            self.assertEqual(webkb.confirm(c, "数学", p["proposal_id"])["edges"], 1)
            self.assertEqual(count(), old + 2)

    def test_web_links(self):
        webkb._links.cache_clear()
        raw = json.dumps(
            {"query": {"search": [{"title": "栈", "pageid": 3, "snippet": "不应传递"}] * 2}}
        ).encode()
        with (
            patch.dict(os.environ, CUOTI_WEB_SEARCH="1"),
            patch.object(webkb.urllib.request, "build_opener") as op,
        ):
            req = op.return_value.open
            req.side_effect = [TimeoutError(), io.BytesIO(raw)]
            for _ in range(2):
                result = webkb.search_web("栈 例题")
                self.assertEqual(result, [dict(title="栈", url="https://zh.wikipedia.org/?curid=3")])
            self.assertEqual(req.call_count, 2)

    def test_personal_parameters(self):
        c = self.conn
        self.assertFalse(personal.parameters(c)["bkt_fitted"])
        c.executemany(
            "INSERT INTO evidence(p,s,days,correct) VALUES(?,?,?,?)",
            [(0.95, 1, 5, int(i % 4 == 0)) for i in range(50)],
        )
        pars = personal.parameters(c)
        self.assertTrue(pars["bkt_fitted"])
        self.assertTrue(pars["memory_fitted"])
        self.assertLess(pars["scale"], 1)
        db.save_preferences(c, dict(gate=0.7, retention=0.95, focus="提高"))
        result = grade_review(c, self.kg, "dx_yiyuanweiji", 3)
        self.assertEqual(result["parameters"]["gate"], 0.7)
        self.assertEqual(result["parameters"]["target"], 0.95)
        self.assertEqual(personal.parameters(c)["n"], 51)
        with self.assertRaises(ValueError):
            db.save_preferences(c, dict(gate=1.2))

    def test_focus(self):
        items = [dict(source="seed", id="a", difficulty=0.25), dict(source="seed", id="b", difficulty=0.82)]
        self.assertEqual(_pick(items, 0.5, set(), set(), "基础巩固")["id"], "a")
        self.assertEqual(_pick(items, 0.5, set(), set(), "提高")["id"], "b")

    def test_import(self):
        from docx import Document

        text = "1. 计算分式的值\n(1) 展开\n(2) 化简\n2. 求数列的和"
        f = io.BytesIO()
        d = Document()
        d.add_paragraph(text)
        d.save(f)
        for filename, content in [
            ("test.docx", f.getvalue()),
            ("test.md", text.encode()),
            ("test.txt", text.encode()),
        ]:
            pieces = importer.split_questions(importer.extract_text(filename, content))
            self.assertEqual(len(pieces), 2)
            self.assertIn("(2)", pieces[0]["stem"])

    def test_eval_contract(self):
        sample = dict(
            text="后进来的先出去",
            subject="数据结构",
            kp="cs_ds_stack",
            root="cs_ds_stack",
            mastery={"cs_ds_stack": 0.15},
        )
        res = labeled(self.conn, self.idx, self.kg, [sample])["counts"]
        self.assertEqual(
            (res["n"], res["retrieved_first"], res["root_given_topic"], res["root_end_to_end"]), (1, 1, 1, 1)
        )
        with self.assertRaises(ValueError):
            labeled(self.conn, self.idx, self.kg, [sample, sample])

    @unittest.skipUnless((ROOT / "models/latex/decoder.onnx").exists(), "未安装公式模型")
    def test_real_latex(self):
        result = ocr.analyze(FORMULA.read_bytes(), "", True)
        self.assertEqual(result["engine"], "rapid-latex-ocr")
        self.assertIn(r"\frac{x^{2}+1}{\sqrt{x+2}}", result["formulas"][0].replace(" ", ""))

    def test_formula_missing(self):
        with (
            patch.object(ocr, "read_formula", side_effect=FileNotFoundError),
            patch.object(ocr, "_rapid_ocr", return_value=None),
        ):
            result = ocr.analyze(FORMULA.read_bytes(), "手动录入", True)
            self.assertIn("手动录入", result["text"])
            self.assertTrue(result["warnings"])

    def test_pdf(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        writer = PdfWriter()
        page = writer.add_blank_page(width=300, height=300)
        pdf = DecodedStreamObject()
        pdf.set_data(b"BT /F1 12 Tf 10 250 Td (1. x+2=4) Tj 0 -20 Td (2. x+4=6) Tj ET")
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        page[NameObject("/Contents")] = writer._add_object(pdf)
        out = io.BytesIO()
        writer.write(out)
        text = importer.extract_text("sheet.pdf", out.getvalue())
        self.assertEqual(len(importer.split_questions(text)), 2)

    def test_bge_adapter(self):
        import numpy as np

        class Adapter:
            available = True
            backend = "test-encoder"
            dim = 3

            def encode(self, texts, query=False):
                return np.array([[0, 1, 0] if "二叉" in text else [1, 0, 0] for text in texts], np.float32)

        with patch("cuoti.core.retrieve.encoder", return_value=Adapter()):
            index = HybridIndex(self.conn, self.kg)
            self.assertEqual(index.vector_backend, "test-encoder")
            self.assertTrue(index.search_questions(self.conn, "二叉树", subject="数据结构"))
            hit = index.search_kps("二叉树遍历", subject="数据结构")[0]
            self.assertEqual(hit["parts"]["semantic"], 1)
            with patch.object(Adapter, "encode", side_effect=RuntimeError):
                self.assertTrue(index.search_kps("二叉树遍历", subject="数据结构"))

    def test_valid_model(self):
        data = dict(
            subject="数据结构",
            stem="不可覆盖",
            answer="后进先出",
            error_type="概念性错误",
            difficulty=0.5,
            error_cause="混淆操作次序",
            knowledge_points=[dict(name="栈", id="cs_ds_stack")],
        )
        with (
            patch.object(llm, "status", return_value={"enabled": True}),
            patch.object(llm, "chat_json", side_effect=[data, dict(answer="后进先出")]),
        ):
            result = understand.understand(
                self.conn, self.kg, self.idx, "说明栈的特点", subject_hint="数据结构"
            )
            self.assertEqual(result["engine"], "llm")
            self.assertEqual(result["stem"], "说明栈的特点")
            self.assertEqual(result["answer"], "后进先出")

    def test_link_source(self):
        webkb._links.cache_clear()
        page = {
            "items": [
                {"title": "Using a stack", "question_id": 7, "accepted_answer_id": 12, "link": "ignored"}
            ]
        }
        with patch.dict(os.environ, CUOTI_WEB_SEARCH="1"), patch.object(webkb, "_fetch", return_value=page):
            self.assertEqual(
                webkb.exercise_links("数据结构", "栈")[0]["url"], "https://cs.stackexchange.com/questions/7"
            )
        self.assertEqual(webkb.exercise_links("数据结构", "栈"), [])

    def test_preferences_do_not_change_interval_by_mistake(self):
        c = self.conn
        row = grade_review(c, self.kg, "cs_ds_stack", 3)
        c.commit()
        m1 = db.mastery_map(c)["cs_ds_stack"]
        db.save_preferences(c, dict(retention=0.96))
        m2 = db.mastery_map(c)["cs_ds_stack"]
        self.assertGreater(row["interval_days"], 1)
        self.assertLess(m2["next_review"], m1["next_review"])
        self.assertEqual(m2["p_mastery"], m1["p_mastery"])
        self.assertEqual(quality.solve("将二进制1010转为十进制"), "10")

    def test_release_scope(self):
        from scripts.package_release import members

        names = set(members())
        self.assertIn("cuoti/resources/zh_vectors.npz", names)
        for source in (ROOT / "cuoti").rglob("*.py"):
            self.assertIn(source.relative_to(ROOT).as_posix(), names)
        self.assertFalse(
            any(
                ".env" in n
                and n != ".env.example"
                or n.endswith(".db")
                or n.startswith(("models/", "data/profiles/", "data/uploads/", ".scratch/"))
                for n in names
            )
        )

    def test_placeholder_is_not_a_reference_answer(self):
        with patch.object(llm, "status", return_value={"enabled": False}):
            topic = webkb.auto_supplement(self.conn, self.kg, "分布式系统", "请描述 CAP 定理。")[0]
            graph = KnowledgeGraph.load(self.conn)
            exercise = question_gen.generate_question(self.conn, graph, topic["id"])
        self.assertFalse(exercise["answer"])
        self.assertFalse(exercise["stem"])

    def test_drafts_save_only_selected_nodes(self):
        topic = "分布式测试"
        nodes = [
            dict(name="因果关系", chapter="基础", description="事件的先后关系"),
            dict(name="向量时钟", chapter="基础", description="描述事件的因果关系", prerequisites=["因果关系"]),
            dict(name="复制协议", chapter="进阶", description="多副本一致性"),
        ]
        with patch.object(llm, "status", return_value={"enabled": True}), patch.object(
            llm, "chat_json", return_value={"nodes": nodes}
        ):
            candidates = webkb.auto_supplement(self.conn, self.kg, topic, "时钟", preview=True)
        self.conn.commit()
        ids = [c["id"] for c in candidates]
        self.assertEqual(len(ids), 3)
        self.assertTrue(all(key.startswith("draft_") for key in ids))
        self.assertEqual(KnowledgeGraph.load(self.conn).stats(), self.kg.stats())
        with self.assertRaises(ValueError):
            webkb.confirm(self.conn, topic, ids[0])
        with self.conn:
            saved = webkb.resolve_drafts(self.conn, topic, ids[:2])
        graph = KnowledgeGraph.load(self.conn)
        self.assertEqual(graph.direct_prereqs(saved[1]), [(saved[0], 0.7)])
        self.assertTrue(graph.is_dag())
        self.assertEqual({k for k in graph.nodes if k not in self.kg.nodes}, set(saved))
        self.assertEqual(graph.name(saved[0]), "因果关系")
        with self.assertRaises(ValueError):
            webkb.resolve_drafts(self.conn, topic, ids[:1])
        self.conn.execute("UPDATE proposals SET ts='2000-01-01 00:00:00'")
        with self.assertRaises(ValueError):
            webkb.resolve_drafts(self.conn, topic, ids[2:])

    def test_simulation_never_writes_and_keeps_history(self):
        q = db.get_question(self.conn, "Q139")
        self.conn.execute(
            "INSERT INTO reviews(user_id,kp_id,ts,correct) VALUES(?,?,?,0)",
            (db.USER_ID, "cs_ds_array", db.now_str()),
        )
        before = self.conn.total_changes
        low = trace.simulate(self.conn, self.kg, q, "cs_ds_complexity", 0.55)
        high = trace.simulate(self.conn, self.kg, q, "cs_ds_complexity", 0.85)
        same = trace.simulate(self.conn, self.kg, q, "cs_ds_complexity", 0.72)
        self.assertEqual(low["simulated"]["path"], ["复杂度分析", "顺序表与数组"])
        self.assertEqual(high["simulated"]["path"], ["顺序表与数组"])
        self.assertEqual(same["current"], same["simulated"])
        self.assertEqual(same["current"]["root"], "顺序表与数组")
        self.assertEqual(self.conn.total_changes, before)

    def test_personal_report_counts_all_user_questions(self):
        from cuoti.core import report

        blank = report.weekly(self.conn, self.kg)
        self.assertEqual(blank["summary"]["personal_errors"], 0)
        self.assertEqual(blank["type_distribution"], [])
        self.assertEqual(blank["weak_points"], [])
        self.conn.execute("UPDATE questions SET source='user' WHERE id='Q139'")
        self.conn.execute("UPDATE questions SET source='user',question_type='例题' WHERE id='Q140'")
        result = report.weekly(self.conn, self.kg)
        self.assertEqual(result["summary"]["personal_errors"], 2)
        self.assertEqual(result["type_distribution"], [dict(type="概念性错误", count=2, ratio=1.0)])
        self.assertEqual({k["id"] for k in result["weak_points"]}, {"cs_ds_array"})
        self.assertIn("个人累计题目 | 2 |", report.to_markdown(result))

    def test_question_review_history_is_specific(self):
        grade_review(self.conn, self.kg, "cs_ds_array", 3, "Q139")
        for qid, count in [("Q139", 1), ("Q041", 0)]:
            q = app.build_question_detail(self.conn, self.kg, self.idx, qid)
            self.assertEqual(len(q["reviews"]), count)

    def test_gate_uses_prerequisite_difficulty(self):
        from cuoti.core.plan import build_plan

        self.conn.execute("UPDATE mastery SET p_mastery=0.30 WHERE kp_id='cs_ds_complexity'")
        self.conn.execute("UPDATE mastery SET p_mastery=0.85 WHERE kp_id='cs_ds_array'")
        item = dict(
            kp_id="cs_ds_array", name="顺序表与数组", mastery=0.85,
            gated_by=[dict(id="cs_ds_complexity", name="复杂度分析", mastery=0.3)],
        )
        with patch("cuoti.core.plan.due_items", return_value={"items": [item]}):
            result = build_plan(self.conn, self.kg, subject="数据结构", max_questions=1)
        first = result["tasks"][0]
        self.assertEqual(first["kp_id"], "cs_ds_complexity")
        self.assertEqual(first["mastery"], 0.3)
        self.assertAlmostEqual(first["difficulty"], 0.45)
        self.assertEqual(first["retrievability"], 1.0)
        self.assertIn("30%", first["reason"])
        self.assertIn("顺序表与数组", first["reason"])


class HttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        root = Path(folder.name)
        cls.main, cls.second, cls.lan = [secrets.token_urlsafe(22) for _ in range(3)]
        cls.course_token = secrets.token_urlsafe(22)
        settings = patch.dict(
            os.environ,
            CUOTI_USERS=json.dumps(dict(owner=cls.main, student=cls.second, course=cls.course_token)),
            CUOTI_AI_TOKENS="{}",
            CUOTI_SEED_HISTORY="0",
            AI_API_TOKEN=cls.lan,
            LLM_API_KEY="",
            CUOTI_WEB_SEARCH="0",
            AI_ALLOWED_ORIGINS="https://class.example",
        )
        for item in [
            settings,
            patch.object(db, "DB_PATH", root / "app.db"),
            patch.object(app, "DATA_DIR", root),
        ]:
            item.start()
            cls.addClassCleanup(item.stop)
        for name in access.configure():
            with_scope = access.profile.set(name)
            try:
                db.init_db()
            finally:
                access.profile.reset(with_scope)
        cls.local = access.Server(("127.0.0.1", 0), app.Handler)
        cls.remote = access.Server(("127.0.0.1", 0), ai_api.AIHandler)
        for service in [cls.local, cls.remote]:
            threading.Thread(target=service.serve_forever, daemon=True).start()
            cls.addClassCleanup(service.server_close)
            cls.addClassCleanup(service.shutdown)
        cls.addClassCleanup(app._ctx.clear)

    def call(self, path, body=None, *, lan=False, token=None, origin=None, status=200):
        service = self.remote if lan else self.local
        headers = {"Content-Type": "application/json"}
        if token is None:
            token = self.lan if lan else self.main
        if token:
            headers["X-API-Key"] = token
        if origin:
            headers["Origin"] = origin
        with closing(http.client.HTTPConnection("127.0.0.1", service.server_port, timeout=15)) as c:
            c.request(
                "POST" if body is not None else "GET",
                path,
                json.dumps(body).encode() if body is not None else None,
                headers,
            )
            resp = c.getresponse()
            data = json.loads(resp.read())
            self.assertEqual(resp.status, status, (path, data))
            if origin and status == 200:
                self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), origin)
            return data

    def test_boundaries(self):
        self.call("/api/state", token="", status=401)
        self.call("/api/reset", {}, status=404)
        self.call("/api/settings/llm", {}, status=404)
        self.call("/api/ai/plan", lan=True, token="", status=401)
        self.call("/api/ai/plan", lan=True, token=self.main, status=401)
        self.call("/api/questions", lan=True, status=404)
        self.call("/api/ai/health", lan=True, origin="https://class.example")
        self.call("/api/ai/health", lan=True, origin="https://others.example", status=403)
        self.call("/api/ai/preferences", dict(plan_per_subject=3), lan=True)
        key = "?" + urlencode(dict(subject="物理"))
        self.assertEqual(self.call("/api/ai/plan" + key, lan=True)["plan"]["total"], 3)
        self.assertEqual(
            self.call("/api/settings/preferences", token=self.second)["preferences"]["plan_per_subject"], 4
        )
        self.call("/api/capture", dict(text="题干"), status=400)
        self.call("/api/capture", dict(subject="数学", image="bad image"), status=400)
        base = dict(subject="数学", stem="计算 2+3", answer="5", kp_ids=["dx_xianxingdaishu"])
        for bad in ({"analysis": {}}, {"solution_steps": "步骤一"}, {"solution_steps": [{}]}):
            self.call("/api/questions", {**base, **bad}, status=400)

    def test_concurrent_once(self):
        payload = dict(subject="数学", stem="解方程 5x-6=39", kp_ids=["dx_yiyuanweiji"], question_type="错题")
        with ThreadPoolExecutor(4) as pool:
            responses = list(pool.map(lambda _: self.call("/api/questions", payload), range(4)))
        self.assertEqual(sum(bool(x.get("duplicate")) for x in responses), 3)
        self.assertEqual(responses[0]["question"]["answer"], "x=9")
        query = "?" + urlencode(dict(subject="数学", q=payload["stem"]))
        result = self.call("/api/questions" + query)["items"]
        self.assertEqual(result[0]["id"], responses[0]["question"]["id"])
        self.assertTrue(all(x["subject"] == "数学" for x in result))

    def test_course_entries_via_question_form(self):
        from cuoti.core import courses
        from functools import partial
        call = partial(self.call, token=self.course_token)
        data = json.loads(courses.DEMO_FILE.read_text(encoding="utf-8"))
        subject = data["subject"]
        params = "?" + urlencode({"subject": subject})
        saved = set()
        for question in data["questions"]:
            stem = (question.get("context", "") + "\n\n" + question["stem"]).strip()
            body = dict(subject=subject, custom_kp=question["topic"], stem=stem, question_type="普通题",
                        answer=question["answer"], analysis=question["analysis"], ocr_engine="manual")
            response = call("/api/questions", body)
            self.assertFalse(response.get("duplicate"))
            self.assertFalse(response["mastery_updates"])
            saved.add(response["question"]["id"])
        self.assertEqual(len(saved), 11)
        self.assertTrue(call("/api/questions", body)["duplicate"])
        with patch.object(llm, "status", return_value={"enabled": False}):
            plan = call("/api/review/today" + params)["plan"]
        self.assertEqual({q["qid"] for q in plan["course_items"]}, saved)
        daily_limit = call("/api/settings/preferences")["preferences"]["plan_per_subject"]
        self.assertEqual(sum(q["today"] for q in plan["course_items"]), daily_limit)
        other = next(q for q in plan["course_items"] if not q["today"])
        task = call("/api/study/task" + params + "&" + urlencode(dict(qid=other["qid"], kp=other["kp"])))
        self.assertTrue(task["personal"])
        call("/api/review/grade", dict(question_id=other["qid"], kp_id=other["kp"], grade=3, personal=True))
        with patch.object(llm, "status", return_value={"enabled": False}):
            updated = call("/api/review/today" + params)["plan"]
        self.assertEqual([q["qid"] for q in updated["course_items"] if q["grade"] == 3], [other["qid"]])
        self.assertEqual(len(updated["course_items"]), 11)
        self.assertNotIn(subject, self.call("/api/state", token=self.second)["subjects"])

    def test_custom_and_answers(self):
        u = self.call("/api/capture", dict(text="递归", subject="算法研讨"))["understanding"]
        self.assertTrue(u["auto_supplemented"])
        self.assertTrue(u["knowledge_points"])
        self.assertEqual(u["knowledge_points"][0]["subject"], "算法研讨")
        body = dict(
            subject="算法研讨", stem="求该递归式的时间复杂度", question_type="普通题", custom_kp="递归式"
        )
        self.call("/api/questions", {**body, "kp_ids": ["dx_jixian"]}, status=400)
        q = self.call("/api/questions", body)
        self.assertFalse(q["mastery_updates"])
        self.assertEqual(q["question"]["answer_status"], "待补答案")
        self.call("/api/questions/" + q["question"]["id"] + "/answer", dict(answer="补充初始条件后可解"))
        self.assertNotIn("算法研讨", self.call("/api/state", token=self.second)["subjects"])
        self.call(
            "/api/questions",
            dict(subject="数学", stem="计算 1+1", answer="4", kp_ids=["dx_xianxingdaishu"]),
            status=400,
        )

    def test_grade_once_and_report(self):
        plan = self.call("/api/review/plan")
        task = plan["tasks"][0]
        body = dict(kp_id=task["kp_id"], question_id=task["question_id"], grade=3)
        self.call("/api/review/grade", body)
        self.call("/api/review/grade", body, status=409)
        self.call("/api/settings/preferences", dict(focus="基础巩固", plan_per_subject=2))
        refreshed = self.call("/api/review/plan")
        self.assertEqual(refreshed["done"], 1)
        self.assertTrue(all(t["answer"] for t in refreshed["tasks"]))
        self.call("/api/report/weekly")
        self.call("/api/report/weekly")
        self.assertEqual(len(self.call("/api/report/history")["reports"]), 1)


    def test_capture_draft_is_atomic_and_scoped(self):
        subject = "代数研讨"
        stem = "计算 1+1"
        u = self.call("/api/capture", dict(subject=subject, text=stem))["understanding"]
        key = u["knowledge_points"][0]["id"]
        self.assertTrue(key.startswith("draft_"))
        self.assertNotIn(subject, self.call("/api/state")["subjects"])
        body = dict(subject=subject, stem=stem, answer="2", kp_ids=[key], question_type="例题")
        self.call("/api/questions", body, token=self.second, status=400)
        self.call("/api/questions", {**body, "subject": "数学"}, status=400)
        self.call("/api/questions", {**body, "answer": "4"}, status=400)
        self.assertNotIn(subject, self.call("/api/state")["subjects"])
        saved = self.call("/api/questions", body)
        self.assertEqual(saved["mastery_updates"], {})
        self.assertEqual(saved["question"]["question_type"], "例题")
        self.assertFalse(saved["question"]["error_type"])
        self.assertFalse(saved["question"]["kp_primary"].startswith("draft_"))
        self.assertIn(subject, self.call("/api/state")["subjects"])
        self.assertTrue(self.call("/api/questions", body)["duplicate"])

    def test_search_question_number(self):
        def search(**params):
            return self.call("/api/questions?" + urlencode(params))["items"]

        rows = search(q=" q139 ", subject="数据结构", kp="cs_ds_array")
        self.assertEqual([q["id"] for q in rows], ["Q139"])
        self.assertEqual(rows[0]["kp_name"], "顺序表与数组")
        self.assertEqual(search(q="Q139", subject="物理"), [])
        self.assertEqual(search(q="Q139", kp="cs_ds_stack"), [])
        self.assertEqual(search(q="Q033")[0]["id"], "Q033")
        self.assertEqual(search(q="Q999999"), [])
        self.assertTrue(search(q="顺序表"))

    def test_diagnostic_access_and_replay(self):
        path = "/api/diagnostics"
        self.call(path, token="", status=401)
        self.assertEqual(len(self.call(path)["topics"]), 8)
        payload = dict(qid="Q139", topic="array", params=[1000,1,4], answer="4000")
        self.call(path, payload, token="", status=401)
        self.call(path, {**payload, "answer": "1/0"}, status=400)
        initial = self.call(path, payload)
        url = path + "/" + initial["id"]
        self.assertEqual(self.call(url), initial)
        self.call(url, token=self.second, status=404)
        response = dict(revision=1, answer="3996")
        self.call(url, response, token=self.second, status=404)
        self.call(url, {**response, "answer": "x"}, status=400)
        self.assertEqual(self.call(url), initial)
        self.assertIn("被删除", self.call(url, response)["result"]["note"])
        self.call(url, response, status=409)
        self.assertEqual(self.call("/api/questions/Q139")["diagnostic"]["latest"], initial["id"])
        tasks = self.call("/api/review/today?" + urlencode(dict(subject="数据结构")))
        self.assertIn(initial["id"], [t["id"] for t in tasks["diagnostics"]])
        self.assertEqual(self.call(path,token=self.second)["queue"], [])

    def test_new_exercise_link_and_no_unverified_prerequisite_penalty(self):
        payload = dict(subject="数据结构", stem="顺序表有 23 个元素，每个占 4 字节，删除第 3 个元素，搬移多少字节？",
                       answer="80", kp_ids=["cs_ds_array"], question_type="错题")
        saved = self.call("/api/questions", payload, token=self.second)
        self.assertEqual(list(saved["mastery_updates"]), ["cs_ds_array"])
        q = saved["question"]
        self.assertEqual(q["diagnostic"]["params"], [23,3,4])
        run = self.call("/api/diagnostics", {**q["diagnostic"], "answer": "92"}, token=self.second)
        self.assertEqual(run["qid"], q["id"])
        self.assertEqual(run["phase"], "probe")

    def test_extension_management_endpoints(self):
        from cuoti.core import family_llm

        spec = {
            "subject": "接口测试学科",
            "name": "接口测试题型",
            "unit": "个",
            "fields": ["数量"],
            "default": [4],
            "pools": [[2, 4, 6]],
            "valid": "x1 >= 2",
            "standard_name": "正确",
            "standard": "x1 * 2",
            "wrong": [
                {"name": "错误A", "expression": "x1"},
                {"name": "错误B", "expression": "x1 * 3"},
            ],
            "question": "有 {0} 个物品，结果是多少？",
            "transfer": "另一组 {0} 个物品，结果是多少？",
            "explain": "数量乘二得到结果。",
            "constraint": "数量至少为 2",
        }
        conn = db.get_conn()
        saved = None
        try:
            self.call("/api/diagnostics/families", {"spec": spec}, status=400)
            spec["references"] = [{"params": [4], "answer": "8"}, {"params": [2], "answer": "4"}]
            saved = family_llm.confirm(conn, {"spec": spec})
            conn.commit()
            listing = self.call("/api/diagnostics/families")["families"]
            self.assertTrue(any(item["id"] == saved["id"] and item["version"] == 1 for item in listing))
            self.call("/api/diagnostics/families/enabled", {"id": saved["id"], "enabled": False})
            self.assertFalse(
                any(t["id"] == saved["id"] for t in self.call("/api/diagnostics")["topics"])
            )
            updated = self.call(
                "/api/diagnostics/families/update",
                {"id": saved["id"], "spec": {**spec, "name": "接口测试题型（修订）"}},
            )
            self.assertEqual(updated["version"], 2)
            versions = self.call(
                "/api/diagnostics/families/" + saved["id"] + "/versions"
            )["versions"]
            self.assertEqual([item["version"] for item in versions], [2, 1])
            restored = self.call(
                "/api/diagnostics/families/rollback",
                {"id": saved["id"], "version": 1},
            )
            self.assertEqual(restored["version"], 3)
            self.call("/api/diagnostics/families/enabled", {"id": saved["id"], "enabled": True})
            self.assertTrue(
                any(t["id"] == saved["id"] for t in self.call("/api/diagnostics")["topics"])
            )
            self.assertIn("rubrics", self.call("/api/rubrics/management"))
        finally:
            if saved:
                conn.execute("DELETE FROM llm_families WHERE id=?", (saved["id"],))
                conn.execute("DELETE FROM llm_family_versions WHERE id=?", (saved["id"],))
            conn.execute("DELETE FROM llm_cache")
            conn.commit()
            conn.close()

    def test_simulation_endpoint(self):
        path = "/api/questions/Q139/simulate"
        body = dict(kp_id="cs_ds_complexity", mastery=0.85)
        self.call(path, body, token="", status=401)
        self.call("/api/questions/Q999999/simulate", body, status=404)
        self.call(path, {**body, "kp_id": "dx_jixian"}, status=400)
        self.call(path, {**body, "kp_id": "cs_ds_stack"}, status=400)
        for value in (-1, 1.1, True, "0.6", None):
            self.call(path, {**body, "mastery": value}, status=400)
        before = self.call("/api/questions/Q139")
        out = self.call(path, body)
        self.assertEqual(out["simulated"]["path"], ["顺序表与数组"])
        after = self.call("/api/questions/Q139")
        self.assertEqual(before["simulation_options"], after["simulation_options"])
        self.assertEqual(before["trace"]["chain"], after["trace"]["chain"])


if __name__ == "__main__":
    unittest.main()
