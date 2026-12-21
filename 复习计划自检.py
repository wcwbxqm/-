"""复习计划自检：独立临时数据库，检查题号范围、默认计划和考试排题。"""
from __future__ import annotations

import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from cuoti.core import courses, db, study
from cuoti.core.kg import KnowledgeGraph
from cuoti.core.plan import get_plan
from cuoti.core.scheduler import grade_review


def main() -> int:
    pending = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "selfcheck.db"
        db.init_db(path, with_demo=True)
        conn = db.get_conn(path)
        kg = KnowledgeGraph.load(conn)
        subjects = sorted({n["subject"] for n in kg.nodes.values() if n.get("subject")})
        reviews = conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
        if reviews:
            pending.append(f"新档案出现自动评分：{reviews} 条")
        for subject in ("分布式计算", "计算机图形学"):
            plan = get_plan(conn, kg, subject=subject, max_questions=4)
            course = courses.course(conn, kg, subject)
            if course["counts"] != {"new": 11}:
                pending.append(f"{subject} 新档案计数不是 0/11：{course['counts']}")
            if plan["total"] != 4 or len(plan["course_items"]) != 11:
                pending.append(f"{subject} 默认计划不是 4+7：{plan['total']} / {len(plan['course_items'])}")
            if sum(not q["today"] for q in plan["course_items"]) != 7:
                pending.append(f"{subject} 其余题不是 7 道")
        for subject in subjects:
            expected = conn.execute("SELECT COUNT(*) FROM questions WHERE subject=?", (subject,)).fetchone()[0]
            overview = study.overview(conn, kg, subject)
            if len(overview["questions"]) != expected:
                pending.append(f"{subject} 学习分析关联题 {len(overview['questions'])} != {expected}")
        # 每科设置 5 天后、每天 30 分钟、全部章节的考试计划。
        for subject in subjects:
            study.save_goal(conn, kg, subject, {
                "deadline": (date.today() + timedelta(days=5)).isoformat(),
                "minutes": 30, "chapters": [],
            })
            plan = get_plan(conn, kg, subject=subject, max_questions=4)
            if plan["total"] < 1:
                pending.append(f"{subject} 考试计划没有排入题库题目：{plan['total']}")
            if plan["total"] and not all(t.get("question_id") for t in plan["tasks"]):
                pending.append(f"{subject} 考试计划缺少题号")
        # 手动评分一次，重启后必须保留。
        row = conn.execute(
            "SELECT q.id,q.kp_primary FROM questions q JOIN paper_items i ON i.qid=q.id "
            "WHERE q.subject='计算机图形学' ORDER BY q.id LIMIT 1"
        ).fetchone()
        grade_review(conn, kg, row["kp_primary"], 3, row["id"])
        conn.commit()
        conn.close()
        db.init_db(path, with_demo=True)
        conn = db.get_conn(path)
        kept = conn.execute("SELECT COUNT(*) FROM reviews WHERE question_id=?", (row["id"],)).fetchone()[0]
        if kept != 1:
            pending.append(f"重启后手动评分记录数量异常：{kept}")
        conn.close()
    if pending:
        print("待核对项：")
        for item in pending:
            print("-", item)
        return 1
    print("复习计划自检通过：题目范围、默认计划、考试排题和重启保留均正常。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
