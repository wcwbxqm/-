"""按档案持久化的错因验证。题目、评分和阶段切换均在服务端执行。"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta

from .counterexamples import (
    FAMILIES,
    Invalid,
    candidates,
    display_value,
    from_question,
    matching,
    number,
    same_value,
    select_probe,
    simple_example,
    transfer,
)
from .db import USER_ID, get_question, now_str
from .family_llm import accepted_families, family_version
from .personal import parameters
from .scheduler import bkt_update
from .verification import check_source


class Stale(Exception):
    pass


def _status(row, now):
    if row["phase"] == "waiting" and row["due"] <= now:
        return "delayed"
    return row["phase"]


def _families(conn):
    return {**FAMILIES, **accepted_families(conn)}


def _summary(row, now, f):
    return {
        "id": row["id"],
        "qid": row["qid"],
        "topic": row["topic"],
        "name": f.name,
        "subject": f.subject,
        "phase": _status(row, now),
        "due": row["due"],
        "updated": row["updated"],
    }


def queue(conn, subject=""):
    now = now_str()
    families = _families(conn)
    rows = conn.execute(
        "SELECT id,qid,phase,topic,due,updated FROM diagnostic_runs "
        "WHERE phase NOT IN ('done','ended') ORDER BY "
        "CASE WHEN due<=? THEN 0 WHEN due IS NULL THEN 1 ELSE 2 END, due, updated DESC, rowid DESC",
        (now,),
    )
    return [
        _summary(r, now, families[r["topic"]])
        for r in rows
        if r["topic"] in families and (not subject or families[r["topic"]].subject == subject)
    ]


def catalog(conn):
    families = _families(conn)
    topics = [
        {
            "id": k,
            "name": f.name,
            "fields": f.fields,
            "params": f.default,
            "unit": f.unit,
            "subject": f.subject,
            "text": f.question,
            "constraint": f.constraint,
            "custom": k not in FAMILIES,
            "verification": f.verification,
            "approx": f.approx,
        }
        for k, f in families.items()
        if f.enabled
    ]
    past = conn.execute(
        "SELECT id,qid,phase,topic,due,updated FROM diagnostic_runs WHERE phase IN ('done','ended') "
        "ORDER BY updated DESC, rowid DESC LIMIT 15"
    )
    return {
        "topics": topics,
        "queue": queue(conn),
        "past": [_summary(r, now_str(), families[r["topic"]]) for r in past if r["topic"] in families],
    }


def stats(conn):
    """每轮只计首次迁移及首次延时答题，不把补练算进首答。"""
    counts = {
        "runs": 0,
        "identified": 0,
        "collision": 0,
        "transfer": 0,
        "transfer_ok": 0,
        "delayed": 0,
        "delayed_ok": 0,
    }
    for row in conn.execute("SELECT payload FROM diagnostic_runs"):
        record = json.loads(row[0])
        counts["runs"] += 1
        counts["identified"] += int(record.get("result") == "consistent")
        counts["collision"] += int(record.get("hidden", False))
        for stage in ("transfer", "delayed"):
            item = next((i for i in record["history"] if i["stage"] == stage), None)
            if item:
                counts[stage] += 1
                counts[stage + "_ok"] += int(item["correct"])
    return counts


def _load(conn, uid):
    r = conn.execute("SELECT * FROM diagnostic_runs WHERE id=?", (uid,)).fetchone()
    if not r:
        raise LookupError()
    return r, json.loads(r["payload"])


def _result(f, history):
    live = matching(f, history)
    first = matching(f, history[:1])
    hidden = 0 in first and any(not a["correct"] for a in history[1:])
    if len(live) == 1 and live[0]:
        pattern = f.rules[live[0]]
        title = "作答符合一种常见错误" if not hidden else "首题答对，换条件后出错"
        note = f"这几次作答都符合「{pattern}」。建议先核对这一步。"
        code = "consistent"
    elif live == [0]:
        title, note = "对照题也答对了", "目前的作答符合标准算法。"
        code = "clear"
    elif not live:
        title, note = (
            "暂时无法确定错因",
            "没有一种已知算法能同时解释这些答案。请对照计算过程，检查是否换过做法或算错了数。",
        )
        code = "unknown"
    else:
        title, note = "仍有多种可能", "几种算法仍会得出相同结果，目前不能确定用了哪一种。"
        code = "ambiguous"
    # 默认只展示与第一题相符的错误算法和标准算法，避免把无关猜测当结论。
    shown = sorted(set(first) | {0})
    return {
        "title": title,
        "note": note,
        "code": code,
        "hidden": hidden,
        "rows": [
            {
                "name": f.rules[j],
                "standard": j == 0,
                "fits": j in live,
                "values": [display_value(f.predict(a["params"])[j]) for a in history],
            }
            for j in shown
        ],
    }


def _contrast(f, initial):
    """固定另外的条件，列出学生可复算的反例，不将探索操作计入成绩。"""
    live = matching(f, initial)
    if len(live) != 1 or live[0] == 0:
        return None
    j = live[0]
    x = tuple(initial[-1]["params"])
    groups = [[] for _ in x]
    for y in candidates(f, x):
        axis = next(i for i, (a, b) in enumerate(zip(x, y)) if a != b)
        groups[axis].append(y)

    def quality(group):
        pairs = [(f.predict(y)[0], f.predict(y)[j]) for y in group]
        return (len({a - b for a, b in pairs}), len(set(pairs)), len(group))

    # 优先沿对照题刚刚改动的那个条件继续探索。
    changed = next(i for i, v in enumerate(x) if v != initial[0]["params"][i])
    axis = changed if len(groups[changed]) >= 2 else max(range(len(x)), key=lambda i: quality(groups[i]))
    rows = []
    for y in sorted([x, *groups[axis]]):
        pred = f.predict(y)
        rows.append(
            {
                "value": y[axis],
                "correct": display_value(pred[0]),
                "predicted": display_value(pred[j]),
                "explain": f.correction(y),
            }
        )
    mini = simple_example(f, j, initial)
    return {
        "field": f.fields[axis],
        "name": f.rules[j],
        "rows": rows if len(x) > 1 else [],
        "base": x[axis],
        "mini": mini,
    }


def _describe(f, h):
    x = h["params"]
    return {
        **h,
        "question": f.prompt(x, h["stage"] in ("transfer", "practice", "delayed")),
        "solution": f.correction(x),
    }


def _run_family(conn, row, state):
    topic = row["topic"]
    if topic in FAMILIES:
        return FAMILIES[topic]
    if "version" in state:
        return family_version(conn, topic, state["version"])
    family = accepted_families(conn).get(topic)
    if family is None:
        raise Invalid("该题型未通过当前校验，请在管理扩展中核对题型定义。")
    return family


def detail(conn, uid):
    row, state = _load(conn, uid)
    f = _run_family(conn, row, state)
    info = _summary(row, now_str(), f)
    stage, history = info["phase"], state["history"]
    x = state["next"]
    info.update(revision=len(history), unit=f.unit, approx=f.approx)
    if stage not in ("done", "ended", "waiting"):
        info["question"] = f.prompt(x, stage != "probe")
    if stage == "probe":
        base = history[0]["params"]
        info["changes"] = [f"{name}从 {a} 改为 {b}" for name, a, b in zip(f.fields, base, x) if a != b]
        info["possibilities"] = len(matching(f, history))
        info["previous"] = [{"answer": a["answer"], "question": f.prompt(a["params"])} for a in history]
        return info
    # 延时复测前不回显先前公式、答案、错因或待答参数。
    if stage == "delayed":
        return info
    initial = [a for a in history if a["stage"] in ("initial", "probe")]
    info["result"] = _result(f, initial)
    info["contrast"] = _contrast(f, initial)
    info["evidence"] = [_describe(f, a) for a in initial]
    info["attempts"] = [_describe(f, a) for a in history[len(initial) :]]
    return info


def _attempt(f, stage, x, raw, now):
    answer = number(raw)
    return {
        "stage": stage,
        "params": x,
        "answer": str(answer),
        "correct": same_value(f, f.predict(x)[0], answer),
        "ts": now,
    }


def start(conn, body):
    topic, qid = body.get("topic"), body.get("qid")
    families = _families(conn)
    if topic not in families:
        raise Invalid("请选择支持的题型。")
    f = families[topic]
    if not f.enabled:
        raise Invalid("该动态题型已停用，请选择题型列表中的其他题型。")
    x = f.check(body.get("params"))
    if qid is not None:
        if not isinstance(qid, str):
            raise Invalid("题号无效。")
        q = get_question(conn, qid)
        if topic in FAMILIES:
            match = from_question(q) if q else None
            if not match or topic != match["topic"] or match["params"] != x:
                raise Invalid("题目条件已变化，请从题库重新打开，或作为独立练习提交。")
        elif not q or q.get("subject") != f.subject:
            raise Invalid("动态题型与题目的学科不一致，请重新匹配。")
        else:
            check_source(f, x, q["stem"])
    now = now_str()
    history = [_attempt(f, "initial", x, body.get("answer"), now)]
    probe = select_probe(f, history)
    if probe is None:
        raise Invalid("当前参数没有可计算的对照题，请调整参数或扩充题型的取值范围。")
    uid = secrets.token_hex(16)
    state = {"history": history, "next": probe}
    if topic not in FAMILIES:
        state["version"] = conn.execute("SELECT version FROM llm_families WHERE id=?", (topic,)).fetchone()[0]
    conn.execute(
        "INSERT INTO diagnostic_runs VALUES(?,?,?,?,?,?,?,?)",
        (uid, topic, qid, "probe", None, now, now, json.dumps(state, ensure_ascii=False)),
    )
    return detail(conn, uid)


def _observe(conn, uid, kp, correct, now):
    """每天同一知识点最多采纳一次延时作答。不给客观作答虚构自评分。"""
    if not kp:
        return None
    if not conn.execute(
        "INSERT OR IGNORE INTO diagnostic_observations VALUES(?,?,?,?)", (kp, now[:10], uid, int(correct))
    ).rowcount:
        return None
    old = conn.execute("SELECT p_mastery FROM mastery WHERE user_id=? AND kp_id=?", (USER_ID, kp)).fetchone()
    if not old:
        raise Invalid("未找到本知识点的学习档案。")
    before = old[0]
    # 单个数值小问只覆盖知识点的一部分，因此只采纳四分之一的 BKT 变化量。
    posterior = bkt_update(before, correct, params=parameters(conn), learning=False)
    after = before + 0.25 * (posterior - before)
    conn.execute("UPDATE mastery SET p_mastery=? WHERE user_id=? AND kp_id=?", (after, USER_ID, kp))
    conn.execute("DELETE FROM plans WHERE user_id=?", (USER_ID,))
    return {"before": round(before, 4), "after": round(after, 4)}


def answer(conn, uid, body):
    row, state = _load(conn, uid)
    now = now_str()
    f = _run_family(conn, row, state)
    phase = _status(row, now)
    history = state["history"]
    if (
        type(body.get("revision")) is not int
        or body["revision"] != len(history)
        or phase in ("waiting", "done", "ended")
    ):
        raise Stale()
    attempt = _attempt(f, phase, state["next"], body.get("answer"), now)
    history.append(attempt)
    due = None
    if phase == "probe":
        live = matching(f, history)
        more = select_probe(f, history) if len(live) > 1 and len(history) < 3 else None
        if more:
            state["next"] = more
        else:
            result = _result(f, history)
            state.update(result=result["code"], hidden=result["hidden"], next=transfer(f, history))
            phase = "transfer"
    else:
        if phase == "delayed":
            if f.kp:
                attempt["update"] = _observe(conn, uid, f.kp, attempt["correct"], now)
            else:
                attempt["update_note"] = "此题型未绑定知识点，本次只记录作答。"
        if phase == "delayed" and attempt["correct"]:
            phase, state["next"] = "done", None
        else:
            state["next"] = transfer(f, history)
            if attempt["correct"]:
                phase = "waiting"
                due = (datetime.fromisoformat(now) + timedelta(hours=24)).isoformat(sep=" ")
            else:
                phase = "practice"
    if not state["next"] and phase != "done":
        phase, due = "ended", None
    conn.execute(
        "UPDATE diagnostic_runs SET phase=?, due=?, updated=?, payload=? WHERE id=?",
        (phase, due, now, json.dumps(state, ensure_ascii=False), uid),
    )
    return detail(conn, uid)
