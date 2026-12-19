# -*- coding: utf-8 -*-
"""BM25 关键词检索（Robertson & Zaragoza, 2009）。"""
from __future__ import annotations

import math
from collections import Counter


class BM25:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.docs: dict[str, Counter] = {}
        self.lengths: dict[str, int] = {}
        self.df: Counter = Counter()
        self.avgdl = 1.0
        self._dirty = True

    def add(self, doc_id: str, tokens: list[str]) -> None:
        tf = Counter(tokens)
        self.docs[doc_id] = tf
        self.lengths[doc_id] = max(1, len(tokens))
        for term in tf:
            self.df[term] += 1
        self._dirty = True

    def _finalize(self) -> None:
        if self.docs:
            self.avgdl = sum(self.lengths.values()) / len(self.lengths)
        self._dirty = False

    def idf(self, term: str) -> float:
        n = len(self.docs)
        df = self.df.get(term, 0)
        return math.log(1.0 + (n - df + 0.5) / (df + 0.5))

    def search(self, query_tokens: list[str], limit: int = 10) -> list[tuple[str, float]]:
        if self._dirty:
            self._finalize()
        scores: dict[str, float] = {}
        for term in set(query_tokens):
            if term not in self.df:
                continue
            idf = self.idf(term)
            for doc_id, tf in self.docs.items():
                f = tf.get(term)
                if not f:
                    continue
                dl = self.lengths[doc_id]
                denom = f + self.k1 * (1 - self.b + self.b * dl / max(self.avgdl, 1e-9))
                scores[doc_id] = scores.get(doc_id, 0.0) + idf * (f * (self.k1 + 1)) / denom
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        return ranked[:limit]
