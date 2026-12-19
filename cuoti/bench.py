# -*- coding: utf-8 -*-
"""离线可复现评测：溯源、检索、排期模拟与消融。

运行： python -m cuoti.bench
输出： data/results.json
"""

from __future__ import annotations

import json
import random
import sqlite3
from datetime import datetime
from pathlib import Path

from .core import trace as trace_mod
from .core.config import DATA_DIR
from .core.db import interval_for
from .core.kg import KnowledgeGraph
from .core.retrieve import HybridIndex
from .core.scheduler import bkt_update, fsrs_retrievability, fsrs_update

FIXED_INTERVALS = [1, 2, 4, 7, 15, 30, 60, 120]
BENCH_VERSION = 2
ERROR_TYPES = ["概念性错误", "程序性错误", "计算性错误", "审题错误", "策略性错误"]


# ---------------------------------------------------------------- 1. 溯源
def bench_trace(conn: sqlite3.Connection, kg: KnowledgeGraph, samples: int = 5000, seed: int = 42) -> dict:
    rng = random.Random(seed)
    eligible = []
    for kp in kg.nodes:
        anc = kg.ancestor_paths(kp, max_depth=4)
        deep = [a for a, info in anc.items() if info["depth"] >= 2]
        if deep:
            eligible.append((kp, deep, anc))

    hits1 = hits3 = 0
    rr_sum = 0.0
    direct_hits = 0
    min_hits = 0
    n = 0
    conf_hit = 0.0
    conf_miss = 0.0
    n_hit = n_miss = 0
    overconf_wrong = 0
    up_n = up_hit = dir_n = dir_hit = 0
    details = []
    for _ in range(samples):
        target, deep, anc = rng.choice(eligible)
        # 生成真实薄弱根因：给所有祖先一个缺陷值，取「缺陷 × 路径强度」最大者为真值
        defects: dict[str, float] = {}
        for a in anc:
            defects[a] = rng.uniform(0.05, 0.45)
        true_root = rng.choice(deep)
        defects[true_root] = rng.uniform(0.80, 0.95)
        for a in anc:
            if a != true_root and rng.random() < 0.2:
                defects[a] = rng.uniform(0.55, 0.78)  # 干扰项

        gt_scores = {
            a: (defects[a] ** 0.8) * (anc[a]["weight"] ** 0.8) * (0.9 ** anc[a]["depth"]) for a in anc
        }
        target_mastery = round(rng.uniform(0.58, 0.72), 3)
        override = {nid: round(1.0 - rng.uniform(0.05, 0.2), 3) for nid in kg.nodes}
        for a, d in defects.items():
            override[a] = round(max(0.05, min(0.95, 1.0 - d)), 3)
        override[target] = target_mastery
        gt_scores[target] = (1.0 - target_mastery) ** 0.8
        gt = max(gt_scores, key=lambda k: gt_scores[k])

        etype = rng.choice(ERROR_TYPES)
        result = trace_mod.infer(conn, kg, [target], error_type=etype, mastery_override=override, save=False)
        if "error" in result:
            continue
        n += 1
        preds = [result["root_cause"]] + [a["id"] for a in result["alternatives"]]
        if result["root_cause"] == gt:
            hits1 += 1
        if gt in preds[:3]:
            hits3 += 1
        if result["root_cause"] == gt:
            conf_hit += result["confidence"]
            n_hit += 1
        else:
            conf_miss += result["confidence"]
            n_miss += 1
            if result["confidence"] >= 0.7:
                overconf_wrong += 1
        try:
            rank = preds.index(gt) + 1
            rr_sum += 1.0 / rank
        except ValueError:
            pass

        # 条件准确率：根因在上游 vs 根因就是本题知识点
        if gt != target:
            up_n += 1
            if result["root_cause"] == gt:
                up_hit += 1
        else:
            dir_n += 1
            if result["root_cause"] == gt:
                dir_hit += 1

        # 基线：直接知识点 / 最低掌握度
        if gt == target:
            direct_hits += 1
        cand_ids = [target] + list(anc.keys())
        min_mastery = min(cand_ids, key=lambda k: override.get(k, 0.5))
        if min_mastery == gt:
            min_hits += 1

        if len(details) < 6:
            details.append(
                {
                    "target": kg.name(target),
                    "true_root": kg.name(gt),
                    "predicted": result["root_name"],
                    "confidence": result["confidence"],
                    "hit": result["root_cause"] == gt,
                }
            )

    n = max(n, 1)
    return {
        "samples": n,
        "top1": round(hits1 / n, 4),
        "top3": round(hits3 / n, 4),
        "mrr": round(rr_sum / n, 4),
        "baseline_direct_top1": round(direct_hits / n, 4),
        "baseline_min_mastery_top1": round(min_hits / n, 4),
        "mean_confidence_hit": round(conf_hit / max(n_hit, 1), 4),
        "mean_confidence_miss": round(conf_miss / max(n_miss, 1), 4),
        "overconfident_wrong_rate": round(overconf_wrong / n, 4),
        "upstream_cases": up_n,
        "upstream_top1": round(up_hit / max(up_n, 1), 4),
        "direct_cases": dir_n,
        "direct_top1": round(dir_hit / max(dir_n, 1), 4),
        "examples": details,
        "config": {"samples": samples, "seed": seed, "max_depth": 4},
    }


# ---------------------------------------------------------------- 2. 检索
def bench_retrieval(conn: sqlite3.Connection, index: HybridIndex) -> dict:
    rows = list(conn.execute("SELECT id,subject,stem,kp_primary FROM questions WHERE source='seed'"))
    rec = {1: 0, 3: 0, 5: 0}
    rr = 0.0
    fails = []
    for r in rows:
        hits = index.search_kps(r["stem"], top_k=5, subject=r["subject"])
        ids = [h["id"] for h in hits]
        try:
            rank = ids.index(r["kp_primary"]) + 1
        except ValueError:
            rank = 99
        for k in rec:
            if rank <= k:
                rec[k] += 1
        rr += 1.0 / rank if rank <= 5 else 0.0
        if rank > 1 and len(fails) < 6:
            fails.append(
                {
                    "question": r["stem"][:60],
                    "expected": r["kp_primary"],
                    "predicted": ids[:3],
                    "rank": rank if rank <= 5 else None,
                }
            )
    n = max(len(rows), 1)
    return {
        "queries": len(rows),
        "recall_at_1": round(rec[1] / n, 4),
        "recall_at_3": round(rec[3] / n, 4),
        "recall_at_5": round(rec[5] / n, 4),
        "mrr": round(rr / n, 4),
        "misses": fails,
        "route": "vector + BM25 + graph expansion, RRF(k=60)",
    }


# ---------------------------------------------------------------- 3. 排期模拟
def _simulate(kg: KnowledgeGraph, policy: str, days: int = 90, seed: int = 7) -> dict:
    rng = random.Random(seed)
    kps = [k for k in kg.nodes if kg.direct_prereqs(k)]
    rng.shuffle(kps)
    kps = kps[:24]
    states = {}
    for kp in kps:
        states[kp] = {
            "p": rng.uniform(0.45, 0.75),
            "S": rng.uniform(1.0, 4.0),
            "D": rng.uniform(3.0, 7.0),
            "next": 0,
            "last": 0,
            "reps": 0,
        }
    reviews = 0
    gate_reviews = 0
    r_at_review: list[float] = []
    for day in range(days):
        for kp in kps:
            st = states[kp]
            if st["next"] > day:
                continue
            elapsed = day - st["last"]
            if any(states.get(par, {}).get("p", 1.0) < 0.60 for par, _ in kg.direct_prereqs(kp)):
                gate_reviews += 1
            r = fsrs_retrievability(elapsed, st["S"])
            r_at_review.append(r)
            success = rng.random() < (0.08 + 0.88 * r)
            grade = 4 if (success and r > 0.85) else (3 if success else 1)
            S, D = fsrs_update(st["S"], st["D"], grade, r)
            # 先修就绪度调制学习增益：先修越稳，后继的学习迁移越充分
            p_old = st["p"]
            p_bkt = bkt_update(p_old, success)
            par_ps = [states[par]["p"] for par, _ in kg.direct_prereqs(kp) if par in states]
            ready = (sum(par_ps) / len(par_ps)) if par_ps else 1.0
            p = p_old + (p_bkt - p_old) * (0.35 + 0.65 * ready)
            st.update(S=S, D=D, p=p, last=day, reps=st["reps"] + 1)
            reviews += 1

            if policy == "fixed":
                interval = FIXED_INTERVALS[min(st["reps"] - 1, len(FIXED_INTERVALS) - 1)]
            elif policy == "fsrs":
                interval = interval_for(S)
            else:  # mastery-gated
                eff = S * (0.55 + 0.45 * p)
                interval = interval_for(eff)
                gates = [par for par, _ in kg.direct_prereqs(kp) if states.get(par, {}).get("p", 0.7) < 0.60]
                if gates:
                    interval = min(interval, 2.0)
                    if policy == "dual":
                        gate = gates[0]
                        gst = states[gate]
                        if gst["next"] <= day:
                            g_r = fsrs_retrievability(day - gst["last"], gst["S"])
                            g_ok = rng.random() < (0.08 + 0.88 * g_r)
                            g_S, g_D = fsrs_update(gst["S"], gst["D"], 3 if g_ok else 1, g_r)
                            gst.update(
                                S=g_S,
                                D=g_D,
                                p=bkt_update(gst["p"], g_ok),
                                last=day,
                                reps=gst["reps"] + 1,
                                next=day + 1,
                            )
                            reviews += 1
            st["next"] = day + max(1, int(round(interval)))

    final_r = [fsrs_retrievability(days - st["last"], st["S"]) for st in states.values()]
    final_p = [st["p"] for st in states.values()]
    avg_r = sum(r_at_review) / max(len(r_at_review), 1)
    per_kp = reviews / len(kps)
    return {
        "avg_retention_at_review": round(avg_r, 4),
        "reviews": reviews,
        "reviews_per_kp": round(per_kp, 2),
        "final_retention": round(sum(final_r) / len(final_r), 4),
        "final_mastery": round(sum(final_p) / len(final_p), 4),
        "efficiency": round(avg_r / max(per_kp, 1e-6), 5),
        "gate_violation_rate": round(gate_reviews / max(reviews, 1), 4),
    }


def bench_scheduling(kg: KnowledgeGraph, seeds: tuple[int, ...] | None = None) -> dict:
    if seeds is None:
        seeds = tuple(range(7, 107))
    policies = ["fixed", "fsrs", "gated", "dual"]
    out: dict[str, dict] = {}
    for policy in policies:
        runs = [_simulate(kg, policy, seed=s) for s in seeds]
        keys = runs[0].keys()
        out[policy] = {k: round(sum(r[k] for r in runs) / len(runs), 4) for k in keys}
    labels = {
        "fixed": "固定间隔 1/2/4/7/15/30",
        "fsrs": "纯 FSRS-4.5",
        "gated": "FSRS + 掌握度调制",
        "dual": "双通道 + 前置门控（本系统）",
    }
    for k, v in out.items():
        v["label"] = labels[k]
    return {
        "days": 90,
        "kp_count": 24,
        "seeds": list(seeds),
        "policies": out,
        "note": "avg_retention_at_review 为复习时点的记忆保留率；"
        "efficiency = 平均保留率 / 每知识点复习次数。",
    }


# ---------------------------------------------------------------- 4. 汇总
def run_bench(conn: sqlite3.Connection, kg: KnowledgeGraph, index: HybridIndex) -> dict:
    t0 = datetime.now()
    result = {
        "generated_at": t0.strftime("%Y-%m-%d %H:%M:%S"),
        "bench_version": BENCH_VERSION,
        "graph": kg.stats(),
        "embedding_backend": index.vector_backend,
        "trace": bench_trace(conn, kg),
        "retrieval": bench_retrieval(conn, index),
        "scheduling": bench_scheduling(kg),
        "runtime_sec": 0.0,
    }
    result["runtime_sec"] = round((datetime.now() - t0).total_seconds(), 3)
    return result


def save(result: dict, path: Path | None = None) -> Path:
    path = path or (DATA_DIR / "results.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


if __name__ == "__main__":  # pragma: no cover
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    from .core.db import get_conn, init_db
    from .core.retrieve import HybridIndex as HI

    init_db()
    conn = get_conn()
    kg = KnowledgeGraph.load(conn)
    idx = HI(conn, kg)
    res = run_bench(conn, kg, idx)
    p = save(res)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    print("saved:", p)
