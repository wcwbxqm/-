# -*- coding: utf-8 -*-
"""每日复习计划：把「知识点优先级」落成具体题目。

设计目标：
1. 每天生成一份稳定的题目清单（当天缓存，避免刷新页面就换题）；
2. 先补前置、再练本题，难度贴近当前掌握度；
3. 完成状态由当天复习日志实时计算，支持进度展示与重新规划。
"""

from __future__ import annotations

from collections import defaultdict
import json
import random
import sqlite3
from datetime import datetime

from .db import USER_ID, days_between, get_preferences, mastery_map, now_str, retrievability
from .personal import parameters
from .kg import KnowledgeGraph
from .quality import check_answer
from .question_gen import generate_for_plan, generate_question
from .scheduler import due_items
from .study import exam_coverage
from . import llm

MAX_QUESTIONS = 8
MAX_KPS = 6
MAX_MODEL_QUESTIONS_PER_DAY = 2


def _rows(conn: sqlite3.Connection, kp_id: str, subject: str = "", allow_seed: bool = True) -> list[dict]:
    rows = []
    sql = "SELECT id,stem,formulas,answer,difficulty,error_type,kp_primary,subject,source,question_type "
    sql += "FROM questions WHERE kp_primary=?"
    args: list = [kp_id]
    if subject:
        sql += " AND subject=?"
        args.append(subject)
    if not allow_seed:
        sql += " AND source != 'seed'"
    sql += " AND TRIM(answer)!='' ORDER BY (source='user' AND question_type='错题') DESC,difficulty LIMIT 120"
    for r in conn.execute(sql, args):
        d = dict(r)
        try:
            d["formulas"] = json.loads(d.get("formulas") or "[]")
        except json.JSONDecodeError:
            d["formulas"] = []
        rows.append(d)
    return rows


def _questions_for(
    conn: sqlite3.Connection, kg: KnowledgeGraph, kp_id: str, subject: str = "", allow_seed: bool = True
) -> list[dict]:
    """优先使用已有题库；题库没有对应题时再由知识点生成。"""
    rows = _rows(conn, kp_id, subject, allow_seed)
    if rows:
        return rows
    for anc in kg.ancestors(kp_id, max_depth=2):
        rows = _rows(conn, anc, subject, allow_seed)
        if rows:
            return rows
    for desc in kg.descendants(kp_id, max_depth=1):
        rows = _rows(conn, desc, subject, allow_seed)
        if rows:
            return rows
    return []


def _pick(
    candidates: list[dict], mastery: float, used: set[str], reviewed: set[str], focus="均衡"
) -> dict | None:
    pool = [q for q in candidates if q["id"] not in used and q["id"] not in reviewed]
    if not pool:
        return None
    target = 0.35 if mastery < 0.4 else (0.62 if mastery < 0.6 else 0.72)

    target = {"基础巩固": 0.3, "提高": 0.8, "考试冲刺": 0.65}.get(focus, target)

    def key(q: dict):
        done = 0 if q["source"] == "user" and q["question_type"] == "错题" else 1
        diff = abs(float(q.get("difficulty") or 0.5) - target)
        return (done, diff, float(q.get("difficulty") or 0.5))

    pool.sort(key=key)
    return pool[0]


def _reason(mastery: float, retrievability: float, errors: int) -> str:
    if mastery < 0.4:
        return "掌握度偏低，先用基础题打底"
    if mastery < 0.6:
        return "还没达到熟练，练一道变式巩固"
    if errors:
        return "最近在这类题上失分，需要重做"
    if retrievability < 0.85:
        return "临近遗忘临界点，及时复习"
    return "保持手感，限时完成"


def _generated_task(kp_id: str, item: dict, kg: KnowledgeGraph, conn: sqlite3.Connection, today: str) -> dict:
    node = kg.node(kp_id)
    q = generate_question(conn, kg, kp_id)
    return {
        "task_id": f"GEN:{kp_id}:{today}",
        "kp_id": kp_id,
        "kp_name": node.get("name", kp_id),
        "subject": node.get("subject", ""),
        "stage": node.get("stage", ""),
        "question_id": f"GEN:{kp_id}:{today}",
        "stem": q["stem"],
        "formulas": [],
        "answer": q["answer"],
        "difficulty": round(float(q.get("difficulty", 0.5)), 2),
        "error_type": q.get("error_type", ""),
        "kind": "生成题",
        "reason": "题库暂无该知识点题目，按本节内容补充",
        "reference_url": q.get("reference_url", ""),
        "reference_title": q.get("reference_title", ""),
        "source": q.get("source", ""),
        "verification": q.get("verification", "教材定义"),
        "minutes": 5,
        "mastery": round(float(item.get("mastery", 0.5)), 3),
        "retrievability": round(float(item.get("retrievability", 0.5)), 3),
        "done": False,
    }


def _task_from(
    q: dict, kg: KnowledgeGraph, m_map: dict, kind: str, reason: str, retrievability: float = 0.5
) -> dict:
    qkp = q.get("kp_primary") or ""
    node = kg.node(qkp)
    if not reason:
        reason = f"先把「{node['name']}」这一级补扎实"
    mastery = float(m_map.get(qkp, {}).get("p_mastery", 0.5))
    diff = float(q.get("difficulty") or 0.5)
    return {
        "task_id": q["id"],
        "analysis": q.get("analysis") or "",
        "paper_item": q.get("paper_item"),
        "kp_id": qkp,
        "kp_name": node["name"],
        "subject": node.get("subject", ""),
        "stage": node.get("stage", ""),
        "question_id": q["id"],
        "stem": q["stem"],
        "formulas": q.get("formulas") or [],
        "answer": q.get("answer") or "",
        "verification": "样题参考" if q["source"] == "seed" else check_answer(q["stem"], q["answer"]),
        "difficulty": round(diff, 2),
        "error_type": q.get("error_type") or "",
        "kind": kind,
        "reason": reason,
        "minutes": 4 + int(round(diff * 5)),
        "mastery": round(mastery, 3),
        "retrievability": retrievability,
        "done": False,
    }


def _generate_exam_questions(conn, kg, subject, target, topics, m, today):
    """模型按当天薄弱知识点补充少量新题，答案直接保存到题库。"""
    if not llm.status().get("enabled"):
        return 0
    used = {}
    for row in conn.execute(
        "SELECT kp_primary,COUNT(*) FROM questions WHERE subject=? AND engine='llm-plan' "
        "AND date(created_at)=? GROUP BY kp_primary", (subject, today)
    ):
        used[row[0]] = int(row[1])
    total = conn.execute(
        "SELECT COUNT(*) FROM questions WHERE subject=? AND engine='llm-plan' "
        "AND date(created_at)=?", (subject, today)
    ).fetchone()[0]
    remaining = max(0, MAX_MODEL_QUESTIONS_PER_DAY - int(total))
    if remaining <= 0:
        return 0
    chapters = set(target.get("chapters") or [])
    eligible = [t for t in topics.values() if not chapters or t["chapter"] in chapters]
    eligible.sort(key=lambda t: (
        float(t.get("mastery") if t.get("mastery") is not None else 0.5),
        -int(t.get("errors") or 0), -int(t.get("misses") or 0), str(t.get("id")),
    ))
    made = 0
    for t in eligible:
        if made >= remaining:
            break
        kid = t["id"]
        if used.get(kid):
            continue
        qid = generate_for_plan(conn, kg, kid, mastery=t.get("mastery"))
        if qid:
            made += 1
            used[kid] = 1
    return made


def build_plan(
    conn: sqlite3.Connection,
    kg: KnowledgeGraph,
    user_id: str = USER_ID,
    max_questions: int = MAX_QUESTIONS,
    subject: str = "",
    variant: int = 0,
) -> dict:
    today = datetime.now().strftime("%Y-%m-%d")
    focus = get_preferences(conn)["focus"]
    due = due_items(conn, kg, user_id, limit=max(MAX_KPS, max_questions * 2), subject=subject)
    items = due.get("items", [])
    if variant:
        rng = random.Random(variant)
        items.sort(key=lambda x: -(x["priority"] + rng.random() * 0.06))
    reviewed = {
        r["question_id"]
        for r in conn.execute(
            "SELECT DISTINCT question_id FROM reviews WHERE user_id=? AND date(ts)=? "
            "AND question_id IS NOT NULL",
            (user_id, today),
        )
    }
    used: set[str] = set()
    used_kp: set[str] = set()
    tasks = [
        json.loads(r[0])
        for r in conn.execute(
            "SELECT payload FROM finished WHERE day=? AND (subject=? OR ?='') ORDER BY rowid",
            (today, subject, subject),
        )
    ]
    used.update(t["question_id"] for t in tasks)
    m_map = mastery_map(conn, user_id)
    scale = None

    def recall(kp_id, item):
        nonlocal scale
        if kp_id == item["kp_id"]:
            return item.get("retrievability", 0.5)
        row = m_map.get(kp_id) or {}
        if not row.get("last_review"):
            return 1.0
        if scale is None:
            scale = parameters(conn)["scale"]
        elapsed = days_between(row["last_review"], now_str())
        return round(retrievability(elapsed, float(row["stability"]) * scale), 3)

    def add(item: dict, source_kp: str, kind: str, reason: str) -> bool:
        if len(tasks) >= max_questions:
            return False
        rows = _questions_for(conn, kg, source_kp, subject, True)
        # 候选来自同一个知识点，可能是目标的先修或相邻考点。
        actual = rows[0]["kp_primary"] if rows else source_kp
        level = float(m_map.get(actual, {}).get("p_mastery", 0.5))
        q = _pick(rows, level, used, reviewed, focus)
        if q:
            used.add(q["id"])
            if q["kp_primary"] != source_kp:
                reason = f"「{kg.name(source_kp)}」暂无可用原题，改练相邻知识点「{kg.name(q['kp_primary'])}」"
                kind = "关联练习"
            tasks.append(_task_from(q, kg, m_map, kind, reason, recall(actual, item)))
            return True
        if f"GEN:{source_kp}:{today}" in used | reviewed:
            return False
        if source_kp in used_kp:
            return False
        used_kp.add(source_kp)
        state = {
            "mastery": m_map.get(source_kp, {}).get("p_mastery", 0.5),
            "retrievability": recall(source_kp, item),
        }
        task = _generated_task(source_kp, state, kg, conn, today)
        if reason:
            task["reason"] = reason
        if (
            not task["answer"]
            or task["question_id"] in used | reviewed
            or any(t["stem"] == task["stem"] for t in tasks)
        ):
            return False
        used.add(task["question_id"])
        tasks.append(task)
        return True

    # 第一轮：每个知识点（或它的前置）先来一题
    for item in items:
        if len(tasks) >= max_questions:
            break
        if item.get("gated_by"):
            gate = item["gated_by"][0]
            reason = f"「{gate['name']}」掌握度 {gate['mastery']:.0%}，先补这一项，再练「{item['name']}」"
            ok = add(item, gate["id"], "补漏", reason)
            if not ok:
                add(
                    item,
                    item["kp_id"],
                    "巩固",
                    _reason(item["mastery"], item["retrievability"], item["errors_14d"]),
                )
        else:
            add(
                item,
                item["kp_id"],
                "巩固",
                _reason(item["mastery"], item["retrievability"], item["errors_14d"]),
            )

    # 第二轮：给最靠前的知识点补第二题，凑满计划
    for item in items:
        if len(tasks) >= max_questions:
            break
        add(item, item["kp_id"], "巩固", "同一知识点换一道题，检验是否真的掌握")

    return {"date": today, "created_at": now_str(), "tasks": tasks}


def _ensure_model_questions(conn, kg, subject, user_id, today):
    """在用户打开具体科目的复习计划时补充新题，避免所有科目同时调用模型。"""
    if not subject or not llm.status().get("enabled"):
        return
    if conn.execute(
        "SELECT COUNT(*) FROM questions WHERE subject=? AND engine='llm-plan' AND date(created_at)=?",
        (subject, today),
    ).fetchone()[0] >= MAX_MODEL_QUESTIONS_PER_DAY:
        return
    from .study import overview

    data = overview(conn, kg, subject, include_questions=False)
    topics = {v["id"]: v for v in data["topics"]}
    goal_row = data.get("goal") or {}
    target = {"chapters": goal_row.get("chapters") or []}
    _generate_exam_questions(conn, kg, subject, target, topics, mastery_map(conn, user_id), today)


def get_plan(
    conn: sqlite3.Connection,
    kg: KnowledgeGraph,
    user_id: str = USER_ID,
    refresh: bool = False,
    max_questions: int = MAX_QUESTIONS,
    subject: str = "",
    variant: int = 0,
    generate_model: bool = False,
) -> dict:
    today = datetime.now().strftime("%Y-%m-%d")
    cache_key = f"{today}|{subject}" if subject else today
    if generate_model:
        _ensure_model_questions(conn, kg, subject, user_id, today)
    if refresh:
        conn.execute("DELETE FROM plans WHERE user_id=? AND date=?", (user_id, cache_key))
        conn.commit()
    row = conn.execute(
        "SELECT payload FROM plans WHERE user_id=? AND date=?", (user_id, cache_key)
    ).fetchone()
    if row:
        payload = json.loads(row["payload"])
    else:
        if refresh and not variant:
            variant = int(datetime.now().timestamp() * 1000)
        from .study import goal

        target = goal(conn, subject)
        if target and target["days"] >= 0:
            payload = exam_plan(conn, kg, subject, target, user_id, today)
        elif subject and conn.execute("SELECT 1 FROM questions WHERE subject=? AND source='user' "
                                     "AND question_type IN ('普通题','例题') LIMIT 1", (subject,)).fetchone():
            payload = exam_plan(conn, kg, subject, None, user_id, today, max_questions)
        else:
            payload = build_plan(conn, kg, user_id, max_questions, subject, variant)
        conn.execute(
            "INSERT OR REPLACE INTO plans(user_id,date,payload,created_at) VALUES(?,?,?,?)",
            (user_id, cache_key, json.dumps(payload, ensure_ascii=False), now_str()),
        )
        conn.commit()

    # 只有实际交卷或单题自评才会写 finished。旧版展示评分也会写 reviews。
    done_ids = {r[0] for r in conn.execute("SELECT qid FROM finished WHERE day=?", (today,))}
    tasks = payload.get("tasks", [])
    current = mastery_map(conn, user_id)
    for t in tasks:
        t["mastery"] = round(current.get(t["kp_id"], {}).get("p_mastery", 0.5), 3)
        t["done"] = t["question_id"] in done_ids
    # 今日任务受每日预算限制。完整清单实时读取，避免重用旧计划时漏掉刚录入的题。
    from .study import personal_items
    course_items = personal_items(conn, kg, subject, include_bank=True) if subject else []
    scheduled = {t["question_id"] for t in tasks}
    scope = (payload.get("exam") or {}).get("chapters") or []
    for item in course_items:
        item["today"] = item["qid"] in scheduled
        item["in_scope"] = not scope or item["chapter"] in scope
    total = len(tasks)
    done = sum(1 for t in tasks if t["done"])
    total_minutes = sum(t["minutes"] for t in tasks)
    done_minutes = sum(t["minutes"] for t in tasks if t["done"])

    return {
        "date": today,
        "subject": subject,
        "total": total,
        "done": done,
        "remaining": total - done,
        "minutes": total_minutes,
        "done_minutes": done_minutes,
        "kp_count": len({t["kp_id"] for t in tasks}),
        "progress": round(done / total, 3) if total else 0.0,
        "tasks": tasks,
        "exam": payload.get("exam"),
        "coverage": exam_coverage(conn, kg, subject) if payload.get("exam") else None,
        "course_items": course_items,
        "generated_at": payload.get("created_at", ""),
    }


def task_for_record(conn, kg, qid, kid, subject):
    """从个人题目发起单独复习，题目及考点始终在服务端配对。"""
    from .study import question
    q = question(conn, subject, qid)
    if not ((q["source"] in ("user", "seed") and q["kp_primary"] == kid) or
            conn.execute("SELECT 1 FROM study_notes WHERE qid=? AND kp=?", (qid, kid)).fetchone()):
        raise ValueError("请从本课程的个人题目开始练习")
    if not q["answer"].strip():
        raise ValueError("请在题库中补充参考答案")
    q["kp_primary"] = kid
    task = _task_from(q, kg, mastery_map(conn), "课程练习", "根据本次作答自评")
    task["done"] = bool(conn.execute(
        "SELECT 1 FROM finished WHERE day=? AND qid=?", (now_str()[:10], qid)).fetchone())
    task["personal"] = True
    return task


def exam_plan(conn, kg, subject, target, user_id, today, daily_limit=0):
    """按当前章节和剩余时间从本科题库选原题，一题多问只占一个时间段。"""
    from .study import overview, records
    from .db import get_question
    import math

    daily = target is None
    if daily:
        target = {"minutes": 480, "chapters": [], "days": 1}
    data = overview(conn, kg, subject, include_questions=False)
    topics = {v["id"]: v for v in data["topics"]}
    m = mastery_map(conn, user_id)
    done = [json.loads(r[0]) for r in conn.execute(
        "SELECT payload FROM finished WHERE day=? AND subject=? ORDER BY rowid", (today, subject))]
    completed = {t["question_id"] for t in done}
    remaining = max(0, target["minutes"] - sum(t["minutes"] for t in done))
    history = {r["question_id"]: r for r in conn.execute(
        "SELECT question_id,ts,grade,interval_days FROM reviews WHERE user_id=? ORDER BY ts,id", (user_id,))}
    # 旧版初始化为整卷填写“良好”，但没有对应的用户交卷或单题自评。
    # 留下历史分数，只在排期时将这类尚未作答的旧题视为待练。
    if subject == "分布式计算" and conn.execute(
        "SELECT 1 FROM settings WHERE k='demo_course_practice_v1'"
    ).fetchone():
        for row in conn.execute("""
            SELECT i.qid FROM paper_items i JOIN reviews r ON r.question_id=i.qid
            WHERE i.subject=? AND r.user_id=?
              AND NOT EXISTS (SELECT 1 FROM finished f WHERE f.qid=i.qid)
            GROUP BY i.qid HAVING COUNT(*)=1 AND MAX(r.grade)=3 AND MAX(r.source)='review'
        """, (subject, user_id)):
            history.pop(row[0], None)
    choose = {}
    missing = set()
    generated_ids = {
        row[0] for row in conn.execute(
            "SELECT id FROM questions WHERE subject=? AND engine='llm-plan'", (subject,)
        )
    }
    for e in records(conn, kg, subject, include_all=True):
        qid, kid = e["qid"], e["kp"]
        if target["chapters"] and e["chapter"] not in target["chapters"]:
            continue
        if qid in completed:
            continue
        if not (e["answer"] or "").strip():
            missing.add(qid)
            continue
        row = topics[kid]
        last = history.get(qid)
        # 估计记忆状态只用于排序，历史做对的题在临考前重新纳入。
        elapsed = days_between(last["ts"], now_str()) if last else 0
        overdue = not last or elapsed >= last["interval_days"]
        if last and last["grade"] >= 3 and not overdue and (daily or target["days"] > 1):
            continue
        # 近期未通过、首次练习、到期巩固和临考回看，分别按题目自身记录判断。
        bucket = (4 if last["grade"] <= 2 else 2 if overdue else 1) if last else 3
        if not last and qid in generated_ids:
            bucket = 5
        score = (bucket, e["score"] if not daily else 0, min(row["errors"], 4),
                 -(row["mastery"] if row["mastery"] is not None else .5))
        if qid not in choose or score > choose[qid][0]:
            choose[qid] = (score, e)
    candidates = []
    for qid, (score, e) in choose.items():
        kid = e["kp"]
        q = get_question(conn, qid)
        q["kp_primary"] = kid
        reason = f"第 {e['part']} 问" if e["part"].isdigit() else e["part"]
        if reason == "整题":
            reason = e["chapter"]
        if q.get("paper_item"):
            reason = f"{e['chapter']} 第 {q['paper_item']['number']} 题 · {e['score']} 分"
        kind = {4: "再次练习", 3: "首次练习", 2: "到期复习", 1: "考前回顾", 5: "模型新题"}[score[0]]
        task = _task_from(q, kg, m, kind, reason)
        if qid in generated_ids:
            task["kind"] = "模型新题"
            task["reason"] = "模型根据当前薄弱点补充的新题，答案已补全"
            task["verification"] = "模型生成答案"
        candidates.append((score, task))
    candidates.sort(key=lambda pair: pair[0], reverse=True)
    # 仅将有独立错误记录、范围内且有题可做的先修知识点前移。
    pending = defaultdict(list)
    for _, t in candidates:
        pending[t["kp_id"]].append(t)
    order, used = [], set()
    for _, t in candidates:
        for pre in topics[t["kp_id"]]["path"][:-1]:
            if pending[pre] and pending[pre][0]["question_id"] not in used:
                before = pending[pre][0]
                before["reason"] = "先复习这一项，再练" + t["kp_name"]
                order.append(before)
                used.add(before["question_id"])
        if t["question_id"] not in used:
            order.append(t)
            used.add(t["question_id"])
    demand = sum(t["minutes"] for t in order)
    # 考前可用天数不含考试日。均摊工作量，最后一天尽量排完，时间上限始终有效。
    days = max(1, target["days"])
    aim = min(remaining, math.ceil(demand / days))
    spent = 0
    tasks = list(done)
    for t in order:
        if spent >= aim or (daily and len(tasks) >= daily_limit):
            break
        if spent + t["minutes"] <= remaining:
            tasks.append(t)
            spent += t["minutes"]
    return {"date": today, "created_at": now_str(), "tasks": tasks,
            "exam": None if daily else {**target, "pending_minutes": demand, "missing": len(missing),
                     "unscheduled": max(0, demand - spent),
                     "shortage": max(0, demand - remaining - (days - 1) * target["minutes"])}}
