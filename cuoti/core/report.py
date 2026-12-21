# -*- coding: utf-8 -*-
"""周诊断报告：薄弱知识点、错因分布、溯源链与行动清单。"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from . import courses, diagnostics, study, trace as trace_mod
from .plan import get_plan
from .db import USER_ID, get_preferences, mastery_map, now_str
from .kg import KnowledgeGraph
from .scheduler import due_items, readiness


def _week_range(days: int = 7) -> tuple[str, str, str]:
    now = datetime.now()
    start = now - timedelta(days=days - 1)
    return (
        start.strftime("%Y-%m-%d 00:00:00"),
        now.strftime("%Y-%m-%d 23:59:59"),
        f"{start.strftime('%m.%d')} - {now.strftime('%m.%d')}",
    )


def weekly(conn: sqlite3.Connection, kg: KnowledgeGraph, user_id: str = USER_ID) -> dict:
    start, end, label = _week_range(7)
    prefs = get_preferences(conn)
    filters = "source='user' AND created_at BETWEEN ? AND ?"
    count = conn.execute("SELECT COUNT(*) FROM questions WHERE " + filters, (start, end)).fetchone()[0]
    q_rows = list(
        conn.execute(
            "SELECT id,stem,kp_primary,error_type,created_at FROM questions WHERE "
            + filters
            + " ORDER BY created_at DESC LIMIT 8",
            (start, end),
        )
    )
    personal_questions = conn.execute(
        "SELECT COUNT(*) AS n FROM questions WHERE source='user'"
    ).fetchone()["n"]
    total_q = conn.execute("SELECT COUNT(*) AS n FROM questions").fetchone()["n"]

    rv = conn.execute(
        "SELECT COUNT(*) AS n, SUM(correct) AS ok, AVG(r_before) AS r FROM reviews "
        "WHERE user_id=? AND datetime(ts) BETWEEN datetime(?) AND datetime(?)",
        (user_id, start, end),
    ).fetchone()
    reviews_done = int(rv["n"] or 0)
    accuracy = (float(rv["ok"] or 0) / reviews_done) if reviews_done else 0.0
    avg_r = float(rv["r"] or 0.0)

    # 旧题保留的错因类型分布；新录入的普通题不强制填写错因。
    type_rows = conn.execute(
        "SELECT error_type, COUNT(*) AS n FROM questions "
        "WHERE source='user' AND trim(coalesce(error_type,''))<>'' "
        "GROUP BY error_type ORDER BY n DESC"
    ).fetchall()
    typed_total = sum(r["n"] for r in type_rows)
    type_dist = [
        {"type": r["error_type"], "count": r["n"], "ratio": round(r["n"] / max(typed_total, 1), 3)}
        for r in type_rows
    ]

    # 知识点题目分布（个人累计题目，排除样题）
    kp_rows = conn.execute(
        "SELECT kp_primary, COUNT(*) AS n FROM questions WHERE source='user' "
        "GROUP BY kp_primary ORDER BY n DESC"
    ).fetchall()

    m_map = mastery_map(conn, user_id)
    weak = []
    for r in kp_rows:
        kp_id = r["kp_primary"]
        if not kg.has(kp_id):
            continue
        m = m_map.get(kp_id, {})
        p = float(m.get("p_mastery", 0.5))
        node = kg.node(kp_id)
        weak.append(
            {
                "id": kp_id,
                "name": node["name"],
                "subject": node["subject"],
                "chapter": node["chapter"],
                "mastery": round(p, 3),
                "error_count": r["n"],
                "stability": round(float(m.get("stability", 1.0)), 1),
                "priority": round((1 - p) * (1 + 0.25 * r["n"]), 3),
            }
        )
    weak.sort(key=lambda x: -x["priority"])
    weak = weak[:8]
    for w in weak:
        w["ready"] = readiness(conn, kg, w["id"], user_id)

    # 溯源链（前 3 个薄弱点）
    traces = []
    for w in weak[:3]:
        t = trace_mod.infer(
            conn, kg, [w["id"]], error_type=_dominant_type(conn, w["id"]), user_id=user_id, save=False
        )
        if "error" not in t:
            traces.append(t)

    progress = courses.counts(conn)
    plan = []
    if progress:
        active = {row[0] for row in conn.execute(
            "SELECT subject FROM study_exams WHERE deadline>=?", (end[:10],))}
        for course in progress:
            sub = course["subject"]
            if active and sub not in active:
                continue
            today = get_plan(conn, kg, user_id, subject=sub, max_questions=prefs["plan_per_subject"])
            for task in today["tasks"]:
                if not task["done"]:
                    plan.append(dict(kp_id=task["kp_id"], name=sub+" · "+task["kp_name"],
                                     reason=task["reason"], action=task["kind"], minutes=task["minutes"]))
    else:
        for item in due_items(conn, kg, user_id, limit=5)["items"]:
            plan.append(dict(kp_id=item["kp_id"], name=item["name"], reason=item["reason"],
                             action=item["action"], minutes=8 if item["mastery"] < .5 else 6))

    trend = _trend(conn, user_id, days=14)
    evidence = study.assessed(conn)
    values = [m["p_mastery"] for k, m in m_map.items() if k in evidence and kg.has(k)]
    mastery_avg = sum(values) / len(values) if values else 0.0
    paper_count = conn.execute(
        "SELECT COUNT(*) FROM paper_results WHERE created BETWEEN ? AND ?", (start, end)).fetchone()[0]
    if progress:
        practiced = sum(c["practiced"] for c in progress)
        total = sum(c["total"] for c in progress)
        retry = practiced - sum(c["passed"] for c in progress)
        diagnosis = (f"个人题目已练 {practiced} / {total} 道，其中 {retry} 道需巩固。"
                     f"近七天完成 {paper_count} 次整卷自测。")
    else:
        diagnosis = "还没有个人题目。可从课程练习导入题库，或自行录入课程题目。"
    hours = sum(p["minutes"] for p in plan) / 60.0

    return {
        "generated_at": now_str(),
        "week_label": label,
        "period": {"start": start[:10], "end": end[:10]},
        "courses": progress,
        "summary": {
            "paper_count": paper_count, "assessed": len(values),
            "total_questions": int(total_q),
            "personal_errors": personal_questions,
            "new_questions": count,
            "reviews_done": reviews_done,
            "accuracy": round(accuracy, 3),
            "avg_retrievability": round(avg_r, 3),
            "target_retention": prefs["retention"],
            "gate": prefs["gate"],
            "mastery_avg": round(mastery_avg, 3),
            "weak_count": sum(v < prefs["gate"] for v in values),
            "planned_minutes": round(hours * 60),
        },
        "diagnostics": diagnostics.stats(conn),
        "type_distribution": type_dist,
        "weak_points": weak,
        "traces": traces,
        "error_questions": [
            {
                "id": r["id"],
                "stem": r["stem"][:90],
                "kp_primary": r["kp_primary"],
                "kp_name": kg.name(r["kp_primary"]),
                "error_type": r["error_type"],
                "created_at": r["created_at"],
            }
            for r in q_rows[:8]
        ],
        "trend": trend,
        "plan": plan,
        "diagnosis": diagnosis,
    }


def _dominant_type(conn: sqlite3.Connection, kp_id: str) -> str:
    row = conn.execute(
        "SELECT error_type, COUNT(*) AS n FROM questions WHERE source='user' AND kp_primary=? "
        "GROUP BY error_type ORDER BY n DESC LIMIT 1",
        (kp_id,),
    ).fetchone()
    return row["error_type"] if row else "程序性错误"


def _trend(conn: sqlite3.Connection, user_id: str, days: int = 14) -> list[dict]:
    out = []
    today = datetime.now().date()
    for i in range(days - 1, -1, -1):
        day = today - timedelta(days=i)
        ds = day.strftime("%Y-%m-%d")
        row = conn.execute(
            "SELECT COUNT(*) AS n, SUM(correct) AS ok FROM reviews WHERE user_id=? AND date(ts)=?",
            (user_id, ds),
        ).fetchone()
        n = int(row["n"] or 0)
        out.append(
            {
                "date": ds,
                "label": ds[5:],
                "reviews": n,
                "accuracy": round(float(row["ok"] or 0) / n, 3) if n else None,
            }
        )
    return out


def _diagnose(weak: list[dict], types: list[dict], traces: list[dict], accuracy: float) -> str:
    if not weak:
        return "尚未录入个人题目。保存题目后可查看知识点掌握情况和相应的复习建议。"
    top = weak[0]
    parts = [
        f"本周最需要处理的是「{top['name']}」（掌握度 {top['mastery']:.0%}，累计 {top['error_count']} 道题）。"
    ]
    if traces:
        t = traces[0]
        if t["root_cause"] != t["target_kp"]:
            parts.append(
                f"先修候选中排名最高的是「{t['root_name']}」（排序权重 {t['confidence']:.0%}），"
                f"先核对该环节，再复习「{t['target_name']}」。"
            )
        else:
            parts.append(f"首要复查点是「{t['root_name']}」。")
    if types:
        parts.append(f"错因结构上以「{types[0]['type']}」为主（占 {types[0]['ratio']:.0%}）。")
    if accuracy:
        parts.append(f"本周自评通过率 {accuracy:.0%}。")
    return "".join(parts)


def to_markdown(report: dict) -> str:
    s = report["summary"]
    lines = [
        f"# 课程备考 · 学习周报（{report['week_label']}）",
        "",
        f"> 生成时间：{report['generated_at']}　数据范围：{report['period']['start']} 至 {report['period']['end']}",
        "",
        "## 一、本周概览",
        "",
        "| 指标 | 数值 |",
        "| --- | --- |",
        f"| 个人累计题目 | {s['personal_errors']} |",
        f"| 本周新增题目 | {s['new_questions']} |",
        f"| 完成复习 | {s['reviews_done']} 次 |",
        f"| 自评通过率 | {s['accuracy']:.0%} |" if s["reviews_done"] else "| 自评通过率 | 暂无自评记录 |",
        f"| 平均掌握度 | {s['mastery_avg']:.0%} |" if s.get("assessed", 1) else "| 平均掌握度 | 暂无记录 |",
        *[f"| {c['subject']}已练 | {c['practiced']} / {c['total']} 题 |" for c in report.get("courses", [])],
        f"| 低于达标线的知识点 | {s['weak_count']} 个 |",
        f"| 建议用时 | {s['planned_minutes']} 分钟 |",
        "",
        "## 二、诊断结论",
        "",
        report["diagnosis"],
        "",
        "## 三、薄弱知识点",
        "",
        "| 知识点 | 学科 | 掌握度 | 题目数 | 先修达标 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for w in report["weak_points"]:
        ready = "是" if w["ready"]["ready"] else "否"
        lines.append(f"| {w['name']} | {w['subject']} | {w['mastery']:.0%} | {w['error_count']} | {ready} |")
    lines += ["", "## 四、可解释溯源链", ""]
    for t in report["traces"]:
        chain = " → ".join(c["name"] for c in t["chain"])
        lines.append(f"### {t['target_name']}（排序权重 {t['confidence']:.0%}）")
        lines.append("")
        lines.append(f"- 溯源链：{chain}")
        lines.append(f"- 优先复查：**{t['root_name']}**（掌握度 {t['mastery']:.0%}）")
        lines.append(f"- 行动建议：{t['action']}")
        lines.append("")
    lines += ["## 五、错因分布", "", "| 错因类型 | 数量 | 占比 |", "| --- | --- | --- |"]
    for t in report["type_distribution"]:
        lines.append(f"| {t['type']} | {t['count']} | {t['ratio']:.0%} |")
    lines += ["", "## 六、明日行动清单", ""]
    for i, p in enumerate(report["plan"], 1):
        lines.append(f"{i}. **{p['name']}**（{p['minutes']} 分钟）—— {p['reason']}；{p['action']}")
    d = report.get("diagnostics")
    if d and d["runs"]:
        lines += [
            "", "## 七、错因验证（个人累计）", "",
            f"- 已开始 {d['runs']} 轮，其中 {d['identified']} 轮作答与一种已知错误算法吻合。",
            f"- 原题答对、对照题出错 {d['collision']} 轮。",
            f"- 迁移首答正确 {d['transfer_ok']} 轮，共 {d['transfer']} 轮作答。",
            f"- 延时复测首答正确 {d['delayed_ok']} 轮，共 {d['delayed']} 轮作答。",
        ]
    return "\n".join(lines)
