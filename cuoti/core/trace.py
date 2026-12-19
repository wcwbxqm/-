# -*- coding: utf-8 -*-
"""可解释根因溯源。

模型：把先修关系视为「噪声与门」(noisy-AND) 约束——若后继知识点出错，
则在先修节点掌握度不足的前提下，错误更可能由先修节点传导而来。
对每条候选根因 r 计算：

    s(r) = (1 - mastery_r)^γ · Π(w_i) · λ^depth · δ(type) · (1 + ρ·recent_errors)

其中 Π(w_i) 为路径依赖强度乘积，λ 为层级衰减，δ 为错因类型先验，
ρ 为近期重复出错加权。最后用 softmax 归一化为置信度，
并把得分最高的路径渲染成可读溯源链。

理论来源：贝叶斯知识追踪 (Corbett & Anderson, 1995)、DINA/噪声与门
认知诊断模型 (Junker & Sijtsma, 2001)、学生模型贝叶斯网络
(Conati et al., 1997)。
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
from pathlib import Path

from .config import (DATA_DIR, TRACE_DEPTH_DECAY, TRACE_DIRECT_DISCOUNT,
                     TRACE_TOP_K, TRACE_TEMPERATURE)
from .db import USER_ID, mastery_map, now_str
from .kg import KnowledgeGraph

# 不同错因类型对「根因深度」的先验
TYPE_PRIOR = {
    "概念性错误": {"depth_lambda": 0.96, "self_discount": 0.55},
    "程序性错误": {"depth_lambda": 0.90, "self_discount": 0.82},
    "计算性错误": {"depth_lambda": 0.72, "self_discount": 0.95},
    "审题错误": {"depth_lambda": 0.55, "self_discount": 1.10},
    "策略性错误": {"depth_lambda": 0.92, "self_discount": 0.78},
    "表达性错误": {"depth_lambda": 0.60, "self_discount": 1.05},
}
DEFAULT_PRIOR = {"depth_lambda": 0.85, "self_discount": 0.85}


def _temperature() -> float:
    """优先环境变量；否则读取合成数据上的温度校准结果；默认 0.12。"""
    if os.environ.get("TRACE_TEMPERATURE"):
        return TRACE_TEMPERATURE
    try:
        path = Path(DATA_DIR) / "trace_calibration.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        value = float(data.get("temperature", TRACE_TEMPERATURE))
        return value if 0.01 <= value <= 2.0 else TRACE_TEMPERATURE
    except Exception:
        return TRACE_TEMPERATURE


def _recent_error_count(conn: sqlite3.Connection, kp_id: str, days: int = 30,
                        user_id: str = USER_ID) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM reviews WHERE user_id=? AND kp_id=? AND correct=0 "
        "AND datetime(ts) >= datetime('now', ?)", (user_id, kp_id, f"-{days} day")).fetchone()
    return int(row["n"]) if row else 0


def _softmax(values: list[float], temperature: float = 0.12) -> list[float]:
    if not values:
        return []
    m = max(values)
    exps = [math.exp((v - m) / max(temperature, 1e-6)) for v in values]
    total = sum(exps) or 1.0
    return [e / total for e in exps]


def infer(conn: sqlite3.Connection, kg: KnowledgeGraph, kp_ids: list[str],
          error_type: str = "程序性错误", user_id: str = USER_ID,
          question_id: str | None = None, save: bool = False,
          mastery_override: dict[str, float] | None = None) -> dict:
    kp_ids = [k for k in dict.fromkeys(kp_ids) if kg.has(k)]
    if not kp_ids:
        return {"error": "empty_kp"}

    primary = kp_ids[0]
    prior = TYPE_PRIOR.get(error_type, DEFAULT_PRIOR)
    m_map = mastery_map(conn, user_id)
    override = mastery_override or {}

    def _m(kp_id: str) -> float:
        if kp_id in override:
            return float(override[kp_id])
        return float(m_map.get(kp_id, {}).get("p_mastery", 0.5))

    candidates: dict[str, dict] = {}

    # 直接知识点
    candidates[primary] = {
        "id": primary, "path": [primary], "path_weight": 1.0, "depth": 0,
        "mastery": _m(primary),
    }
    # 祖先路径（含多跳）
    for anc, info in kg.ancestor_paths(primary, max_depth=4).items():
        candidates[anc] = {
            "id": anc, "path": info["path"], "path_weight": info["weight"],
            "depth": info["depth"],
            "mastery": _m(anc),
        }

    scored = []
    for cid, c in candidates.items():
        deficit = max(0.02, 1.0 - c["mastery"])
        lam = prior["depth_lambda"] if c["depth"] > 0 else 1.0
        depth_factor = lam ** c["depth"]
        self_discount = prior["self_discount"] if c["depth"] == 0 else 1.0
        errors = 0 if override else _recent_error_count(conn, cid, user_id=user_id)
        recent = 1.0 + 0.18 * min(errors, 4)
        score = (deficit ** 0.8) * (c["path_weight"] ** 0.8) * depth_factor * self_discount * recent
        scored.append({**c, "deficit": round(deficit, 4), "score": score,
                       "recent_errors": errors, "depth_factor": round(depth_factor, 3)})

    scored.sort(key=lambda x: -x["score"])
    probs = _softmax([s["score"] for s in scored], temperature=_temperature())
    for s, p in zip(scored, probs):
        s["confidence"] = round(p, 4)

    top = scored[0]
    # 若最高分就是本题知识点，说明先修链条上没有更可疑的节点
    # 展示前 K 个候选（含直接知识点）
    alternatives = []
    for s in scored[1:TRACE_TOP_K + 1]:
        node = kg.node(s["id"])
        alternatives.append({
            "id": s["id"], "name": node["name"], "mastery": round(s["mastery"], 3),
            "score": round(s["score"], 4), "confidence": s["confidence"],
            "depth": s["depth"],
        })

    # 构建「补漏起点 -> ... -> 错题关联点」的完整链。
    # 两阶段：① 噪声与门打分定位「主导缺陷」；② 沿强依赖边继续上溯，
    # 找到学生真正应该开始补的起点（可执行的教学行动）。
    path = list(reversed(top["path"])) if top["depth"] > 0 else [primary]
    start = path[0]
    added = 0
    while added < 3:
        weak_parents = []
        for parent, w in kg.direct_prereqs(start):
            if parent in path or w < 0.5:
                continue
            pm = _m(parent)
            if pm < 0.6:
                weak_parents.append((parent, w, 1.0 - pm))
        if not weak_parents:
            break
        parent, w, _ = max(weak_parents, key=lambda x: x[1] * x[2])
        path.insert(0, parent)
        start = parent
        added += 1

    chain = []
    for i, nid in enumerate(path):
        node = kg.node(nid)
        m = _m(nid)
        edge_w = 1.0 if i == 0 else kg.edge_weight(path[i - 1], path[i])
        if nid == primary:
            role = "target"
        elif nid == top["id"]:
            role = "dominant"
        elif i == 0:
            role = "start"
        else:
            role = "mid"
        chain.append({
            "kp": nid, "name": node["name"], "subject": node["subject"],
            "mastery": round(m, 3), "deficit": round(1 - m, 3),
            "edge_weight": round(edge_w, 3), "role": role,
        })

    start_node = kg.node(path[0])
    steps = _render_steps(kg, chain, top, error_type, primary)
    root = kg.node(top["id"])
    target = kg.node(primary)
    action = _action_text(kg, chain, top, primary)

    result = {
        "target_kp": primary,
        "target_name": target["name"],
        "root_cause": top["id"],
        "root_name": root["name"],
        "start_kp": path[0],
        "start_name": start_node["name"],
        "start_mastery": round(_m(path[0]), 3),
        "confidence": top["confidence"],
        "confidence_note": "softmax 相对分；温度参数在合成数据上校准，不等同于真实概率",
        "candidate_scores": [
            {"id": s["id"], "score": round(float(s["score"]), 4),
             "confidence": s["confidence"]}
            for s in scored
        ],
        "score": round(top["score"], 4),
        "depth": top["depth"],
        "error_type": error_type,
        "mastery": round(top["mastery"], 3),
        "chain": chain,
        "steps": steps,
        "alternatives": alternatives,
        "action": action,
        "engine": "noisy-and-bkt",
        "question_id": question_id,
        "created_at": now_str(),
    }

    if save:
        conn.execute(
            "INSERT INTO traces(user_id,question_id,target_kp,root_cause,chain,confidence,"
            "engine,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (user_id, question_id, primary, top["id"], json.dumps(result["chain"], ensure_ascii=False),
             result["confidence"], result["engine"], result["created_at"]),
        )
        conn.commit()
    return result


def _render_steps(kg: KnowledgeGraph, chain: list[dict], top: dict,
                  error_type: str, primary: str) -> list[str]:
    steps: list[str] = []
    steps.append(f"① 这道题对应「{kg.name(primary)}」，错因类型是「{error_type}」。")
    if top["depth"] == 0:
        steps.append(f"② 向上检查了先修知识，没有发现更薄弱的环节，问题主要出在「{kg.name(primary)}」本身。")
    else:
        steps.append(
            f"② 向上检查先修知识，最需要补的是「{kg.name(top['id'])}」（掌握度 {top['mastery']:.0%}）。")
        for item in chain:
            if item["role"] == "start":
                steps.append(
                    f"③ 再往前追溯，发现「{item['name']}」是更早的起点（掌握度 {item['mastery']:.0%}）。")
            elif item["role"] == "mid":
                steps.append(
                    f"   └ 中间还要经过「{item['name']}」（掌握度 {item['mastery']:.0%}）。")
            elif item["role"] == "target":
                steps.append(
                    f"④ 最终在「{item['name']}」失分，建议按上面的顺序逐级补。")
    return steps


def _action_text(kg: KnowledgeGraph, chain: list[dict], top: dict, primary: str) -> str:
    if not chain:
        return f"针对「{kg.name(primary)}」安排一次概念精讲 + 3 道变式题，48 小时内复盘。"
    start = chain[0]
    target = chain[-1]
    if top["depth"] == 0 and len(chain) == 1:
        return f"针对「{start['name']}」安排一次概念精讲 + 3 道变式题，48 小时内复盘。"
    seq = " → ".join(c["name"] for c in chain)
    if start["kp"] == top["id"]:
        return f"先补「{start['name']}」（掌握度 {start['mastery']:.0%}），再按「{seq}」回归原题；达到 0.60 后再安排综合题。"
    return (f"从「{start['name']}」（掌握度 {start['mastery']:.0%}）开始补漏，"
            f"再沿「{seq}」逐步回归「{target['name']}」；每级先修达到 0.60 再进入下一级。")


def apply_error_evidence(conn: sqlite3.Connection, kg: KnowledgeGraph, trace: dict,
                         user_id: str = USER_ID) -> dict:
    """把一次真实错误作为证据回写掌握度（贝叶斯式下调）。

    直接知识点按 BKT 的「答错」似然更新；链上先修节点按路径强度折减，
    避免一次错误把整条链过度拉低。
    """
    from .scheduler import bkt_update

    m_map = mastery_map(conn, user_id)
    updated = {}
    for i, item in enumerate(trace.get("chain", [])):
        kp_id = item["kp"]
        row = m_map.get(kp_id, {})
        p = float(row.get("p_mastery", 0.5))
        s = float(row.get("stability", 1.0))
        d = float(row.get("difficulty", 5.0))
        reps = int(row.get("reps", 0))
        lapses = int(row.get("lapses", 0))
        if i == len(trace.get("chain", [])) - 1:
            p_new = bkt_update(p, correct=False)
            s_new = max(0.6, s * 0.55)
            d_new = min(9.0, d + 0.55)
            lapses += 1
        else:
            strength = float(item.get("edge_weight", 1.0)) * (0.55 if i == 0 else 0.3)
            p_new = p - (1.0 - p) * 0.10 * strength
            s_new = max(0.6, s * 0.85)
            d_new = d
        p_new = max(0.02, min(0.99, p_new))
        next_review = _next_review_datetime(s_new)
        conn.execute(
            "INSERT INTO mastery(user_id,kp_id,p_mastery,stability,difficulty,last_review,"
            "next_review,reps,lapses) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id,kp_id) "
            "DO UPDATE SET p_mastery=excluded.p_mastery, stability=excluded.stability,"
            " difficulty=excluded.difficulty, last_review=excluded.last_review,"
            " next_review=excluded.next_review, reps=excluded.reps, lapses=excluded.lapses",
            (user_id, kp_id, p_new, s_new, d_new, now_str(),
             next_review.strftime("%Y-%m-%d %H:%M:%S"), reps, lapses),
        )
        updated[kp_id] = {"before": round(p, 3), "after": round(p_new, 3)}
    conn.commit()
    return updated


def _next_review_datetime(stability: float):
    from datetime import datetime, timedelta

    from .db import interval_for

    return datetime.now() + timedelta(days=interval_for(stability))




