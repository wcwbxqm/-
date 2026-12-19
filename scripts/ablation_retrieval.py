"""检索四路 RRF 的留一法/单路消融（仅种子查询，开发自查）。

用法：
    python scripts/ablation_retrieval.py
    EMBED_BACKEND=fasttext python scripts/ablation_retrieval.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cuoti import bench  # noqa: E402
from cuoti.core import db, retrieve  # noqa: E402
from cuoti.core.kg import KnowledgeGraph  # noqa: E402
from cuoti.core.retrieve import HybridIndex  # noqa: E402

ROUTES = ("lex", "bm25", "graph", "semantic")


def run(conn, index, active):
    original = retrieve._rrf

    def filtered(rank_lists, weights=None, k=60):
        if active is not None:
            rank_lists = {name: values for name, values in rank_lists.items() if name in active}
        return original(rank_lists, weights, k)

    retrieve._rrf = filtered
    try:
        result = bench.bench_retrieval(conn, index)
    finally:
        retrieve._rrf = original
    return {k: result[k] for k in ("queries", "recall_at_1", "recall_at_3", "recall_at_5", "mrr")}


def main():
    os.environ.setdefault("CUOTI_SEED_HISTORY", "0")
    db.init_db()
    conn = db.get_conn()
    try:
        kg = KnowledgeGraph.load(conn)
        index = HybridIndex(conn, kg)
        out = {
            "backend": index.vector_backend,
            "all": run(conn, index, None),
            "single": {name: run(conn, index, {name}) for name in ROUTES},
            "leave_one_out": {
                name: run(conn, index, set(ROUTES) - {name})
                for name in ROUTES
            },
            "note": "种子题查询，非独立测试集；同一检索器内消融，包含共享名称命中加成。",
        }
    finally:
        conn.close()
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
