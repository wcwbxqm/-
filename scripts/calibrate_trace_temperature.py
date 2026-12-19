# -*- coding: utf-8 -*-
"""用大规模合成溯源案例拟合 softmax 温度（不是真实学生校准）。

写入 data/trace_calibration.json，trace.py 会自动读取。
温度只改变置信度分布，不改变候选排序。
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cuoti.core import trace as trace_mod
from cuoti.core.db import get_conn
from cuoti.core.kg import KnowledgeGraph

base = ROOT / "data" / "synthetic"
conn = get_conn()
kg = KnowledgeGraph.load(conn)

rows = []
with (base / "trace_cases.jsonl").open(encoding="utf-8") as f:
    for line in f:
        if line.strip():
            rows.append(json.loads(line))

t0 = time.time()
samples = []
for i, case in enumerate(rows):
    result = trace_mod.infer(
        conn, kg, [case["target_kp"]], error_type=case["error_type"],
        mastery_override=case["mastery_override"], save=False)
    if "error" in result:
        continue
    candidates = result.get("candidate_scores") or result.get("weights") or []
    scores = {c["id"]: float(c["score"]) for c in candidates}
    if case["true_root"] not in scores or not scores:
        continue
    samples.append((list(scores.values()), scores[case["true_root"]], result["root_cause"] == case["true_root"]))
    if (i + 1) % 5000 == 0:
        print("processed", i + 1)


def softmax_with_temperature(values, t):
    m = max(values)
    exps = [math.exp((v - m) / max(t, 1e-6)) for v in values]
    total = sum(exps) or 1.0
    return exps, total


split = len(samples) // 2
train, valid = samples[:split], samples[split:]


def nll(t, rows):
    total = 0.0
    for values, true_score, _ in rows:
        exps, denom = softmax_with_temperature(values, t)
        target = math.exp((true_score - max(values)) / max(t, 1e-6))
        total += -math.log(max(target / denom, 1e-12))
    return total / max(len(rows), 1)


def ece(t, rows, bins=10):
    buckets = [[] for _ in range(bins)]
    for values, _, correct in rows:
        exps, denom = softmax_with_temperature(values, t)
        conf = max(exps) / denom
        buckets[min(bins - 1, int(conf * bins))].append((conf, 1.0 if correct else 0.0))
    err = 0.0
    for bucket in buckets:
        if not bucket:
            continue
        avg_conf = sum(c for c, _ in bucket) / len(bucket)
        avg_acc = sum(a for _, a in bucket) / len(bucket)
        err += (len(bucket) / len(rows)) * abs(avg_conf - avg_acc)
    return err


grid = [round(0.04 + i * 0.01, 2) for i in range(61)]
before_nll = nll(0.12, valid)
before_ece = ece(0.12, valid)
best_t, best_nll = 0.12, nll(0.12, train)
for t in grid:
    v = nll(t, train)
    if v < best_nll:
        best_t, best_nll = t, v
after_nll = nll(best_t, valid)
after_ece = ece(best_t, valid)
out = {
    "temperature": best_t,
    "samples": len(samples),
    "train_samples": len(train),
    "validation_samples": len(valid),
    "grid_min": min(grid),
    "grid_max": max(grid),
    "nll_before": round(before_nll, 5),
    "nll_after": round(after_nll, 5),
    "ece_before": round(before_ece, 5),
    "ece_after": round(after_ece, 5),
    "baseline_temperature": 0.12,
    "source": "data/synthetic/trace_cases.jsonl",
    "note": "在合成案例的训练半集拟合温度，在另一半验证；不是真实学生概率校准。",
    "runtime_sec": round(time.time() - t0, 2),
}
path = ROOT / "data" / "trace_calibration.json"
path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=2))
print("saved", path)
