# -*- coding: utf-8 -*-
"""在大规模合成数据上跑离线评测，结果写入 data/synthetic_results.json。

这些指标只说明“在合成数据上的自洽表现”，不是真实教学效果。
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cuoti.core import trace as trace_mod
from cuoti.core.db import get_conn
from cuoti.core.kg import KnowledgeGraph
from cuoti.core.retrieve import HybridIndex

base = ROOT / "data" / "synthetic"
conn = get_conn()
kg = KnowledgeGraph.load(conn)


def read_jsonl(name: str):
    with (base / name).open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


t0 = time.time()
trace_rows = list(read_jsonl("trace_cases.jsonl"))
hits1 = hits3 = 0
rr = 0.0
for case in trace_rows:
    result = trace_mod.infer(
        conn, kg, [case["target_kp"]], error_type=case["error_type"],
        mastery_override=case["mastery_override"], save=False)
    if "error" in result:
        continue
    preds = [result["root_cause"]] + [a["id"] for a in result["alternatives"]]
    if result["root_cause"] == case["true_root"]:
        hits1 += 1
    if case["true_root"] in preds[:3]:
        hits3 += 1
    if case["true_root"] in preds:
        rr += 1.0 / (preds.index(case["true_root"]) + 1)
trace_metrics = {
    "samples": len(trace_rows),
    "top1": round(hits1 / max(len(trace_rows), 1), 4),
    "top3": round(hits3 / max(len(trace_rows), 1), 4),
    "mrr": round(rr / max(len(trace_rows), 1), 4),
    "source": "data/synthetic/trace_cases.jsonl",
}

query_rows = list(read_jsonl("retrieval_queries.jsonl"))
index = HybridIndex(conn, kg)
rec = {1: 0, 3: 0, 5: 0}
qrr = 0.0
for row in query_rows:
    hits = index.search_kps(row["query"], top_k=5, subject=row["subject"])
    ids = [h["id"] for h in hits]
    try:
        rank = ids.index(row["expected_kp"]) + 1
    except ValueError:
        rank = 99
    for k in rec:
        if rank <= k:
            rec[k] += 1
    if rank <= 5:
        qrr += 1.0 / rank
retrieval_metrics = {
    "queries": len(query_rows),
    "recall_at_1": round(rec[1] / max(len(query_rows), 1), 4),
    "recall_at_3": round(rec[3] / max(len(query_rows), 1), 4),
    "recall_at_5": round(rec[5] / max(len(query_rows), 1), 4),
    "mrr": round(qrr / max(len(query_rows), 1), 4),
    "source": "data/synthetic/retrieval_queries.jsonl",
}

events = list(read_jsonl("review_events.jsonl"))
event_metrics = {
    "events": len(events),
    "students": len({e["student_id"] for e in events}),
    "correct_rate": round(sum(e["correct"] for e in events) / max(len(events), 1), 4),
    "mean_r_before": round(sum(e["r_before"] for e in events) / max(len(events), 1), 4),
}

out = {
    "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    "runtime_sec": round(time.time() - t0, 2),
    "note": "合成数据自洽评测；不是真实学生数据，不代表真实教学效果。",
    "trace": trace_metrics,
    "retrieval": retrieval_metrics,
    "review_events": event_metrics,
}
path = ROOT / "data" / "synthetic_results.json"
path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=2))
print("saved", path)
