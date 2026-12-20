"""路径强度、掌握缺口、深度与近期失误的启发式排序。归一化权重不作概率解释。"""

from __future__ import annotations

import json
import math
import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from .config import DATA_DIR, TRACE_TOP_K, TRACE_TEMPERATURE
from .db import USER_ID, get_preferences, interval_for, mastery_map, now_str
from .kg import KnowledgeGraph
from .personal import parameters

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


def _recent_error_count(conn: sqlite3.Connection, kp_id: str, days: int = 30, user_id: str = USER_ID) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM reviews WHERE user_id=? AND kp_id=? AND correct=0 "
        "AND datetime(ts) >= datetime('now','localtime', ?)",
        (user_id, kp_id, f"-{days} day"),
    ).fetchone()
    return int(row["n"]) if row else 0


def _softmax(values: list[float], temperature: float = 0.12) -> list[float]:
    if not values:
        return []
    m = max(values)
    exps = [math.exp((v - m) / max(temperature, 1e-6)) for v in values]
    total = sum(exps) or 1.0
    return [e / total for e in exps]


def _temperature() -> float:
    """读取合成数据温度校准文件；环境变量可覆盖；默认 0.12。"""
    if os.environ.get("TRACE_TEMPERATURE"):
        return TRACE_TEMPERATURE
    try:
        data = json.loads((Path(DATA_DIR) / "trace_calibration.json").read_text(encoding="utf-8"))
        value = float(data.get("temperature", TRACE_TEMPERATURE))
        return value if 0.01 <= value <= 2.0 else TRACE_TEMPERATURE
    except Exception:
        return TRACE_TEMPERATURE


def _one(
    conn: sqlite3.Connection,
    kg: KnowledgeGraph,
    kp_ids: list[str],
    error_type: str = "程序性错误",
    user_id: str = USER_ID,
    question_id: str | None = None,
    save: bool = False,
    mastery_override: dict[str, float] | None = None,
    *,
    keep_history: bool = False,
) -> dict:
    kp_ids = [k for k in dict.fromkeys(kp_ids) if kg.has(k)]
    if not kp_ids:
        return {"error": "empty_kp"}

    gate = get_preferences(conn)["gate"]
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
        "id": primary,
        "path": [primary],
        "path_weight": 1.0,
        "depth": 0,
        "mastery": _m(primary),
    }
    # 祖先路径（含多跳）
    for anc, info in kg.ancestor_paths(primary, max_depth=4).items():
        candidates[anc] = {
            "id": anc,
            "path": info["path"],
            "path_weight": info["weight"],
            "depth": info["depth"],
            "mastery": _m(anc),
        }

    scored = []
    for cid, c in candidates.items():
        deficit = max(0.02, 1.0 - c["mastery"])
        lam = prior["depth_lambda"] if c["depth"] > 0 else 1.0
        depth_factor = lam ** c["depth"]
        self_discount = prior["self_discount"] if c["depth"] == 0 else 1.0
        # 离线基准隔离真实复习记录。交互试算只改变一个掌握度，保留历史失误。
        errors = _recent_error_count(conn, cid, user_id=user_id) if keep_history or not override else 0
        recent = 1.0 + 0.18 * min(errors, 4)
        score = (deficit**0.8) * (c["path_weight"] ** 0.8) * depth_factor * self_discount * recent
        scored.append(
            {
                **c,
                "deficit": round(deficit, 4),
                "score": score,
                "recent_errors": errors,
                "depth_factor": round(depth_factor, 3),
            }
        )

    scored.sort(key=lambda x: -x["score"])
    probs = _softmax([s["score"] for s in scored], temperature=_temperature())
    for s, p in zip(scored, probs):
        s["confidence"] = round(p, 4)

    top = scored[0]
    # 若最高分就是本题知识点，说明先修链条上没有更可疑的节点
    # 展示前 K 个候选（含直接知识点）
    alternatives = []
    for s in scored[1 : TRACE_TOP_K + 1]:
        node = kg.node(s["id"])
        alternatives.append(
            {
                "id": s["id"],
                "name": node["name"],
                "mastery": round(s["mastery"], 3),
                "score": round(s["score"], 4),
                "confidence": s["confidence"],
                "depth": s["depth"],
            }
        )

    # 构建「补漏起点 -> ... -> 错题关联点」的完整链。
    # 两阶段：① 启发式评分；② 沿强依赖边继续上溯，
    # 找出先修未达标的更早环节。
    path = list(reversed(top["path"])) if top["depth"] > 0 else [primary]
    start = path[0]
    added = 0
    while added < 3:
        weak_parents = []
        for parent, w in kg.direct_prereqs(start):
            if parent in path or w < 0.5:
                continue
            pm = _m(parent)
            if pm < gate:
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
        chain.append(
            {
                "kp": nid,
                "name": node["name"],
                "subject": node["subject"],
                "mastery": round(m, 3),
                "deficit": round(1 - m, 3),
                "edge_weight": round(edge_w, 3),
                "role": role,
            }
        )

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
        "score": round(top["score"], 4),
        "depth": top["depth"],
        "error_type": error_type,
        "mastery": round(top["mastery"], 3),
        "chain": chain,
        "steps": steps,
        "alternatives": alternatives,
        "action": action,
        "engine": "path-ranking",
        "confidence_note": "softmax 相对分；温度参数仅在合成数据上校准，未经真实数据校准，不等同于真实概率",
        "score_kind": "启发式排序权重，未经概率校准",
        "factors": {k: top[k] for k in ("deficit", "path_weight", "depth_factor", "recent_errors")},
        "self_discount": prior["self_discount"] if not top["depth"] else 1.0,
        "weights": [
            {"id": r["id"], "score": round(r["score"], 6), "weight": r["confidence"]} for r in scored
        ],
        "question_id": question_id,
        "created_at": now_str(),
    }

    if save:
        conn.execute(
            "INSERT INTO traces(user_id,question_id,target_kp,root_cause,chain,confidence,"
            "engine,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                user_id,
                question_id,
                primary,
                top["id"],
                json.dumps(result["chain"], ensure_ascii=False),
                result["confidence"],
                result["engine"],
                result["created_at"],
            ),
        )
    return result


def infer(
    conn,
    kg,
    kp_ids,
    error_type="程序性错误",
    user_id=USER_ID,
    question_id=None,
    save=False,
    mastery_override=None,
):
    ids = list(dict.fromkeys(k for k in kp_ids if kg.has(k)))
    if not ids:
        return {"error": "empty_kp"}
    branches = [
        _one(conn, kg, [k], error_type, user_id, question_id, save, mastery_override)
        for k in ids[:6]
        if kg.node(k)["subject"] == kg.node(ids[0])["subject"]
    ]
    return {**branches[0], "branches": branches}


def simulation_options(conn, kg, target):
    """只允许试算本题主考点与评分范围内的同科先修。"""
    mastery = mastery_map(conn)
    parents = kg.ancestor_paths(target, max_depth=4)
    ordered = sorted(parents, key=lambda k: (parents[k]["depth"], -parents[k]["weight"], k))
    return [
        {
            "id": kid,
            "name": kg.name(kid),
            "mastery": mastery.get(kid, {}).get("p_mastery", 0.5),
        }
        for kid in [*ordered, target]
    ]


def simulate(conn, kg, question, kp_id, value):
    """用同一份学习记录比较两条路径。不会保存溯源或触发排期、出题。"""
    target = question["kp_primary"]
    options = {o["id"]: o for o in simulation_options(conn, kg, target)}
    if kp_id not in options or type(value) not in (float, int) or not 0 <= value <= 1:
        raise ValueError("无效的试算参数")

    def summarize(override):
        result = _one(
            conn, kg, [target], question["error_type"], mastery_override=override, keep_history=True
        )
        return {
            "root": result["root_name"],
            "start": result["start_name"],
            "path": [step["name"] for step in result["chain"]],
            "action": result["action"],
        }

    return {
        "topic": options[kp_id],
        "mastery": value,
        "current": summarize(None),
        "simulated": summarize({kp_id: value}),
    }


def _render_steps(
    kg: KnowledgeGraph, chain: list[dict], top: dict, error_type: str, primary: str
) -> list[str]:
    return [
        f"「{kg.name(primary)}」的错因标签为{error_type}。候选按掌握缺口、先修强度、深度和近期复习失误排序。"
    ]


def _action_text(kg, chain, top, primary):
    if len(chain) < 2:
        return f"复查「{kg.name(primary)}」的解题步骤。"
    return "建议复习顺序为 " + " → ".join(c["name"] for c in chain) + "。"


def apply_error_evidence(
    conn: sqlite3.Connection, kg: KnowledgeGraph, trace: dict, user_id: str = USER_ID, *, direct_only=False
) -> dict:
    """把一次真实错误作为证据回写掌握度（贝叶斯式下调）。

    直接知识点按 BKT 的「答错」似然更新；链上先修节点按路径强度折减，
    避免一次错误把整条链过度拉低。
    """
    from .scheduler import bkt_update

    m_map = mastery_map(conn, user_id)
    par = parameters(conn)
    updated = {}
    # 各条路径独立展示，共享先修点只使用一次最强证据。
    effects = {}
    for branch in trace.get("branches") or [trace]:
        for i, item in enumerate(branch["chain"]):
            direct = i == len(branch["chain"]) - 1
            if direct_only and not direct:
                continue
            strength = 1 if direct else float(item.get("edge_weight", 1)) * (0.55 if i == 0 else 0.3)
            if strength > effects.get(item["kp"], (0, None))[0]:
                effects[item["kp"]] = (strength, item)
    for strength, item in effects.values():
        kp_id = item["kp"]
        row = m_map.get(kp_id, {})
        p = float(row.get("p_mastery", 0.5))
        s = float(row.get("stability", 1.0))
        d = float(row.get("difficulty", 5.0))
        reps = int(row.get("reps", 0))
        lapses = int(row.get("lapses", 0))
        if strength == 1:
            p_new = bkt_update(p, correct=False, params=par, learning=False)
            s_new = max(0.6, s * 0.55)
            d_new = min(9.0, d + 0.55)
            lapses += 1
        else:
            p_new = p - (1.0 - p) * 0.10 * strength
            s_new = max(0.6, s * 0.85)
            d_new = d
        p_new = max(0.02, min(0.99, p_new))
        next_review = datetime.now() + timedelta(days=interval_for(s_new * par["scale"], par["target"]))
        conn.execute(
            "INSERT INTO mastery(user_id,kp_id,p_mastery,stability,difficulty,last_review,"
            "next_review,reps,lapses) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id,kp_id) "
            "DO UPDATE SET p_mastery=excluded.p_mastery, stability=excluded.stability,"
            " difficulty=excluded.difficulty, last_review=excluded.last_review,"
            " next_review=excluded.next_review, reps=excluded.reps, lapses=excluded.lapses",
            (
                user_id,
                kp_id,
                p_new,
                s_new,
                d_new,
                now_str(),
                next_review.strftime("%Y-%m-%d %H:%M:%S"),
                reps,
                lapses,
            ),
        )
        updated[kp_id] = {"before": round(p, 3), "after": round(p_new, 3)}
    return updated
