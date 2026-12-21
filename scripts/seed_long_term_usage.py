"""生成当前档案的长期使用演示数据。

只改写使用轨迹类数据（题目创建时间、复习、掌握度、计划、周报、课程自测等），
不改题目内容、答案、课程资料和知识点定义。运行前会用 SQLite backup 备份当前数据库。
用法：python scripts/seed_long_term_usage.py --apply（默认写入独立演示档案；真实档案用 --profile owner）
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sqlite3
import sys
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cuoti import access
from cuoti.core import db, report, seed_kg, study, trace
from cuoti.core.kg import KnowledgeGraph
from cuoti.core.plan import get_plan, task_for_record
from cuoti.core.scheduler import bkt_update, fsrs_retrievability, fsrs_update, initial_state, interval_for

RNG = random.Random(20261221)


def backup_database(path: Path) -> Path:
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    dest = folder / f"app-before-long-use-{datetime.now():%Y%m%d-%H%M%S}.db"
    src = sqlite3.connect(path)
    out = sqlite3.connect(dest)
    try:
        src.backup(out)
    finally:
        out.close(); src.close()
    return dest


def update_created_dates(conn, start: date, today: date):
    seed_ids = [r[0] for r in conn.execute("SELECT id FROM questions WHERE source='seed' ORDER BY id")]
    # 题目创建时间落在本次模拟周期内，避免复习记录早于题目出现。
    for i, qid in enumerate(seed_ids):
        day = start - timedelta(days=9) + timedelta(days=round(i * 7 / max(1, len(seed_ids) - 1)))
        stamp = f"{day.isoformat()} {20 + (i % 3):02d}:{(i * 7) % 60:02d}:00"
        conn.execute("UPDATE questions SET created_at=? WHERE id=?", (stamp, qid))
    window = max(1, (today - start).days - 9)
    for subject in ("分布式计算", "计算机图形学"):
        rows = [r[0] for r in conn.execute(
            "SELECT id FROM questions WHERE source='user' AND subject=? ORDER BY id", (subject,))]
        for i, qid in enumerate(rows):
            day = start + timedelta(days=2 + round(i * window / max(1, len(rows) - 1)))
            stamp = f"{day.isoformat()} {20 + (i % 2):02d}:{(i * 11) % 60:02d}:00"
            conn.execute("UPDATE questions SET created_at=? WHERE id=?", (stamp, qid))


def set_initial_mastery(conn, kg, has_question: set[str]):
    for kid in kg.nodes:
        prior = seed_kg.MASTERY_SEED.get(kid)
        p = prior[0] if prior else (0.55 if kid in has_question else 0.66)
        conn.execute(
            "INSERT OR REPLACE INTO mastery(user_id,kp_id,p_mastery,stability,difficulty,"
            "last_review,next_review,reps,lapses) VALUES(?,?,?,?,?,?,?,?,?)",
            (db.USER_ID, kid, p, 1.0, 4.8, None, None, 0, 0),
        )


def _flush_mastery(conn, state):
    for kid, st in state.items():
        conn.execute(
            "UPDATE mastery SET p_mastery=?,stability=?,difficulty=?,last_review=?,next_review=?,"
            "reps=?,lapses=? WHERE user_id=? AND kp_id=?",
            (round(st["p"], 4), round(st["S"], 3), round(st["D"], 3),
             f"{st['last'].isoformat()} 20:00:00" if st["last"] else None,
             f"{st['next'].isoformat()} 20:00:00" if st["last"] else None,
             st["reps"], st["lapses"], db.USER_ID, kid),
        )


def write_report_snapshot(conn, kg, day: date):
    """在历史日期保存当时已经发生的复习和掌握度，而不是最终状态。"""
    original_dt, original_now = report.datetime, report.now_str
    frozen = datetime.combine(day, time(21, 0))
    class FrozenDateTime(original_dt):
        @classmethod
        def now(cls, tz=None):
            return frozen
    try:
        report.datetime = FrozenDateTime
        report.now_str = lambda: frozen.strftime("%Y-%m-%d %H:%M:%S")
        rep = report.weekly(conn, kg)
        week = frozen.strftime("%G-W%V")
        conn.execute(
            "INSERT OR REPLACE INTO reports(user_id,week,payload,created_at) VALUES(?,?,?,?)",
            (db.USER_ID, week, json.dumps(rep, ensure_ascii=False),
             frozen.strftime("%Y-%m-%d %H:%M:%S")),
        )
    finally:
        report.datetime, report.now_str = original_dt, original_now


def generate_historical_reports(conn, kg, snapshots):
    """按每个周末的数据库快照生成历史周报，避免所有周报读取模拟结束状态。"""
    if not snapshots:
        return
    original_dt, original_now = report.datetime, report.now_str
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for day, mastery in sorted(snapshots.items()):
                copy_path = Path(tmp) / "snapshot.db"
                copy = sqlite3.connect(copy_path)
                conn.backup(copy)
                copy.row_factory = sqlite3.Row
                cutoff = datetime.combine(day, time(23, 59, 59)).strftime("%Y-%m-%d %H:%M:%S")
                with copy:
                    copy.execute("DELETE FROM reviews WHERE ts>?", (cutoff,))
                    copy.execute("DELETE FROM evidence WHERE ts>?", (cutoff,))
                    copy.execute("DELETE FROM paper_results WHERE created>?", (cutoff,))
                    copy.execute("DELETE FROM finished WHERE day>?", (day.isoformat(),))
                    copy.execute("DELETE FROM plans")
                    copy.execute("DELETE FROM reports")
                    copy.execute("DELETE FROM mastery")
                    for row in mastery:
                        copy.execute(
                            "INSERT INTO mastery(user_id,kp_id,p_mastery,stability,difficulty,"
                            "last_review,next_review,reps,lapses) VALUES(?,?,?,?,?,?,?,?,?)",
                            (row["user_id"], row["kp_id"], row["p_mastery"], row["stability"],
                             row["difficulty"], row["last_review"], row["next_review"],
                             row["reps"], row["lapses"]),
                        )
                frozen = datetime.combine(day, time(21, 0))
                class FrozenDateTime(original_dt):
                    @classmethod
                    def now(cls, tz=None):
                        return frozen
                report.datetime = FrozenDateTime
                report.now_str = lambda _f=frozen: _f.strftime("%Y-%m-%d %H:%M:%S")
                rep = report.weekly(copy, kg)
                with conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO reports(user_id,week,payload,created_at) VALUES(?,?,?,?)",
                        (db.USER_ID, frozen.strftime("%G-W%V"),
                         json.dumps(rep, ensure_ascii=False),
                         frozen.strftime("%Y-%m-%d %H:%M:%S")),
                    )
                copy.close()
                if copy_path.exists():
                    copy_path.unlink()
    finally:
        report.datetime, report.now_str = original_dt, original_now


def simulate_reviews(conn, kg, kg_questions, start: date, today: date, report_dates=(), snapshots=None):
    state = {}
    for kid in kg.nodes:
        row = conn.execute(
            "SELECT p_mastery,stability,difficulty,reps,lapses FROM mastery WHERE user_id=? AND kp_id=?",
            (db.USER_ID, kid),
        ).fetchone()
        state[kid] = {
            "p": float(row["p_mastery"]) if row else 0.55,
            "S": float(row["stability"]) if row else 1.0,
            "D": float(row["difficulty"]) if row else 4.8,
            "reps": int(row["reps"]) if row else 0,
            "lapses": int(row["lapses"]) if row else 0,
            "last": None,
            "next": start,
        }
    finished = {(r[0], r[1]) for r in conn.execute("SELECT day,qid FROM finished")}
    total = 0
    for offset in range((today - start).days + 1):
        day = start + timedelta(days=offset)
        # 周末偶尔休息，但最后 30 天保持连续，首页可以显示真实连续学习天数。
        if day < today - timedelta(days=29) and day.weekday() == 6 and RNG.random() < 0.70:
            continue
        due = []
        for kid, st in state.items():
            if st["next"] > day:
                continue
            qs = [q for q in kg_questions.get(kid, []) if q["created"] <= day]
            if qs:
                due.append(kid)
        RNG.shuffle(due)
        if day >= today - timedelta(days=29):
            # 最后一个月保持每天有学习记录，首页的连续学习天数才符合长期使用状态。
            available = [kid for kid in state if any(
                q["created"] <= day for q in kg_questions.get(kid, []))]
            attempts = 0
            while len(due) < 3 and available and attempts < 50:
                attempts += 1
                pick = RNG.choice(available)
                if pick not in due:
                    due.append(pick)
        if not due:
            continue
        count = RNG.randint(5, 7) if day.weekday() < 5 else RNG.randint(3, 5)
        for kid in due[:count]:
            st = state[kid]
            qs = [q for q in kg_questions.get(kid, []) if q["created"] <= day]
            if not qs:
                continue
            question = RNG.choice(qs)
            elapsed = (day - st["last"]).days if st["last"] else 0
            r_before = fsrs_retrievability(elapsed, st["S"])
            success = RNG.random() < min(0.94, 0.30 + 0.42 * r_before)
            if success:
                grade = 4 if RNG.random() < 0.28 else 3
            else:
                grade = 1 if RNG.random() < 0.72 else 2
            if st["reps"] == 0:
                s_after, d_after = initial_state(grade)
            else:
                s_after, d_after = fsrs_update(st["S"], st["D"], grade, r_before)
            p_after = bkt_update(st["p"], correct=(grade >= 2))
            interval = interval_for(s_after)
            next_day = day + timedelta(days=max(1, int(round(interval))))
            ts = datetime.combine(day, time(19, 0)) + timedelta(minutes=RNG.randint(0, 100))
            conn.execute(
                "INSERT INTO reviews(user_id,question_id,kp_id,ts,grade,correct,r_before,"
                "stability_after,interval_days,source) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (db.USER_ID, question["id"], kid, ts.strftime("%Y-%m-%d %H:%M:%S"), grade,
                 int(grade >= 2), round(r_before, 3), round(s_after, 2), round(interval, 1), "review"),
            )
            conn.execute(
                "INSERT INTO evidence(kp,ts,p,s,days,correct) VALUES(?,?,?,?,?,?)",
                (kid, ts.strftime("%Y-%m-%d %H:%M:%S"), round(st["p"], 4), round(st["S"], 3),
                 round(elapsed, 2), int(grade >= 2)),
            )
            key = (day.isoformat(), question["id"])
            if key not in finished:
                conn.execute(
                    "INSERT INTO finished VALUES(?,?,?,?)",
                    (day.isoformat(), question["id"], question["subject"],
                     json.dumps({"question_id": question["id"], "kp_id": kid,
                                 "kind": "课程练习", "minutes": 8, "done": True},
                                ensure_ascii=False)),
                )
                finished.add(key)
            st.update(p=p_after, S=s_after, D=d_after, last=day, next=next_day,
                      reps=st["reps"] + 1, lapses=st["lapses"] + (1 if grade == 1 else 0))
            total += 1
        if day in report_dates:
            _flush_mastery(conn, state)
            if snapshots is not None:
                snapshots[day] = [dict(row) for row in conn.execute(
                    "SELECT * FROM mastery WHERE user_id=?", (db.USER_ID,)
                )]
            conn.commit()
    _flush_mastery(conn, state)
    return total


def simulate_course_results(conn, kg, today: date):
    papers = {}
    for row in conn.execute(
        "SELECT subject,paper,qid,detail FROM paper_items ORDER BY subject,paper,number"
    ):
        detail = json.loads(row["detail"])
        papers.setdefault((row["subject"], row["paper"]), []).append(
            (row["qid"], detail.get("points", []))
        )
    results = []
    for idx, ((subject, paper), items) in enumerate(papers.items()):
        if not items:
            continue
        stamps = [r[0] for r in conn.execute(
            "SELECT created_at FROM questions WHERE id IN (%s)" % ",".join("?" for _ in items),
            tuple(qid for qid, _ in items),
        )]
        latest_q = max(date.fromisoformat(s[:10]) for s in stamps) if stamps else today
        result_day = min(today, max(latest_q + timedelta(days=2),
                                   today - timedelta(days=8 + idx * 4)))
        score = 0
        total = 0
        responses = {}
        for qid, points in items:
            marks = []
            for point in points:
                ratio = RNG.choice([0.6, 0.75, 0.85, 1.0, 1.0])
                mark = min(point, int(round(point * ratio)))
                marks.append(mark)
                score += mark
                total += point
            responses[qid] = {"work": "作答内容已保存，按评分要点自评。", "marks": marks, "points": points}
        created = f"{result_day.isoformat()} 20:30:00"
        conn.execute(
            "INSERT INTO paper_results(subject,paper,created,score,total,seconds,responses) "
            "VALUES(?,?,?,?,?,?,?)",
            (subject, paper, created, score, total, RNG.randint(1500, 4800),
             json.dumps(responses, ensure_ascii=False)),
        )
        # 交卷记录必须同步形成题目作答记录，否则卷面有分数、单题仍显示“未练”。
        for qid, points in items:
            marks = responses[qid]["marks"]
            fraction = sum(marks) / max(1, sum(points))
            grade = 4 if fraction == 1 else 3 if fraction >= .8 else 2 if fraction >= .6 else 1
            question = db.get_question(conn, qid)
            if not question:
                continue
            if not conn.execute(
                "SELECT 1 FROM reviews WHERE user_id=? AND question_id=? LIMIT 1",
                (db.USER_ID, qid),
            ).fetchone():
                conn.execute(
                    "INSERT INTO reviews(user_id,question_id,kp_id,ts,grade,correct,r_before,"
                    "stability_after,interval_days,source) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (db.USER_ID, qid, question["kp_primary"], created, grade, int(grade >= 2),
                     0.85, 1.0, 1.0, "review"),
                )
            if not conn.execute("SELECT 1 FROM finished WHERE day=? AND qid=?",
                                (result_day.isoformat(), qid)).fetchone():
                try:
                    task = task_for_record(conn, kg, qid, question["kp_primary"], subject)
                    task["kind"] = "整卷自测"
                    task["done"] = True
                except ValueError:
                    task = {"question_id": qid, "kp_id": question["kp_primary"],
                            "kind": "整卷自测", "minutes": 8, "done": True}
                conn.execute(
                    "INSERT OR IGNORE INTO finished VALUES(?,?,?,?)",
                    (result_day.isoformat(), qid, subject,
                     json.dumps(task, ensure_ascii=False)),
                )
        results.append((subject, paper, score, total, result_day))
        if idx == 0:
            draft = {qid: "这是一次尚未提交的作答，保留在本地。" for qid, _ in items}
            conn.execute(
                "INSERT OR REPLACE INTO paper_drafts VALUES(?,?,?,?,?)",
                (subject, paper, (today - timedelta(hours=2)).strftime("%Y-%m-%d 19:15:00"),
                 RNG.randint(900, 2400), json.dumps(draft, ensure_ascii=False)),
            )
    return results


def study_goals(conn, kg, today: date):
    for subject, days, minutes in (("分布式计算", 17, 45), ("计算机图形学", 20, 50)):
        if not any(kg.has(k) and kg.node(k)["subject"] == subject for k in kg.nodes):
            continue
        study.save_goal(conn, kg, subject, {
            "deadline": (today + timedelta(days=days)).isoformat(),
            "minutes": minutes,
            "chapters": [],
        })


def simulate_plan(conn, kg):
    subjects = sorted({n["subject"] for n in kg.nodes.values() if n.get("subject")})
    for subject in subjects:
        get_plan(conn, kg, subject=subject, max_questions=4)


def generate_reports(conn, kg, today: date, weeks=5):
    original_dt, original_now = report.datetime, report.now_str
    try:
        for i in range(weeks):
            day = today - timedelta(days=7 * i)
            frozen = datetime.combine(day, time(21, 0))
            class FrozenDateTime(original_dt):
                @classmethod
                def now(cls, tz=None):
                    return frozen
            report.datetime = FrozenDateTime
            report.now_str = lambda _f=frozen: _f.strftime("%Y-%m-%d %H:%M:%S")
            rep = report.weekly(conn, kg)
            week = frozen.strftime("%G-W%V")
            conn.execute(
                "INSERT INTO reports(user_id,week,payload,created_at) VALUES(?,?,?,?)",
                (db.USER_ID, week, json.dumps(rep, ensure_ascii=False),
                 frozen.strftime("%Y-%m-%d %H:%M:%S")),
            )
    finally:
        report.datetime, report.now_str = original_dt, original_now


def generate_traces(conn, kg):
    rows = conn.execute(
        "SELECT id,kp_primary FROM questions WHERE source='user' ORDER BY id LIMIT 5"
    ).fetchall()
    for row in rows:
        trace.infer(conn, kg, [row["kp_primary"]], question_id=row["id"], save=True)


def apply(conn, kg, start: date, today: date):
    # 使用记录是本脚本负责重建的部分；题目、知识点、课程资料保持不动。
    for table in ("reviews", "evidence", "finished", "plans", "reports",
                  "paper_results", "paper_drafts", "study_exams", "traces"):
        conn.execute(f"DELETE FROM {table}")
    conn.commit()
    update_created_dates(conn, start, today)
    conn.commit()
    has_question = {r[0] for r in conn.execute("SELECT DISTINCT kp_primary FROM questions")}
    set_initial_mastery(conn, kg, has_question)
    conn.commit()
    kg_questions = {}
    for row in conn.execute("SELECT id,subject,kp_primary,created_at FROM questions"):
        try:
            created = date.fromisoformat(row["created_at"][:10])
        except (TypeError, ValueError):
            continue
        if kg.has(row["kp_primary"]) and kg.node(row["kp_primary"])["subject"] == row["subject"]:
            kg_questions.setdefault(row["kp_primary"], []).append(
                {"id": row["id"], "subject": row["subject"], "created": created})
    days = max(1, (today - start).days + 1)
    weeks = max(4, min(12, (days + 6) // 7))
    report_dates = {today - timedelta(days=7 * i) for i in range(weeks)}
    snapshots = {}
    review_count = simulate_reviews(conn, kg, kg_questions, start, today,
                                    report_dates, snapshots=snapshots)
    conn.commit()
    # 今日已完成任务需要完整 payload，计划重组时会读取题干和用时。
    for row in conn.execute(
        "SELECT f.qid,f.subject,q.kp_primary AS kp_id FROM finished f "
        "JOIN questions q ON q.id=f.qid WHERE f.day=?", (today.isoformat(),)
    ).fetchall():
        task = task_for_record(conn, kg, row["qid"], row["kp_id"], row["subject"])
        if task:
            conn.execute("UPDATE finished SET payload=? WHERE day=? AND qid=?",
                         (json.dumps(task, ensure_ascii=False), today.isoformat(), row["qid"]))
    conn.commit()
    paper_results = simulate_course_results(conn, kg, today)
    study_goals(conn, kg, today)
    conn.commit()
    simulate_plan(conn, kg)
    conn.commit()
    generate_historical_reports(conn, kg, snapshots)
    generate_traces(conn, kg)
    conn.execute("INSERT OR REPLACE INTO settings VALUES('usage_sim_v1',?)", (db.now_str(),))
    conn.commit()
    return review_count, paper_results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="确认写入目标档案")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--profile", default="demo", help="默认写入独立演示档案；真实档案用 owner")
    args = ap.parse_args()
    if not args.apply:
        print("这是演示数据写入脚本。确认后请加 --apply；默认目标为独立演示档案 demo。")
        return
    access.profile.set(args.profile)
    db_path = Path(db.db_file())
    if not db_path.exists():
        db.init_db(db_path, with_demo=True)
    backup = backup_database(db_path)
    print("profile", args.profile, "backup", backup)
    conn = db.get_conn()
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        kg = KnowledgeGraph.load(conn)
        today = date.today()
        start = today - timedelta(days=args.days - 1)
        reviews, papers = apply(conn, kg, start, today)
        row = conn.execute(
            "SELECT COUNT(*) n, COUNT(DISTINCT date(ts)) d, MIN(ts) a, MAX(ts) b, "
            "ROUND(AVG(correct),3) acc FROM reviews"
        ).fetchone()
        m = conn.execute("SELECT ROUND(AVG(p_mastery),3) p FROM mastery").fetchone()[0]
        print("reviews", row["n"], "days", row["d"], row["a"], "->", row["b"], "accuracy", row["acc"])
        print("mastery avg", m, "reports", conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0],
              "paper_results", len(papers), "plans", conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0],
              "traces", conn.execute("SELECT COUNT(*) FROM traces").fetchone()[0],
              "exams", conn.execute("SELECT COUNT(*) FROM study_exams").fetchone()[0])
    finally:
        conn.close()


if __name__ == "__main__":
    main()
