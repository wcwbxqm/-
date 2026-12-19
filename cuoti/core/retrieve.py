# -*- coding: utf-8 -*-
"""三路混合检索：向量 + 关键词(BM25) + 图谱扩展，RRF 融合。

设计参考 LightRAG（Guo et al., 2024）的 dual-level retrieval 与
GraphRAG（Edge et al., 2024）的图扩展思想；融合策略采用
Reciprocal Rank Fusion（Cormack et al., 2009）。
"""
from __future__ import annotations

import hashlib
import sqlite3

import numpy as np

from .bm25 import BM25
from .db import get_conn
from .config import DATA_DIR, EMBED_DIM, RRF_K
from .embed import cosine, unpack, vectorize
from .kg import KnowledgeGraph
from .semantic import SemanticEmbedder
from .text import normalize, tokenize


def _rrf(rank_lists: dict[str, list[str]], weights: dict[str, float] | None = None,
         k: float = RRF_K) -> dict[str, float]:
    weights = weights or {}
    fused: dict[str, float] = {}
    for name, ranked in rank_lists.items():
        w = weights.get(name, 1.0)
        for rank, doc_id in enumerate(ranked, start=1):
            fused[doc_id] = fused.get(doc_id, 0.0) + w / (k + rank)
    return fused


class HybridIndex:
    def __init__(self, conn: sqlite3.Connection, kg: KnowledgeGraph):
        # 索引持有独立的只读连接，避免与请求级连接生命周期耦合
        self.conn = get_conn()
        self.kg = kg
        self.semantic = SemanticEmbedder()
        self.vector_backend = "hash"
        self.kp_ids: list[str] = []
        self.kp_matrix = np.zeros((0, EMBED_DIM), dtype=np.float32)
        self.kp_semantic = None
        self.q_ids: list[str] = []
        self.q_matrix = np.zeros((0, EMBED_DIM), dtype=np.float32)
        self.q_semantic = None
        self.kp_bm25 = BM25()
        self.q_bm25 = BM25()
        self.rebuild()

    # ---------------------------------------------------------- 索引
    def rebuild(self) -> None:
        kp_rows = list(self.conn.execute(
            "SELECT id,name,aliases,description,embedding FROM knowledge_points"))
        self.kp_ids = [r["id"] for r in kp_rows]
        if kp_rows:
            self.kp_matrix = np.stack([unpack(r["embedding"]) for r in kp_rows])
        else:
            self.kp_matrix = np.zeros((0, EMBED_DIM), dtype=np.float32)
        self.kp_bm25 = BM25()
        kp_texts = []
        for r in kp_rows:
            text = f"{r['name']} {r['name']} {r['name']} {r['aliases']} {r['description']}"
            self.kp_bm25.add(r["id"], tokenize(text))
            kp_texts.append(f"{r['name']}；{r['aliases']}；{r['description']}")

        q_rows = list(self.conn.execute(
            "SELECT id,stem,answer,embedding FROM questions"))
        self.q_ids = [r["id"] for r in q_rows]
        if q_rows:
            self.q_matrix = np.stack([unpack(r["embedding"]) for r in q_rows])
        else:
            self.q_matrix = np.zeros((0, EMBED_DIM), dtype=np.float32)
        self.q_bm25 = BM25()
        q_texts = []
        for r in q_rows:
            self.q_bm25.add(r["id"], tokenize(f"{r['stem']} {r['answer'] or ''}"))
            q_texts.append(f"{r['stem']} {r['answer'] or ''}".strip())

        # 语义矩阵只在本地模型存在时构建；失败则继续使用哈希向量。
        self.kp_semantic = None
        self.q_semantic = None
        self.vector_backend = "hash"
        if self.semantic.available:
            try:
                signature = hashlib.md5((
                    self.semantic.backend + "\n" + "\n".join(kp_texts) +
                    "\n--QUESTIONS--\n" + "\n".join(q_texts)).encode("utf-8")).hexdigest()
                cache_path = DATA_DIR / "semantic_cache.npz"
                kp_sem = q_sem = None
                if cache_path.exists():
                    try:
                        cached = np.load(cache_path)
                        if str(cached["signature"]) == signature:
                            kp_sem = cached["kp"].astype(np.float32)
                            q_sem = cached["q"].astype(np.float32)
                    except Exception:
                        kp_sem = q_sem = None
                if kp_sem is None or q_sem is None:
                    kp_sem = self.semantic.encode(kp_texts) if kp_texts else None
                    q_sem = self.semantic.encode(q_texts) if q_texts else None
                    if kp_sem is not None and q_sem is not None:
                        try:
                            np.savez(cache_path, signature=signature, kp=kp_sem, q=q_sem)
                        except Exception:
                            pass
                if kp_sem is not None and q_sem is not None:
                    self.kp_semantic = kp_sem
                    self.q_semantic = q_sem
                    self.vector_backend = self.semantic.backend + "+hash"
            except Exception as exc:
                print(f"[semantic] 向量构建失败，回退哈希: {exc}")

    # ---------------------------------------------------------- 知识点检索
    def search_kps(self, query: str, top_k: int = 5, subject: str = "") -> list[dict]:
        query = normalize(query)
        if not query:
            return []
        vec_scores = np.zeros(len(self.kp_ids))
        hash_scores = np.zeros(len(self.kp_ids))
        has_semantic = False
        if self.kp_semantic is not None:
            qv = self.semantic.encode_one(query, query=True)
            if qv is not None:
                vec_scores = self.kp_semantic @ qv
                has_semantic = True
        hash_qv = vectorize(query)
        if len(self.kp_ids):
            hash_scores = self.kp_matrix @ hash_qv
        if not has_semantic:
            vec_scores = hash_scores
        allowed = None
        if subject:
            allowed = {kid for kid, n in self.kg.nodes.items()
                       if n.get("subject") == subject}
        vec_order = list(np.argsort(-vec_scores))
        if allowed is not None:
            vec_order = [i for i in vec_order if self.kp_ids[i] in allowed]
        vec_rank = [self.kp_ids[i] for i in vec_order[: max(8, top_k * 3)]]
        hash_order = list(np.argsort(-hash_scores))
        if allowed is not None:
            hash_order = [i for i in hash_order if self.kp_ids[i] in allowed]
        hash_rank = [self.kp_ids[i] for i in hash_order[: max(8, top_k * 3)]]
        bm25_limit = max(16, top_k * 6) if allowed is not None else max(8, top_k * 3)
        bm25_hits = self.kp_bm25.search(tokenize(query), limit=bm25_limit)
        if allowed is not None:
            bm25_hits = [(doc, sc) for doc, sc in bm25_hits if doc in allowed]
        bm25_rank = [doc for doc, _ in bm25_hits
                     if allowed is None or doc in allowed][: max(8, top_k * 3)]
        bm25_map = dict(bm25_hits)

        # 第三路：图谱扩展。以关键词/向量的前几名作为锚点，沿前置边扩散。
        # 锚点本身已出现在前两路中，这里只贡献「新增的邻居」，避免重复计分。
        anchors = list(dict.fromkeys(bm25_rank[:3] + vec_rank[:3]))
        anchor_set = set(anchors)
        graph_scores: dict[str, float] = {}
        for anchor in anchors:
            base = max(bm25_map.get(anchor, 0.0), 1.0)
            for anc, info in self.kg.ancestor_paths(anchor, max_depth=2).items():
                if anc in anchor_set:
                    continue
                if allowed is not None and anc not in allowed:
                    continue
                graph_scores[anc] = max(graph_scores.get(anc, 0.0), base * info["weight"])
        graph_rank = [k for k, _ in sorted(graph_scores.items(), key=lambda kv: -kv[1])]

        rank_lists = {"vec": vec_rank, "bm25": bm25_rank, "graph": graph_rank}
        weights = {"vec": 1.0, "bm25": 1.2, "graph": 0.8}
        # 语义与哈希不是替代关系：同时保留词面路，避免语义模型在少数查询上
        # 把精确术语的 Top-1 稀释；该路只参与融合，不改变单路排序。
        if has_semantic:
            rank_lists["hash"] = hash_rank
            weights["hash"] = 0.6
        fused = _rrf(rank_lists, weights)

        if allowed is not None:
            fused = {k: v for k, v in fused.items() if k in allowed}

        # 名称/别名精确命中加权（短文本场景下强信号）；越长的别名越具体
        for kp_id in list(fused.keys()):
            node = self.kg.node(kp_id)
            names = [node.get("name", "")] + str(node.get("aliases", "")).split()
            matched = [len(n) for n in names if n and len(n) >= 2 and n in query]
            if matched:
                fused[kp_id] += min(0.02, 0.004 * max(matched))

        ranked = sorted(fused.items(), key=lambda kv: -kv[1])[:top_k]
        # 轻量重排：如果词面检索的第一名已经进入融合前 K，保留其作为 Top-1，
        # Top-K 集合不变，因此不会牺牲 Recall@5；这对短题干和专有名词更稳定。
        if has_semantic and hash_rank:
            pool = sorted(fused.items(), key=lambda kv: -kv[1])[:max(top_k, 5)]
            top_hash = hash_rank[0]
            if any(k == top_hash for k, _ in pool[:2]):
                pool = [x for x in pool if x[0] == top_hash] + [x for x in pool if x[0] != top_hash]
            ranked = pool[:top_k]

        out = []
        for kp_id, score in ranked:
            node = self.kg.node(kp_id)
            out.append({
                "id": kp_id,
                "name": node.get("name", kp_id),
                "subject": node.get("subject", ""),
                "stage": node.get("stage", ""),
                "chapter": node.get("chapter", ""),
                "score": round(float(score), 5),
                "vector_backend": self.vector_backend,
                "parts": {
                    "vector": round(float(vec_scores[self.kp_ids.index(kp_id)])
                                    if kp_id in self.kp_ids else 0.0, 4),
                    "hash": round(float(hash_scores[self.kp_ids.index(kp_id)])
                                  if kp_id in self.kp_ids else 0.0, 4),
                    "bm25": round(float(bm25_map.get(kp_id, 0.0)), 3),
                    "graph": round(float(graph_scores.get(kp_id, 0.0)), 3),
                },
            })
        return out

    # ---------------------------------------------------------- 错题检索
    def search_questions(self, query: str, top_k: int = 5,
                         kp_ids: list[str] | None = None) -> list[dict]:
        query = normalize(query)
        vec_scores = np.zeros(len(self.q_ids))
        hash_scores = np.zeros(len(self.q_ids))
        has_semantic = False
        if query and self.q_semantic is not None:
            qv = self.semantic.encode_one(query, query=True)
            if qv is not None:
                vec_scores = self.q_semantic @ qv
                has_semantic = True
        if query:
            hash_scores = self.q_matrix @ vectorize(query) if len(self.q_ids) else np.zeros(0)
        if not has_semantic:
            vec_scores = hash_scores
        vec_rank = [self.q_ids[i] for i in np.argsort(-vec_scores)[: max(10, top_k * 4)]]
        hash_rank = [self.q_ids[i] for i in np.argsort(-hash_scores)[: max(10, top_k * 4)]]
        bm25_hits = self.q_bm25.search(tokenize(query), limit=max(10, top_k * 4)) if query else []
        bm25_rank = [q for q, _ in bm25_hits]
        bm25_map = dict(bm25_hits)

        # 图扩展：同一知识点及其前置/后继的错题，按图距离衰减
        graph_scores: dict[str, float] = {}
        if kp_ids:
            related: dict[str, float] = {}
            for kp in kp_ids:
                related[kp] = max(related.get(kp, 0.0), 1.0)
                for anc, info in self.kg.ancestor_paths(kp, max_depth=2).items():
                    related[anc] = max(related.get(anc, 0.0), 0.45 * info["weight"])
                for desc in self.kg.descendants(kp, max_depth=1):
                    related[desc] = max(related.get(desc, 0.0), 0.35)
            for row in self.conn.execute("SELECT id,kp_primary,kp_tags FROM questions"):
                for kp in (row["kp_primary"],):
                    if kp in related:
                        graph_scores[row["id"]] = max(graph_scores.get(row["id"], 0.0), related[kp])
        graph_rank = [q for q, _ in sorted(graph_scores.items(), key=lambda kv: -kv[1])]

        rank_lists = {"vec": vec_rank, "bm25": bm25_rank, "graph": graph_rank}
        weights = {"vec": 1.0, "bm25": 1.0, "graph": 1.0}
        if has_semantic:
            rank_lists["hash"] = hash_rank
            weights["hash"] = 0.6
        fused = _rrf(rank_lists, weights)
        ranked = sorted(fused.items(), key=lambda kv: -kv[1])[:top_k]
        out = []
        for qid, score in ranked:
            row = self.conn.execute(
                "SELECT id,subject,stem,kp_primary,kp_tags,error_type,difficulty FROM questions WHERE id=?",
                (qid,)).fetchone()
            if not row:
                continue
            out.append({
                "id": row["id"],
                "subject": row["subject"],
                "stem": row["stem"],
                "kp_primary": row["kp_primary"],
                "kp_name": self.kg.name(row["kp_primary"]),
                "error_type": row["error_type"],
                "difficulty": row["difficulty"],
                "score": round(float(score), 5),
                "vector_backend": self.vector_backend,
                "parts": {
                    "vector": round(float(vec_scores[self.q_ids.index(qid)])
                                    if qid in self.q_ids else 0.0, 4),
                    "hash": round(float(hash_scores[self.q_ids.index(qid)])
                                  if qid in self.q_ids else 0.0, 4),
                    "bm25": round(float(bm25_map.get(qid, 0.0)), 3),
                    "graph": round(float(graph_scores.get(qid, 0.0)), 3),
                },
            })
        return out

    def similar_kp_questions(self, kp_id: str, limit: int = 5) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id,stem,error_type,difficulty FROM questions WHERE kp_primary=? "
            "ORDER BY difficulty DESC LIMIT ?", (kp_id, limit)).fetchall()
        return [dict(r) for r in rows]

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

