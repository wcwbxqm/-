# -*- coding: utf-8 -*-
"""混合检索：向量 + 关键词(BM25) + 图谱扩展，RRF 融合。

设计参考 LightRAG（Guo et al., 2024）的 dual-level retrieval 与
GraphRAG（Edge et al., 2024）的图扩展思想；融合策略采用
Reciprocal Rank Fusion（Cormack et al., 2009）。
"""

from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from .bm25 import BM25
from .config import EMBED_BACKEND, RRF_K
from .embed import unpack, vectorize
from .semantic import encoder
from .static_vectors import encode, expand, model
from .text import tokenize


def _rrf(
    rank_lists: dict[str, list[str]], weights: dict[str, float] | None = None, k: float = RRF_K
) -> dict[str, float]:
    weights = weights or {}
    fused: dict[str, float] = {}
    for name, ranked in rank_lists.items():
        w = weights.get(name, 1.0)
        for rank, doc_id in enumerate(ranked, start=1):
            fused[doc_id] = fused.get(doc_id, 0.0) + w / (k + rank)
    return fused


class ProjectionIndex:
    """大科目按随机超平面分桶。命中桶投票与关键词候选合并后精排。"""

    def __init__(self, ids, matrix):
        self.positions = {kid: i for i, kid in enumerate(ids)}
        self.planes = np.random.default_rng(2026).standard_normal((matrix.shape[1], 64), dtype=np.float32)
        self.tables = [defaultdict(list) for _ in range(8)]
        for i, sig in enumerate(np.packbits(matrix @ self.planes > 0, axis=1)):
            for table, code in zip(self.tables, sig):
                table[int(code)].append(i)

    def candidates(self, query, keywords):
        votes = Counter()
        for table, code in zip(self.tables, np.packbits(query @ self.planes > 0)):
            votes.update(table.get(int(code), ())[:256])
        return sorted({self.positions[k] for k in keywords} | {i for i, n in votes.most_common(192)})


class HybridIndex:
    """只缓存科目内的知识点。题目按倒排表召回后再做有限次相似度计算。"""

    def __init__(self, conn, kg):
        self.kg = kg
        self.semantic = encoder()
        self.vector_backend = "hash" if EMBED_BACKEND == "hash" or not model() else "fastText-zh"
        if self.semantic.available:
            self.vector_backend = self.semantic.backend
        self.bge_subjects = set()
        self.groups = {}
        for kid, node in kg.nodes.items():
            self.groups.setdefault(node["subject"], []).append(kid)
        self.indices = {}
        self.buckets = {}
        for subject, ids in self.groups.items():
            bm = BM25()
            texts = []
            hashes = []
            for kid in ids:
                row = kg.node(kid)
                text = f"{row['name']} {row['name']} {row['aliases']} {row['description']}"
                bm.add(kid, tokenize(text))
                texts.append(text)
                hashes.append(unpack(row["embedding"]))
            dense = None
            if self.semantic.available:
                dense = self._neural(texts)
                if dense is not None:
                    self.bge_subjects.add(subject)
            if dense is None:
                dense = (
                    np.stack([encode(t) for t in texts])
                    if self.vector_backend != "hash"
                    else np.zeros((len(texts), 1), np.float32)
                )
            self.indices[subject] = (bm, dense, np.stack(hashes))
            if len(ids) > 384:
                self.buckets[subject] = tuple(ProjectionIndex(ids, m) for m in self.indices[subject][1:])

        if self.semantic.available and not self.bge_subjects:
            self.vector_backend = "fastText-zh" if model() else "hash"

    def _neural(self, texts, query=False):
        try:
            arr = self.semantic.encode(texts, query=query)
            if arr is not None and arr.shape == (len(texts), self.semantic.dim) and np.isfinite(arr).all():
                return arr
        except (RuntimeError, ValueError, TypeError, MemoryError, AttributeError):
            pass
        return None

    def search_kps(self, query, top_k=5, subject=""):
        if not query:
            return []
        if not subject:
            combined = [hit for sub in self.groups for hit in self.search_kps(query, top_k, sub)]
            return sorted(combined, key=lambda h: -h["score"])[:top_k]
        query = expand(query)
        ids = self.groups.get(subject)
        if not ids:
            return []
        bm, dense, hashes = self.indices[subject]
        lim = max(10, top_k * 3)
        bm25_map = dict(bm.search(tokenize(query), lim))
        hq = vectorize(query)
        if subject in self.bge_subjects:
            emb = self._neural([query], True)
            sq = emb[0] if emb is not None else np.zeros(dense.shape[1], np.float32)
        else:
            sq = encode(query) if dense.shape[1] > 1 else np.zeros(1, np.float32)
        if subject in self.buckets:
            d, h = self.buckets[subject]
            positions = sorted(set(d.candidates(sq, bm25_map)) | set(h.candidates(hq, bm25_map)))
            if not positions:
                return []
            ids = [ids[i] for i in positions]
            dense, hashes = dense[positions], hashes[positions]
        lex = dict(zip(ids, (hashes @ hq).tolist()))
        sem = dict(zip(ids, (dense @ sq).tolist()))

        def ranking(scores, threshold):
            return sorted((k for k in ids if scores[k] > threshold), key=lambda k: -scores[k])[:lim]

        vec_rank = ranking(lex, 0.04)
        sem_rank = ranking(sem, 0.12)
        bm25_rank = list(bm25_map)
        anchors = list(dict.fromkeys(bm25_rank[:3] + vec_rank[:3] + sem_rank[:2]))
        graph = {}
        for anchor in anchors:
            for parent, info in self.kg.ancestor_paths(anchor, 2).items():
                if parent not in anchors and self.kg.node(parent)["subject"] == subject:
                    graph[parent] = max(
                        graph.get(parent, 0), max(1, bm25_map.get(anchor, 0)) * info["weight"]
                    )
        fused = _rrf(
            {
                "lex": vec_rank,
                "bm25": bm25_rank,
                "graph": sorted(graph, key=lambda k: -graph[k]),
                "semantic": sem_rank,
            },
            {"lex": 0.8, "bm25": 1.2, "graph": 0.55, "semantic": 0.85},
        )
        for k in fused:
            row = self.kg.node(k)
            names = [row["name"], *row["aliases"].split()]
            hit = max([len(n) for n in names if len(n) >= 2 and n.casefold() in query.casefold()] + [0])
            fused[k] += min(0.025, 0.0045 * hit)
        out = []
        for k in sorted(fused, key=lambda k: (-fused[k], k))[:top_k]:
            row = self.kg.node(k)
            out.append(
                {
                    "id": k,
                    "vector_backend": self.vector_backend,
                    **{field: row[field] for field in ("name", "subject", "chapter", "stage")},
                    "score": round(fused[k], 6),
                    "parts": {
                        "vector": round(lex.get(k, 0), 4),
                        "semantic": round(sem.get(k, 0), 4),
                        "bm25": round(bm25_map.get(k, 0), 3),
                        "graph": round(graph.get(k, 0), 3),
                    },
                }
            )
        return out

    def search_questions(self, conn, query, top_k=8, kp_ids=None, subject="", exclude=""):
        if not subject:
            return []
        query = expand(query)
        terms = list(dict.fromkeys(tokenize(query)))[:48]
        hits = {}
        if terms:
            marks = ",".join("?" for _ in terms)
            hits = dict(
                conn.execute(
                    f"SELECT qid,SUM(MIN(freq,3)) FROM qterms WHERE subject=? AND term IN ({marks}) GROUP BY qid ORDER BY 2 DESC,qid LIMIT 96",
                    [subject, *terms],
                )
            )
        related = {}
        for kp in kp_ids or []:
            if self.kg.node(kp)["subject"] != subject:
                continue
            related[kp] = 1.0
            for parent, w in self.kg.direct_prereqs(kp):
                related[parent] = max(related.get(parent, 0), w * 0.5)
        graph = {}
        for kp, weight in list(related.items())[:10]:
            for r in conn.execute(
                "SELECT id FROM questions WHERE subject=? AND kp_primary=? ORDER BY difficulty LIMIT 12",
                (subject, kp),
            ):
                graph[r[0]] = weight
        pool = (set(hits) | set(graph)) - {exclude}
        if not pool and kp_ids:
            return []
        marks = ",".join("?" for _ in pool)
        rows = {
            r["id"]: r
            for r in conn.execute(
                f"SELECT id,subject,stem,kp_primary,kp_tags,question_type,created_at,error_type,difficulty,embedding FROM questions WHERE subject=? AND id IN ({marks})",
                [subject, *sorted(pool)],
            )
        }
        if not kp_ids:
            # 文本搜索只扩展至高相关知识点，避免短词检索被弱相关考点占满。
            for hit in self.search_kps(query, 3, subject):
                if hit["parts"]["bm25"] <= 0 and hit["parts"]["semantic"] < 0.65:
                    continue
                for r in conn.execute(
                    "SELECT id,subject,stem,kp_primary,kp_tags,question_type,created_at,error_type,difficulty,embedding FROM questions WHERE subject=? AND kp_primary=? ORDER BY rowid DESC LIMIT 12",
                    (subject, hit["id"]),
                ):
                    if r["id"] != exclude:
                        rows[r["id"]] = r
                        graph[r["id"]] = hit["score"]
        query_vec = vectorize(query)
        vec = {k: float(unpack(r["embedding"]) @ query_vec) for k, r in rows.items()}
        signals = [("lex", hits), ("hash", vec), ("graph", graph)]
        ids = sorted(rows, key=lambda k: (-hits.get(k, 0), k))[:32]
        if ids and subject in self.bge_subjects:
            qvec = self._neural([query], True)
            vecs = self._neural([rows[k]["stem"] for k in ids])
            if qvec is not None and vecs is not None:
                signals.append(("bge", dict(zip(ids, (vecs @ qvec[0]).tolist()))))
        fused = _rrf({name: sorted(scores, key=lambda k: (-scores[k], k)) for name, scores in signals})
        ranking = sorted(
            rows, key=lambda k: (query.casefold() not in rows[k]["stem"].casefold(), -fused.get(k, 0), k)
        )
        return [
            {
                **{f: rows[k][f] for f in rows[k].keys() if f != "embedding"},
                "kp_name": self.kg.name(rows[k]["kp_primary"]),
                "score": round(fused[k], 5),
            }
            for k in ranking[:top_k]
        ]

    def similar_kp_questions(self, conn, kp_id, limit=5):
        return [
            dict(r)
            for r in conn.execute(
                "SELECT id,stem,error_type,difficulty FROM questions WHERE kp_primary=? ORDER BY difficulty DESC LIMIT ?",
                (kp_id, limit),
            )
        ]

    def graph_neighborhood(self, kp_id: str, depth: int = 2) -> dict:
        neigh = {"nodes": [], "edges": []}
        seen = {kp_id}
        frontier = [kp_id]
        for _ in range(depth):
            nxt = []
            for cur in frontier:
                for parent, w in self.kg.parents.get(cur, []):
                    if parent not in seen:
                        seen.add(parent)
                        nxt.append(parent)
                for child, w in self.kg.children.get(cur, []):
                    if child not in seen:
                        seen.add(child)
                        nxt.append(child)
            frontier = nxt
        for nid in seen:
            node = self.kg.node(nid)
            neigh["nodes"].append({"id": nid, "name": node["name"], "subject": node["subject"]})
        for src in seen:
            for dst, w in self.kg.children.get(src, []):
                if dst in seen:
                    neigh["edges"].append({"source": src, "target": dst, "weight": w})
        return neigh
