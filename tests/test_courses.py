"""课程录入、内置作业与自测。"""
from datetime import date, timedelta
from pathlib import Path
import json
import tempfile
import unittest

from cuoti.core import courses, db, study, study_api
from cuoti.core.kg import KnowledgeGraph
from cuoti.core.plan import get_plan, task_for_record


SUB = "测试课程"
PAPER = "第一套"


def fixture():
    items = []
    for i, (paper, points) in enumerate([(PAPER, [20, 30]), (PAPER, [50]), ("第二套", [100])], 1):
        items.append(dict(paper=paper, number=i, points=points, topic="考点"+str(i),
                          title="第"+str(i)+"个问题", stem=f"写出正整数 {i} 的平方。",
                          answer=str(i*i), analysis="将它与自身相乘。"))
    return dict(format="course-v1", subject=SUB, questions=items)


class CourseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "case.db"
        db.init_db(self.path)
        self.c = db.get_conn(self.path)
        self.addCleanup(self.c.close)

    def install(self):
        with self.c:
            result = courses.import_course(self.c, fixture())
        self.assertEqual(result["added"], 3)
        self.kg = KnowledgeGraph.load(self.c)
        return courses.course(self.c, self.kg, SUB)["items"]

    def test_demo_preserves_graphics_progress_only(self):
        fresh = self.path.with_name("fresh.db")
        db.init_db(fresh, with_demo=True)
        c = db.get_conn(fresh)
        self.addCleanup(c.close)
        rows = c.execute("""SELECT q.*,i.paper,i.number,i.detail FROM questions q
                          JOIN paper_items i ON i.qid=q.id ORDER BY i.paper,i.number""").fetchall()
        self.assertEqual(len(rows), 22)
        self.assertEqual({q["subject"] for q in rows}, {"分布式计算", "计算机图形学"})
        self.assertTrue(all(q["source"] == "user" and q["question_type"] == "普通题"
                            and q["answer"] and q["analysis"] for q in rows))
        for subject in ("分布式计算", "计算机图形学"):
            group = [q for q in rows if q["subject"] == subject]
            self.assertEqual(len(group), 11)
            papers = {}
            for q in group:
                detail = json.loads(q["detail"])
                papers[detail["paper"]] = papers.get(detail["paper"], 0) + sum(detail["points"])
            self.assertEqual(sorted(papers.values()), [100, 100])
            self.assertEqual(sorted(detail["number"] for detail in (json.loads(q["detail"]) for q in group)),
                             [1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6])
        self.assertEqual(c.execute("SELECT count(*) FROM reviews").fetchone()[0], 0)
        kg = KnowledgeGraph.load(c)
        self.assertEqual(courses.course(c, kg, "分布式计算")["counts"], {"new": 11})
        self.assertEqual(courses.course(c, kg, "计算机图形学")["counts"], {"new": 11})
        # 分布式计算示例保留执行图和跨页上下文。
        self.assertTrue(any(json.loads(q["detail"]).get("diagram") for q in rows if q["subject"] == "分布式计算"))
        self.assertTrue(any(json.loads(q["detail"]).get("context") for q in rows if q["subject"] == "分布式计算"))

    def test_legacy_graphics_auto_grades_removed_but_finished_work_kept(self):
        from cuoti.core.scheduler import grade_review
        fresh = self.path.with_name("legacy-graphics.db")
        db.init_db(fresh, with_demo=True)
        c = db.get_conn(fresh)
        self.addCleanup(c.close)
        kg = KnowledgeGraph.load(c)
        rows = c.execute(
            "SELECT id,kp_primary FROM questions WHERE subject='计算机图形学' ORDER BY id"
        ).fetchall()
        self.assertEqual(len(rows), 11)
        with c:
            for row in rows:
                grade_review(c, kg, row["kp_primary"], 3, row["id"])
            c.execute("INSERT INTO settings VALUES(?, '1')", (courses.DEMO_PRACTICE_KEY,))
            # Q183 有一条真实完成记录；其余只有旧版自动评分，应被识别并移除。
            c.execute("INSERT INTO finished VALUES(?,?,?,?)",
                      (db.now_str()[:10], rows[0]["id"], "计算机图形学", "{}"))
        db.init_db(fresh, with_demo=True)
        self.assertEqual([r[0] for r in c.execute("SELECT question_id FROM reviews")], [rows[0]["id"]])
        self.assertEqual(c.execute("SELECT count(*) FROM finished").fetchone()[0], 1)

    def test_exam_coverage_lists_remaining_points_and_updates(self):
        from cuoti.core.scheduler import grade_review
        fresh = self.path.with_name("coverage.db")
        db.init_db(fresh, with_demo=True)
        c = db.get_conn(fresh)
        self.addCleanup(c.close)
        kg = KnowledgeGraph.load(c)
        subject = "计算机图形学"
        study.save_goal(c, kg, subject, {"deadline": (date.today() + timedelta(days=5)).isoformat(),
                                         "minutes": 30, "chapters": []})
        plan = get_plan(c, kg, subject=subject, max_questions=4)
        coverage = plan["coverage"]
        self.assertEqual(coverage["unpracticed_count"], 11)
        self.assertEqual(coverage["unpracticed_points"], 200)
        paper = next(p for p in coverage["papers"] if p["paper"] == "作业 2 · 三维渲染与着色")
        self.assertEqual(len(paper["unpracticed"]), 5)
        self.assertEqual(sum(q["points"] for q in paper["unpracticed"]
                             if q["title"] in ("Phong 光照模型计算", "深度缓冲与透视插值")), 40)
        target = next(q for q in paper["unpracticed"] if q["title"] == "Phong 光照模型计算")
        row = db.get_question(c, target["qid"])
        grade_review(c, kg, row["kp_primary"], 3, target["qid"])
        updated = get_plan(c, kg, subject=subject, max_questions=4)["coverage"]
        self.assertEqual(updated["unpracticed_count"], 10)
        self.assertEqual(updated["unpracticed_points"], 175)

    def test_demo_api_answer_fixes_migrate_only_old_answers(self):
        fresh = self.path.with_name("answer-fix.db")
        db.init_db(fresh, with_demo=True)
        c = db.get_conn(fresh)
        self.addCleanup(c.close)
        old = json.loads((courses.RESOURCE_DIR / "computer_graphics_2026.json").read_text(
            encoding="utf-8"))
        corrected = {(q["paper"], q["number"]): q for q in old["questions"]
                     if (q["paper"], q["number"]) in courses.DEMO_ANSWER_OLD_HASHES}
        with c:
            c.execute("DELETE FROM settings WHERE k=?", (courses.DEMO_ANSWER_FIX_KEY,))
            for (paper, number), item in corrected.items():
                c.execute("""UPDATE questions SET answer='用户改过的答案', analysis='用户改过的解析'
                             WHERE id=(SELECT qid FROM paper_items WHERE paper=? AND number=?)""",
                          (paper, number))
            # 再放一处旧答案，验证只迁移仍等于旧版原文的记录。
            qid = c.execute("SELECT qid FROM paper_items WHERE paper=? AND number=?",
                            ("作业 1 · 图形基础与变换", 3)).fetchone()[0]
            c.execute("UPDATE questions SET answer=? WHERE id=?",
                      ("(1) sx=(110-10)/(200-0)=0.5，sy=(70-10)/(100-0)=0.6。\n"
                       "x_v=10+0.5x，y_v=10+0.6y。\n"
                       "(2) (0,0)→(10,10)；(100,50)→(60,40)；(200,100)→(110,70)。\n"
                       "(3) 不保持纵横比。窗口宽高比为 2，视口宽高比为 100/60=5/3，"
                       "两个方向缩放比例不同，圆会变成横向拉伸的椭圆。", qid))
        db.init_db(fresh, with_demo=True)
        self.assertEqual(
            db.get_question(c, qid)["answer"],
            next(q["answer"] for q in old["questions"] if q["paper"] == "作业 1 · 图形基础与变换"
                 and q["number"] == 3),
        )
        for (paper, number), item in corrected.items():
            row = db.get_question(c, c.execute(
                "SELECT qid FROM paper_items WHERE paper=? AND number=?", (paper, number)
            ).fetchone()[0])
            if (paper, number) != ("作业 1 · 图形基础与变换", 3):
                self.assertEqual(row["answer"], "用户改过的答案")
                self.assertEqual(row["analysis"], "用户改过的解析")

    def test_review_plan_generates_and_saves_model_questions(self):
        from unittest.mock import patch
        from cuoti.core import llm

        self.install()
        before = self.c.execute("SELECT COUNT(*) FROM questions WHERE subject=?", (SUB,)).fetchone()[0]

        def fake(system, payload, **kwargs):
            topic = json.loads(payload)["topic"]
            return {
                "stem": f"请说明{topic}的核心思路，并举一个应用场景。",
                "answer": f"{topic}的完整参考答案。",
                "analysis": "先说明定义，再说明应用场景。",
                "difficulty": 0.6,
                "error_type": "概念性错误",
            }

        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json", side_effect=fake):
            plan = get_plan(self.c, self.kg, subject=SUB, max_questions=4, generate_model=True)
        generated = [t for t in plan["tasks"] if t["kind"] == "模型新题"]
        self.assertEqual(len(generated), 2)
        self.assertTrue(all(t["answer"].endswith("完整参考答案。") for t in generated))
        self.assertEqual(self.c.execute(
            "SELECT COUNT(*) FROM questions WHERE subject=?", (SUB,)
        ).fetchone()[0], before + 2)
        rows = self.c.execute(
            "SELECT question_type,engine,answer,analysis FROM questions WHERE subject=? AND engine='llm-plan'",
            (SUB,),
        ).fetchall()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["question_type"] == "普通题" and r["answer"] and r["analysis"] for r in rows))
        with patch.object(llm, "status", return_value={"enabled": True}), \
                patch.object(llm, "chat_json") as model:
            get_plan(self.c, self.kg, subject=SUB, max_questions=4, generate_model=True)
        model.assert_not_called()

    def test_old_demo_uses_entry_and_refreshes_daily_plan(self):
        from unittest.mock import patch
        from cuoti.core import entry
        data = json.loads(courses.DEMO_FILE.read_text(encoding="utf-8"))
        sub = data["subject"]
        with self.c:
            courses.import_course(self.c, data)
            self.c.execute("UPDATE questions SET engine='course', plain='' WHERE subject=?", (sub,))
            self.c.execute("INSERT INTO settings VALUES ('distributed_computing_2026_v1','1')")
            self.c.execute("DELETE FROM qterms WHERE qid='Q171'")
            self.c.execute("DELETE FROM seen WHERE qid='Q171'")
            self.c.execute("INSERT INTO plans VALUES(?,?,?,?)",
                           (db.USER_ID, db.now_str()[:10]+"|"+sub, '{"tasks":[]}', db.now_str()))
        with patch.object(entry, "create_question", wraps=entry.create_question) as save:
            db.init_db(self.path, with_demo=True)
            db.init_db(self.path, with_demo=True)
            entries = [c for c in save.call_args_list if c.args[1]["subject"] == sub]
            self.assertEqual(len(entries), 11)
            self.assertTrue(all(c.kwargs["refresh_id"] for c in entries))
        kg = KnowledgeGraph.load(self.c)
        plan = get_plan(self.c, kg, subject=sub, max_questions=4)
        self.assertEqual(plan["total"], 4)
        self.assertEqual(len(plan["course_items"]), 11)
        self.assertEqual(sum(not q["today"] for q in plan["course_items"]), 7)
        self.assertTrue(self.c.execute("SELECT 1 FROM qterms WHERE qid='Q171'").fetchone())
        self.assertTrue(self.c.execute("SELECT 1 FROM seen WHERE qid='Q171'").fetchone())
        self.assertEqual(self.c.execute("SELECT count(*) FROM questions WHERE engine='course'").fetchone()[0], 0)
        self.assertEqual(self.c.execute("PRAGMA foreign_key_check").fetchall(), [])
        overview = study.overview(self.c, kg, sub)
        self.assertEqual(len(overview["questions"]), 11)
        self.assertEqual(overview["errors"], [])
        paper = data["questions"][-1]["paper"]
        study.save_goal(self.c, kg, sub, dict(deadline=date.today().isoformat(), minutes=10, chapters=[paper]))
        limited = get_plan(self.c, kg, subject=sub)
        self.assertEqual(sum(q["in_scope"] for q in limited["course_items"]), 5)
        self.assertTrue(all(t["paper_item"]["paper"] == paper for t in limited["tasks"]))
        self.assertLessEqual(limited["minutes"], 10)

    def test_old_display_grades_do_not_hide_normal_questions(self):
        from cuoti.core.scheduler import grade_review
        data = json.loads(courses.DEMO_FILE.read_text(encoding="utf-8"))
        sub = data["subject"]
        with self.c:
            courses.import_course(self.c, data)
            self.c.execute("INSERT INTO settings VALUES ('distributed_computing_2026_v1','1')")
            self.c.execute("INSERT INTO settings VALUES ('demo_course_practice_v1','1')")
            kg = KnowledgeGraph.load(self.c)
            for row in self.c.execute("SELECT id,kp_primary FROM questions WHERE subject=?", (sub,)).fetchall():
                grade_review(self.c, kg, row["kp_primary"], 3, row["id"])
        db.init_db(self.path, with_demo=True)
        plan = get_plan(self.c, KnowledgeGraph.load(self.c), subject=sub, max_questions=4)
        self.assertEqual((plan["total"], plan["done"], len(plan["course_items"])), (4, 0, 11))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM reviews").fetchone()[0], 11)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM finished").fetchone()[0], 0)

    def test_demo_upgrade_preserves_existing_work(self):
        data = json.loads(courses.DEMO_FILE.read_text(encoding="utf-8"))
        sub = data["subject"]
        with self.c:
            courses.import_course(self.c, data)
            self.c.execute("UPDATE questions SET answer='我的订正' WHERE id='Q171'")
            self.c.execute("DELETE FROM paper_items WHERE qid='Q172'")
            self.c.execute("UPDATE questions SET answer='' WHERE id='Q172'")
            self.c.execute("INSERT INTO reviews(user_id,question_id,grade) VALUES(?, 'Q171', 3)", (db.USER_ID,))
        for _ in range(2):
            db.init_db(self.path, with_demo=True)
        self.assertEqual(db.get_question(self.c,"Q171")["answer"], "我的订正")
        self.assertEqual(db.get_question(self.c,"Q172")["answer"], data["questions"][1]["answer"])
        counts = {row["subject"]: row for row in courses.counts(self.c)}
        self.assertEqual(counts[sub]["total"], 11)
        self.assertEqual(courses.course(self.c, KnowledgeGraph.load(self.c), sub)["counts"], {"passed": 1, "new": 10})
        self.assertEqual(self.c.execute("SELECT count(*) FROM paper_items").fetchone()[0], 22)

    def test_demo_preserves_other_paper_with_same_name(self):
        data = json.loads(courses.DEMO_FILE.read_text(encoding="utf-8"))
        item = data["questions"][0]
        item["stem"] = "已有的另一道题"
        data["questions"] = [item]
        with self.c:
            courses.import_course(self.c, data)
        db.init_db(self.path, with_demo=True)
        self.assertEqual(db.get_question(self.c,"Q171")["stem"], "已有的另一道题")
        sizes = self.c.execute("SELECT count(*) FROM paper_items GROUP BY paper ORDER BY count(*)")
        self.assertEqual([r[0] for r in sizes], [1,5,5,6,6])

    def test_sample_retirement_and_migration(self):
        self.assertEqual(self.c.execute("SELECT count(*) FROM questions").fetchone()[0], 138)
        self.assertIsNone(db.get_question(self.c, "Q001"))
        self.assertIsNone(db.get_question(self.c, "Q011"))
        self.assertIsNotNone(db.get_question(self.c, "Q033"))
        self.assertIsNotNone(db.get_question(self.c, "Q139"))
        self.assertFalse(any(n["stage"] in ("小学", "初中", "高中")
                             for n in KnowledgeGraph.load(self.c).nodes.values()))
        self.assertEqual(self.c.execute(
            "SELECT count(*) FROM knowledge_points WHERE stage IN ('小学','初中','高中')").fetchone()[0], 0)
        with self.c:
            self.c.execute("DELETE FROM settings WHERE k='course_bank_v1'")
            self.c.execute(
                "INSERT INTO knowledge_points(id,name,subject,stage,chapter,aliases,description) "
                "VALUES('gs_hanshu','函数概念与性质','数学','高中','函数','函数','旧高中知识点')"
            )
            for qid, source in [("Q011","seed"), ("Q012","seed"), ("Q013","seed"), ("Q200","user")]:
                self.c.execute("""INSERT INTO questions(id,subject,stem,kp_primary,source)
                                 VALUES(?,'数学','原题','gs_hanshu',?)""", (qid,source))
            self.c.execute("UPDATE questions SET answer='a_n=2n+1' WHERE id='Q011'")
            self.c.execute("UPDATE questions SET answer='我的修改' WHERE id='Q013'")
            self.c.execute("INSERT INTO study_notes VALUES('Q012','整题','gs_hanshu','原作答','订正','2026-01-01')")
            self.c.execute("INSERT INTO seen VALUES('数学','fingerprint','Q011')")
        db.init_db(self.path)
        db.init_db(self.path)
        for qid in ("Q011", "Q012", "Q013", "Q200"):
            self.assertIsNone(db.get_question(self.c, qid))
        self.assertEqual(self.c.execute(
            "SELECT count(*) FROM study_notes WHERE qid IN ('Q011','Q012','Q013','Q200')"
        ).fetchone()[0], 0)
        self.assertIsNone(self.c.execute("SELECT 1 FROM seen WHERE qid='Q011'").fetchone())
        self.assertIsNone(self.c.execute(
            "SELECT 1 FROM knowledge_points WHERE id='gs_hanshu'").fetchone())
        self.assertFalse(KnowledgeGraph.load(self.c).has("gs_hanshu"))
        self.assertEqual(self.c.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_import_not_mistakes_or_practice(self):
        rows = self.install()
        self.assertTrue(all(q["status"]=="new" and q["question_type"]=="普通题" for q in rows))
        self.assertEqual(study.overview(self.c, self.kg, SUB)["errors"], [])
        self.assertEqual(study.assessed(self.c), set())
        self.assertEqual(courses.counts(self.c)[0]["practiced"], 0)
        self.assertEqual(get_plan(self.c, self.kg, subject=SUB, max_questions=2)["total"], 2)
        q = rows[0]
        task = task_for_record(self.c, self.kg, q["id"], q["kp_primary"], SUB)
        self.assertEqual(task["paper_item"]["points"], [20,30])
        with self.assertRaises(ValueError):
            task_for_record(self.c, self.kg, q["id"], rows[1]["kp_primary"], SUB)

    def test_reimport_retains_edits_and_rejects_conflict(self):
        rows = self.install()
        with self.c:
            self.c.execute("UPDATE questions SET answer='个人订正' WHERE id=?", (rows[0]["id"],))
            self.assertEqual(courses.import_course(self.c,fixture())["existing"], 3)
        self.assertEqual(db.get_question(self.c,rows[0]["id"])["answer"], "个人订正")
        data = fixture()
        data["questions"][0]["stem"] = "不同题目"
        with self.assertRaises(ValueError), self.c:
            courses.import_course(self.c, data)

    def test_invalid_import_is_atomic(self):
        data = fixture()
        data["questions"][-1]["points"] = [0]
        with self.assertRaises(ValueError), self.c:
            courses.import_course(self.c, data)
        self.assertEqual(courses.counts(self.c), [])
        self.assertFalse(self.c.execute("SELECT 1 FROM knowledge_points WHERE subject=?",(SUB,)).fetchone())

    def test_scope_budget_and_first_study(self):
        rows = self.install()
        study.save_goal(self.c,self.kg,SUB,dict(minutes=10,deadline=date.today().isoformat(),chapters=["第二套"]))
        p = get_plan(self.c,self.kg,subject=SUB)
        self.assertEqual([t["question_id"] for t in p["tasks"]],[rows[2]["id"]])
        self.assertLessEqual(p["minutes"],10)
        with self.c:
            self.c.execute("UPDATE study_exams SET deadline=?",((date.today()-timedelta(days=1)).isoformat(),))
        self.assertIsNone(get_plan(self.c,self.kg,subject=SUB,refresh=True)["exam"])

    def test_draft_history_and_same_day_repeat(self):
        a,b,_ = self.install()
        body=dict(paper=PAPER,subject=SUB,seconds=60,answers={a["id"]:"我的过程",b["id"]:""})
        with self.c:
            courses.record_paper(self.c,self.kg,SUB,body,False)
        course=courses.course(self.c,self.kg,SUB)
        self.assertEqual(course["drafts"][0]["answers"],body["answers"])
        self.assertEqual(course["counts"],{"new":3})
        body["marks"]={a["id"]:[20,30], b["id"]:[51]}
        with self.assertRaises(ValueError), self.c:
            courses.record_paper(self.c,self.kg,SUB,body,True)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM reviews").fetchone()[0],0)
        body["marks"][b["id"]]=[12]
        with self.c:
            res=courses.record_paper(self.c,self.kg,SUB,body,True)
            self.assertEqual((res["score"],res["total"],res["updated"]), (62,100,2))
            self.assertEqual(courses.record_paper(self.c,self.kg,SUB,body,True)["updated"],0)
        course=courses.course(self.c,self.kg,SUB)
        self.assertEqual(course["drafts"],[])
        self.assertEqual(course["counts"],{"new":1,"passed":1,"retry":1})
        self.assertEqual(len(course["results"]),2)
        rid=course["results"][0]["id"]
        result=study_api.dispatch(self.c,self.kg,"GET","/api/study/result",dict(subject=SUB,id=rid))
        self.assertEqual(result["responses"][a["id"]]["marks"],[20,30])
        with self.assertRaises(ValueError):
            study_api.dispatch(self.c,self.kg,"GET","/api/study/result",dict(subject="数学",id=rid))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM reviews").fetchone()[0],2)


if __name__ == "__main__":
    unittest.main()
