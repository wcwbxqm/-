"""仅在独立目录构造 30 天的合成日志。"""

from __future__ import annotations

import random
import sys
from datetime import datetime, timedelta

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))

import os
from pathlib import Path

os.environ.update(
    CUOTI_DATA_DIR=str(Path(__file__).resolve().parents[1] / "data" / "simulation"),
    LLM_API_KEY="",
    CUOTI_WEB_SEARCH="0",
    CUOTI_SEED_HISTORY="0",
)
from cuoti.core.db import USER_ID, get_conn, init_db, interval_for
from cuoti.core.kg import KnowledgeGraph
from cuoti.core.plan import get_plan
from cuoti.core.scheduler import (
    bkt_update,
    fsrs_retrievability,
    fsrs_update,
    grade_review,
    initial_state,
)

rng = random.Random(20261219)
NOW = datetime.now()
TODAY = NOW.date()
DAYS = 30

init_db(reset=True)
conn = get_conn()
kg = KnowledgeGraph.load(conn)

# 选取已经有题目的知识点，优先覆盖计算机四门课程，同时保留数学/物理
CS_SUBJECTS = {"数据结构", "计算机组成原理", "操作系统", "计算机网络"}
rows = conn.execute(
    "SELECT kp_primary, subject, COUNT(*) AS n FROM questions "
    "GROUP BY kp_primary, subject ORDER BY subject, kp_primary"
).fetchall()
cs = [r["kp_primary"] for r in rows if r["subject"] in CS_SUBJECTS]
math = [r["kp_primary"] for r in rows if r["subject"] == "数学"]
phys = [r["kp_primary"] for r in rows if r["subject"] == "物理"]
active = list(dict.fromkeys(cs[:40] + math[:12] + phys[:8]))

state = {}
for kp in active:
    r = conn.execute(
        "SELECT p_mastery, stability, difficulty, reps, lapses FROM mastery WHERE user_id=? AND kp_id=?",
        (USER_ID, kp),
    ).fetchone()
    state[kp] = {
        "p": float(r["p_mastery"]) if r else 0.5,
        "S": float(r["stability"]) if r else 1.0,
        "D": float(r["difficulty"]) if r else 4.8,
        "last": None,
        "next": TODAY - timedelta(days=1),
        "reps": int(r["reps"]) if r else 0,
        "lapses": int(r["lapses"]) if r else 0,
    }

reviewed_today = set()
total_reviews = 0
for offset in range(1 - DAYS, 1):
    day = TODAY + timedelta(days=offset)
    due = [kp for kp, st in state.items() if st["last"] is None or st["next"] <= day]
    due.sort(key=lambda kp: (state[kp]["next"], state[kp]["p"]))
    # 每天保证至少 2 条，最多 5 条，避免数据集过度膨胀
    chosen = due[:5]
    if len(chosen) < 2:
        rest = [kp for kp in active if kp not in chosen and state[kp]["last"] != day]
        rest.sort(key=lambda kp: (state[kp]["last"] or day - timedelta(days=90), state[kp]["p"]))
        chosen += rest[: 2 - len(chosen)]
    for kp in chosen:
        st = state[kp]
        elapsed = (day - st["last"]).days if st["last"] else 0
        r_before = fsrs_retrievability(elapsed, st["S"])
        success = rng.random() < min(0.95, 0.05 + 0.82 * r_before)
        if success:
            grade = 4 if r_before > 0.90 else 3
        else:
            grade = 1
        if st["reps"] == 0:
            s_after, d_after = initial_state(grade)
        else:
            s_after, d_after = fsrs_update(st["S"], st["D"], grade, r_before)
        p_after = bkt_update(st["p"], correct=(grade >= 2))
        interval = interval_for(s_after)
        ts = (datetime.combine(day, datetime.min.time()) + timedelta(hours=20)).strftime("%Y-%m-%d %H:%M:%S")
        next_day = day + timedelta(days=max(1, int(round(interval))))
        conn.execute(
            "INSERT INTO reviews(user_id,question_id,kp_id,ts,grade,correct,r_before,"
            "stability_after,interval_days,source) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                USER_ID,
                None,
                kp,
                ts,
                grade,
                1 if grade >= 2 else 0,
                round(r_before, 3),
                round(s_after, 2),
                round(interval, 1),
                "sim-long",
            ),
        )
        conn.execute(
            "INSERT INTO mastery(user_id,kp_id,p_mastery,stability,difficulty,last_review,next_review,"
            "reps,lapses) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id,kp_id) DO UPDATE SET "
            "p_mastery=excluded.p_mastery, stability=excluded.stability, difficulty=excluded.difficulty,"
            " last_review=excluded.last_review, next_review=excluded.next_review, reps=excluded.reps, lapses=excluded.lapses",
            (
                USER_ID,
                kp,
                p_after,
                s_after,
                d_after,
                ts,
                next_day.strftime("%Y-%m-%d 20:00:00"),
                st["reps"] + 1,
                st["lapses"] + (1 if grade == 1 else 0),
            ),
        )
        st.update(
            p=p_after,
            S=s_after,
            D=d_after,
            last=day,
            next=next_day,
            reps=st["reps"] + 1,
            lapses=st["lapses"] + (1 if grade == 1 else 0),
        )
        total_reviews += 1
        reviewed_today.add(kp)

conn.commit()

# 今天先完成数据结构的前 2 道题，让首页/计划呈现“正在进行”的状态
plan = get_plan(conn, kg, subject="数据结构", max_questions=4)
for task in plan.get("tasks", [])[:2]:
    grade_review(conn, kg, task["kp_id"], 3, question_id=task.get("question_id"))

conn.execute("DELETE FROM evidence")
conn.commit()
m = conn.execute(
    "SELECT AVG(p_mastery) AS p, SUM(p_mastery < 0.6) AS weak FROM mastery WHERE user_id=?", (USER_ID,)
).fetchone()
week = conn.execute(
    "SELECT COUNT(*) AS n, AVG(correct) AS acc FROM reviews WHERE user_id=? AND datetime(ts)>=datetime('now','-7 day')",
    (USER_ID,),
).fetchone()
dates = {r[0] for r in conn.execute("SELECT DISTINCT date(ts) FROM reviews WHERE user_id=?", (USER_ID,))}
streak, d = 0, TODAY
while d.strftime("%Y-%m-%d") in dates:
    streak += 1
    d -= timedelta(days=1)
print("simulation done")
print("total reviews", conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0])
print("week reviews", week["n"], "accuracy", round(float(week["acc"] or 0), 3))
print("streak", streak, "avg mastery", round(float(m["p"] or 0), 3), "weak", int(m["weak"] or 0))
print("plan", get_plan(conn, kg, subject="数据结构", max_questions=4).get("total"))
