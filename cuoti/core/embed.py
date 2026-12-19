# -*- coding: utf-8 -*-
"""轻量离线向量化。

用 hashing trick（Weinberger et al., 2009）把字符 n-gram 映射到固定维度，
再做 sublinear TF + L2 归一化，等价于一个免训练的稀疏-稠密混合向量。
优点：零依赖、可复现、无冷启动；接口与外部 embedding API 兼容，
后续可平滑替换为 bge-m3 / text-embedding-3 等模型。
"""
from __future__ import annotations

import hashlib
import math

import numpy as np

from .config import EMBED_DIM
from .text import char_ngrams

_MASK = (1 << 61) - 1


def _hash(gram: str) -> int:
    digest = hashlib.md5(gram.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "little") & _MASK


def vectorize(text: str, dim: int = EMBED_DIM, with_bigrams: bool = True) -> np.ndarray:
    """返回 float32、L2 归一化的向量。"""
    grams = char_ngrams(text)
    vec = np.zeros(dim, dtype=np.float32)
    if not grams:
        return vec
    counts: dict[int, float] = {}
    for g in grams:
        idx = _hash(g) % dim
        counts[idx] = counts.get(idx, 0.0) + 1.0
    for idx, c in counts.items():
        vec[idx] = 1.0 + math.log(c)
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    if a is None or b is None or a.size == 0 or b.size == 0:
        return 0.0
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-12:
        return 0.0
    return float(np.dot(a, b) / denom)


def pack(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def unpack(blob: bytes | None, dim: int = EMBED_DIM) -> np.ndarray:
    if not blob:
        return np.zeros(dim, dtype=np.float32)
    return np.frombuffer(blob, dtype=np.float32)
