# -*- coding: utf-8 -*-
"""知识图谱：前置依赖 DAG 上的路径与拓扑计算。"""

from __future__ import annotations

import sqlite3
from collections import defaultdict, deque

from .db import all_kps


class KnowledgeGraph:
    def __init__(self, nodes: list[dict], edges: list[tuple[str, str, float]]):
        self.nodes: dict[str, dict] = {n["id"]: n for n in nodes}
        self.parents: dict[str, list[tuple[str, float]]] = defaultdict(list)
        self.children: dict[str, list[tuple[str, float]]] = defaultdict(list)
        for src, dst, w in edges:
            if (
                src in self.nodes
                and dst in self.nodes
                and self.nodes[src]["subject"] == self.nodes[dst]["subject"]
            ):
                self.parents[dst].append((src, float(w)))
                self.children[src].append((dst, float(w)))
        self._topo: list[str] | None = None

    # ---------------------------------------------------------- 构建
    @classmethod
    def load(cls, conn: sqlite3.Connection) -> "KnowledgeGraph":
        nodes = all_kps(conn)
        edges = [
            (r["src"], r["dst"], r["weight"]) for r in conn.execute("SELECT src,dst,weight FROM kp_edges")
        ]
        return cls(nodes, edges)

    # ---------------------------------------------------------- 基础
    def name(self, kp_id: str) -> str:
        node = self.nodes.get(kp_id)
        return node["name"] if node else kp_id

    def has(self, kp_id: str) -> bool:
        return kp_id in self.nodes

    def node(self, kp_id: str) -> dict:
        return self.nodes.get(kp_id, {"id": kp_id, "name": kp_id, "subject": "", "stage": "", "chapter": ""})

    def topo_order(self) -> list[str]:
        if self._topo is not None:
            return self._topo
        indeg = {nid: len(self.parents.get(nid, [])) for nid in self.nodes}
        queue = deque(nid for nid, d in indeg.items() if d == 0)
        order: list[str] = []
        while queue:
            cur = queue.popleft()
            order.append(cur)
            for child, _ in self.children.get(cur, []):
                indeg[child] -= 1
                if indeg[child] == 0:
                    queue.append(child)
        self._topo = order
        return order

    def is_dag(self) -> bool:
        return len(self.topo_order()) == len(self.nodes)

    # ---------------------------------------------------------- 祖先路径
    def ancestor_paths(self, kp_id: str, max_depth: int = 4) -> dict[str, dict]:
        """返回 {祖先: {weight, path, depth}}，path 为 [kp_id, ..., 祖先]。

        这里求的是「路径依赖强度乘积最大」的祖先路径，而不是第一次 DFS 碰到的路径。
        旧实现对同一条边做过早剪枝，可能在有多条先修路径时返回较弱的那条；
        现在允许在发现更高权重路径时重新松弛。
        """
        results: dict[str, dict] = {}
        if kp_id not in self.nodes:
            return results
        stack: list[tuple[str, list[str], float, int]] = [(kp_id, [kp_id], 1.0, 0)]
        while stack:
            cur, path, weight, depth = stack.pop()
            if depth >= max_depth:
                continue
            for parent, w in self.parents.get(cur, []):
                if parent in path:
                    continue
                new_weight = weight * float(w)
                new_path = path + [parent]
                prev = results.get(parent)
                if prev is None or new_weight > prev["weight"] + 1e-12:
                    results[parent] = {"weight": new_weight, "path": new_path, "depth": depth + 1}
                    stack.append((parent, new_path, new_weight, depth + 1))
        return results

    def ancestors(self, kp_id: str, max_depth: int = 4) -> list[str]:
        return list(self.ancestor_paths(kp_id, max_depth).keys())

    def descendants(self, kp_id: str, max_depth: int = 4) -> list[str]:
        out: list[str] = []
        stack = [(kp_id, 0)]
        seen = {kp_id}
        while stack:
            cur, depth = stack.pop()
            if depth >= max_depth:
                continue
            for child, _ in self.children.get(cur, []):
                if child not in seen:
                    seen.add(child)
                    out.append(child)
                    stack.append((child, depth + 1))
        return out

    def path_between(self, src: str, dst: str) -> list[str] | None:
        """src 是 dst 的祖先时，返回 src->dst 的路径。"""
        if src not in self.nodes or dst not in self.nodes:
            return None
        queue: list[tuple[str, list[str]]] = [(src, [src])]
        seen = {src}
        while queue:
            cur, path = queue.pop(0)
            if cur == dst:
                return path
            for child, _ in self.children.get(cur, []):
                if child not in seen:
                    seen.add(child)
                    queue.append((child, path + [child]))
        return None

    def direct_prereqs(self, kp_id: str) -> list[tuple[str, float]]:
        return list(self.parents.get(kp_id, []))

    def edge_weight(self, src: str, dst: str) -> float:
        for d, w in self.children.get(src, []):
            if d == dst:
                return w
        return 0.0

    def stats(self) -> dict:
        return {
            "nodes": len(self.nodes),
            "edges": sum(len(v) for v in self.children.values()),
            "subjects": sorted({n["subject"] for n in self.nodes.values()}),
            "max_depth": self.max_depth(),
        }

    def max_depth(self) -> int:
        depth: dict[str, int] = {}
        for nid in self.topo_order():
            depth[nid] = 1 + max((depth.get(p, 0) for p, _ in self.parents.get(nid, [])), default=0)
        return max(depth.values(), default=0)
