# -*- coding: utf-8 -*-
"""自适应复习排期：FSRS-lite 记忆通道 + BKT 掌握通道 + 前置门控。

- 记忆通道：FSRS-4.5 的可提取性函数与稳定性更新（Ye, 2024; Wozniak, 1990）
- 掌握通道：贝叶斯知识追踪 BKT（Corbett & Anderson, 1995）
- 前置门控：先修未达标时优先补前置（课程学习的 prerequisite gating 思想）
"""

from __future__ import annotations

import json
import math
import os
import sqlite3
from datetime import datetime, timedelta

from .config import BKT_GUESS, BKT_LEARN, BKT_SLIP, FSRS_DECAY, FSRS_FACTOR
from .db import USER_ID, days_between, interval_for, mastery_map, now_str, record_review
from .kg import KnowledgeGraph
from .personal import parameters

# FSRS-4.5 默认参数（open-spaced-repetition/free-spaced-repetition-scheduler）
W = [
    0.4872,
    1.4003,
    3.7145,
    13.8206,
    5.1618,
    1.2298,
    0.8975,
    0.031,
    1.6474,
    0.1367,
    1.0461,
    2.1072,
    0.0793,
    0.3246,
    1.587,
    0.2272,
    2.8755,
]


def fsrs_weights(raw):
    values = json.loads(raw)
    if (
        not isinstance(values, list)
        or len(values) != 17
        or not all(type(v) in (float, int) and 0 < v <= 30 for v in values)
    ):
        raise ValueError("FSRS_WEIGHTS 需要 17 个 (0,30] 范围内的数值")
    if values[7] > 1 or values[15] > 1 or values[16] < 1:
        raise ValueError("检查 FSRS 均值回归与难度倍率")
    return values


if os.getenv("FSRS_WEIGHTS"):
    W = fsrs_weights(os.environ["FSRS_WEIGHTS"])


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def bkt_update(p: float, correct: bool, params=None, learning=True) -> float:
    slip = (params or {}).get("slip", BKT_SLIP)
    guess = (params or {}).get("guess", BKT_GUESS)
    p = _clamp(p, 0.01, 0.99)
    if correct:
        num = p * (1 - slip)
        den = num + (1 - p) * guess
    else:
        num = p * slip
        den = num + (1 - p) * (1 - guess)
    p_obs = num / den if den > 1e-9 else p
    p_new = p_obs + (1 - p_obs) * (BKT_LEARN if learning else 0)
    return _clamp(p_new, 0.01, 0.99)


def fsrs_retrievability(elapsed_days: float, stability: float) -> float:
    s = max(stability, 0.1)
    return (1.0 + FSRS_FACTOR * max(elapsed_days, 0.0) / s) ** FSRS_DECAY


def fsrs_update(stability: float, difficulty: float, grade: int, r: float) -> tuple[float, float]:
    """grade: 1=again, 2=hard, 3=good, 4=easy。返回 (S', D')。"""
    grade = int(_clamp(grade, 1, 4))
    S = max(stability, 0.1)
    D = _clamp(difficulty, 1.0, 10.0)
    R = _clamp(r, 0.05, 0.99)

    # 难度更新 + 均值回归
    d0 = _clamp(W[4] - math.exp(W[5] * (grade - 1)) + 1.0, 1.0, 10.0)
    d_next = D - W[6] * (grade - 3)
    d_next = W[7] * d0 + (1 - W[7]) * d_next
    d_next = _clamp(d_next, 1.0, 10.0)

    if grade == 1:  # 遗忘
        s_next = W[11] * (D ** -W[12]) * ((S + 1) ** W[13] - 1) * math.exp(W[14] * (1 - R))
    else:  # 成功提取
        hard_penalty = W[15] if grade == 2 else 1.0
        easy_bonus = W[16] if grade == 4 else 1.0
        s_next = S * (
            1.0
            + math.exp(W[8])
            * (11 - D)
            * (S ** -W[9])
            * (math.exp(W[10] * (1 - R)) - 1.0)
            * hard_penalty
            * easy_bonus
        )
    return _clamp(s_next, 0.25, 365.0), d_next


def initial_state(grade: int = 3) -> tuple[float, float]:
    grade = int(_clamp(grade, 1, 4))
    s = W[grade - 1]
    d = _clamp(W[4] - math.exp(W[5] * (grade - 1)) + 1.0, 1.0, 10.0)
    return s, d


def _default_row() -> dict:
    return {
        "p_mastery": 0.5,
        "stability": 1.0,
        "difficulty": 5.0,
        "last_review": None,
        "next_review": None,
        "reps": 0,
        "lapses": 0,
    }


def _error_count(conn: sqlite3.Connection, kp_id: str, days: int = 14, user_id: str = USER_ID) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM reviews WHERE user_id=? AND kp_id=? AND correct=0 "
        "AND datetime(ts) >= datetime('now', ?)",
        (user_id, kp_id, f"-{days} day"),
    ).fetchone()
    return int(row["n"]) if row else 0


def _recent_reviews(
    conn: sqlite3.Connection, kp_id: str, days: int = 30, user_id: str = USER_ID
) -> list[dict]:
    rows = conn.execute(
        "SELECT ts,grade,correct,r_before,interval_days FROM reviews WHERE user_id=? AND kp_id=? "
        "AND datetime(ts) >= datetime('now', ?) ORDER BY datetime(ts) DESC",
        (user_id, kp_id, f"-{days} day"),
    ).fetchall()
    return [dict(r) for r in rows]


def due_items(
    conn: sqlite3.Connection, kg: KnowledgeGraph, user_id: str = USER_ID, limit: int = 12, subject: str = ""
) -> dict:
    par = parameters(conn)
    m_map = mastery_map(conn, user_id)
    q_counts = {
        r["kp_primary"]: r["n"]
        for r in conn.execute("SELECT kp_primary, COUNT(*) AS n FROM questions GROUP BY kp_primary")
    }

    # 候选：有掌握度记录 / 有错题 / 是错题知识点的先修
    candidate_ids = set(m_map.keys())
    candidate_ids.update(q_counts.keys())
    for kp in list(q_counts.keys()):
        for anc in kg.ancestors(kp, max_depth=3):
            candidate_ids.add(anc)

    now = datetime.now()
    items = []
    error_counts = dict(
        conn.execute(
            "SELECT kp_id,COUNT(*) FROM reviews WHERE user_id=? AND correct=0 AND ts>=datetime('now','localtime','-14 days') GROUP BY kp_id",
            (user_id,),
        )
    )
    recent = {
        r[0]
        for r in conn.execute(
            "SELECT kp_primary FROM questions WHERE source='user' AND question_type='错题' AND created_at>=datetime('now','localtime','-14 days')"
        )
    }
    for kp_id in sorted(candidate_ids):
        if not kg.has(kp_id):
            continue
        node = kg.node(kp_id)
        if subject and node.get("subject") != subject:
            continue
        row = dict(m_map.get(kp_id, _default_row()))
        p = float(row.get("p_mastery", 0.5))
        s = float(row.get("stability", 1.0))
        d = float(row.get("difficulty", 5.0))
        last = row.get("last_review")
        elapsed = days_between(last, now_str()) if last else 0.0
        r = fsrs_retrievability(elapsed, s * par["scale"])
        due_at = (
            datetime.strptime(last[:19], "%Y-%m-%d %H:%M:%S")
            + timedelta(days=interval_for(s * par["scale"], par["target"]))
            if last
            else now
        )
        overdue = (now - due_at).total_seconds() / 86400.0
        errors = error_counts.get(kp_id, 0)

        reasons = []
        if last and overdue >= 0:
            reasons.append({"type": "memory", "text": f"记忆保留率降至 {r:.0%}（目标 {par['target']:.0%}）"})
        elif not last:
            reasons.append({"type": "new", "text": "尚未复习"})
        if p < par["gate"]:
            reasons.append({"type": "mastery", "text": f"掌握度 {p:.0%}，低于 {par['gate']:.0%} 阈值"})
        if errors:
            reasons.append({"type": "error", "text": f"近 14 天在该知识点出错 {errors} 次"})

        gates = []
        for parent, w in kg.direct_prereqs(kp_id):
            pm = float(m_map.get(parent, {}).get("p_mastery", 0.5))
            if pm < par["gate"]:
                gates.append({"id": parent, "name": kg.name(parent), "mastery": round(pm, 3), "weight": w})
        if gates:
            gates.sort(key=lambda g: -(1 - g["mastery"]) * g["weight"])
            top_gate = gates[0]
            reasons.append(
                {
                    "type": "prereq",
                    "text": f"前置「{top_gate['name']}」仅 {top_gate['mastery']:.0%}，先补再回来",
                }
            )

        memory_need = 1.0 - r
        mastery_need = 1.0 - p
        error_pressure = min(1.0, errors / 4.0)
        priority = 0.45 * memory_need + 0.35 * mastery_need + 0.20 * error_pressure
        if last and overdue >= 0:
            priority += 0.12 + min(0.10, overdue / 30.0)
        if gates:
            priority += 0.06
        if kp_id in recent:
            priority += 0.32
            reasons.append({"type": "record", "text": "近期新增错题"})
        if par["focus"] == "基础巩固":
            priority += 0.35 * mastery_need + 0.16 * bool(gates)
        elif par["focus"] == "提高":
            priority += 0.3 * p + 0.15 * bool(kg.direct_prereqs(kp_id))
        elif par["focus"] == "考试冲刺":
            priority += 0.4 * memory_need + 0.24 * error_pressure + 0.09 * (kp_id in recent)
        if not reasons:
            continue

        items.append(
            {
                "kp_id": kp_id,
                "name": node["name"],
                "subject": node["subject"],
                "stage": node["stage"],
                "chapter": node["chapter"],
                "mastery": round(p, 3),
                "stability": round(s, 2),
                "difficulty": round(d, 2),
                "retrievability": round(r, 3),
                "overdue_days": round(overdue, 1),
                "errors_14d": errors,
                "reason": reasons[0]["text"],
                "reasons": reasons,
                "gated_by": gates,
                "priority": round(priority, 4),
                "question_count": int(q_counts.get(kp_id, 0)),
                "action": _suggest_action(node, p, gates, par["gate"]),
            }
        )

    items.sort(key=lambda x: -x["priority"])
    top = items[:limit]
    return {
        "date": now.strftime("%Y-%m-%d"),
        "total_candidates": len(items),
        "items": top,
        "summary": {
            "memory_due": sum(1 for i in items if any(x["type"] == "memory" for x in i["reasons"])),
            "mastery_gap": sum(1 for i in items if any(x["type"] == "mastery" for x in i["reasons"])),
            "prereq_blocked": sum(1 for i in items if i["gated_by"]),
            "planned_minutes": min(60, 4 * len(top) + 6),
        },
    }


def _suggest_action(node: dict, p: float, gates: list[dict], threshold: float) -> str:
    if gates:
        return f"先补「{gates[0]['name']}」的概念与例题，再回到「{node['name']}」"
    if p < 0.4:
        return "回看概念 + 重做 2 道基础题，口述解题步骤"
    if p < threshold:
        return "完成 2 道变式题，重点检查易错步骤"
    return "限时 1 道综合题，保持提取练习"


def grade_review(
    conn: sqlite3.Connection,
    kg: KnowledgeGraph,
    kp_id: str,
    grade: int,
    question_id: str | None = None,
    user_id: str = USER_ID,
) -> dict:
    par = parameters(conn)
    m_map = mastery_map(conn, user_id)
    row = dict(m_map.get(kp_id, _default_row()))
    p = float(row.get("p_mastery", 0.5))
    s = float(row.get("stability", 1.0))
    d = float(row.get("difficulty", 5.0))
    reps = int(row.get("reps", 0))
    lapses = int(row.get("lapses", 0))
    last = row.get("last_review")
    elapsed = days_between(last, now_str()) if last else 0.0
    r_before = fsrs_retrievability(elapsed, s * par["scale"])

    if reps == 0:
        # 首次复习只使用 FSRS 的初始状态，不再叠加一次稳定性更新。
        s_after, d_after = initial_state(grade)
    else:
        s_after, d_after = fsrs_update(s, d, grade, r_before)

    p_after = bkt_update(p, correct=(grade >= 2), params=par)
    interval = interval_for(s_after * par["scale"], par["target"])
    next_review = datetime.now() + timedelta(days=interval)
    reps += 1
    lapses += 1 if grade == 1 else 0

    conn.execute(
        "INSERT INTO mastery(user_id,kp_id,p_mastery,stability,difficulty,last_review,next_review,"
        "reps,lapses) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id,kp_id) DO UPDATE SET "
        "p_mastery=excluded.p_mastery, stability=excluded.stability, difficulty=excluded.difficulty,"
        " last_review=excluded.last_review, next_review=excluded.next_review, reps=excluded.reps,"
        " lapses=excluded.lapses",
        (
            user_id,
            kp_id,
            p_after,
            s_after,
            d_after,
            now_str(),
            next_review.strftime("%Y-%m-%d %H:%M:%S"),
            reps,
            lapses,
        ),
    )
    conn.execute(
        "INSERT INTO evidence(kp,ts,p,s,days,correct) VALUES(?,?,?,?,?,?)",
        (kp_id, now_str(), p, s, max(elapsed, 0) if reps else 0, int(grade >= 2)),
    )
    record_review(
        conn, question_id, kp_id, grade, r_before, s_after, interval, source="review", user_id=user_id
    )

    status = {1: "遗忘", 2: "困难", 3: "良好", 4: "轻松"}[int(_clamp(grade, 1, 4))]
    return {
        "kp_id": kp_id,
        "name": kg.name(kp_id),
        "grade": grade,
        "status": status,
        "mastery_before": round(p, 3),
        "mastery_after": round(p_after, 3),
        "stability_before": round(s, 2),
        "stability_after": round(s_after, 2),
        "difficulty_after": round(d_after, 2),
        "retrievability_before": round(r_before, 3),
        "interval_days": round(interval, 1),
        "next_review": next_review.strftime("%Y-%m-%d"),
        "reps": reps,
        "lapses": lapses,
        "parameters": par,
        "explain": _explain_grade(grade, p, p_after, s, s_after, interval),
    }


def _explain_grade(grade: int, p0: float, p1: float, s0: float, s1: float, interval: float) -> str:
    if grade == 1:
        return "这次先标记为遗忘，系统会把这道题更早排回来，并优先补相关前置。"
    return "这次完成得不错，系统已把下次复习时间相应后移。"


def readiness(conn: sqlite3.Connection, kg: KnowledgeGraph, kp_id: str, user_id: str = USER_ID) -> dict:
    """知识点就绪度：自身掌握度 + 先修达标率。"""
    par = parameters(conn)
    m_map = mastery_map(conn, user_id)
    self_m = float(m_map.get(kp_id, {}).get("p_mastery", 0.5))
    prereqs = []
    for parent, w in kg.direct_prereqs(kp_id):
        pm = float(m_map.get(parent, {}).get("p_mastery", 0.5))
        prereqs.append(
            {
                "id": parent,
                "name": kg.name(parent),
                "mastery": round(pm, 3),
                "pass": pm >= par["gate"],
                "weight": w,
            }
        )
    rate = (sum(1 for p in prereqs if p["pass"]) / len(prereqs)) if prereqs else 1.0
    return {
        "kp_id": kp_id,
        "name": kg.name(kp_id),
        "mastery": round(self_m, 3),
        "prereqs": prereqs,
        "prereq_pass_rate": round(rate, 3),
        "ready": self_m >= par["gate"] and rate >= 1.0,
        "score": round(0.6 * self_m + 0.4 * rate, 3),
    }
