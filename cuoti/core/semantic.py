# -*- coding: utf-8 -*-
"""可选语义向量后端：BAAI/bge-small-zh-v1.5。

从本机目录加载 BGE。缺失时由检索层选择静态词向量。
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from threading import Lock

import numpy as np

from .config import EMBED_BACKEND, SEMANTIC_MODEL_DIR

_BACKEND = EMBED_BACKEND
MODEL_DIR = Path(os.environ.get("SEMANTIC_MODEL_DIR") or SEMANTIC_MODEL_DIR)


class SemanticEmbedder:
    def __init__(self, model_dir: Path | None = None):
        self.available = False
        self.backend = "hash"
        self.dim = 0
        self._tokenizer = None
        self._model = None
        self._torch = None
        path = Path(model_dir) if model_dir else MODEL_DIR
        if _BACKEND == "hash" or not path.exists():
            return
        if _BACKEND not in ("auto", "bge"):
            return
        try:
            import torch
            from transformers import AutoModel, AutoTokenizer

            tokenizer = AutoTokenizer.from_pretrained(
                str(path), local_files_only=True, trust_remote_code=False
            )
            model = AutoModel.from_pretrained(
                str(path), local_files_only=True, trust_remote_code=False, use_safetensors=True
            ).eval()
            self._tokenizer = tokenizer
            self._model = model
            self._torch = torch
            self.dim = int(model.config.hidden_size)
            self.available = True
            self.backend = "bge-small-zh-v1.5"
        except Exception as exc:  # 依赖缺失/模型损坏时退回词面检索
            print(f"[semantic] 未启用语义模型，使用本地备用检索 {type(exc).__name__}")

    def encode(self, texts: list[str], query: bool = False, batch_size: int = 32) -> np.ndarray | None:
        if not self.available or not texts:
            return None
        torch = self._torch
        rows = []
        for start in range(0, len(texts), batch_size):
            batch_texts = texts[start : start + batch_size]
            if query:
                # BGE v1.5 官方建议短查询使用检索指令。
                batch_texts = ["为这个句子生成表示以用于检索相关文章：" + t for t in batch_texts]
            encoded = self._tokenizer(
                batch_texts, padding=True, truncation=True, max_length=512, return_tensors="pt"
            )
            with torch.no_grad():
                output = self._model(**encoded)
            pooled = output.last_hidden_state[:, 0]
            pooled = torch.nn.functional.normalize(pooled, dim=1)
            rows.append(pooled.cpu().numpy().astype(np.float32))
        if not rows:
            return None
        return np.vstack(rows)

    def encode_one(self, text: str, query: bool = False) -> np.ndarray | None:
        arr = self.encode([text], query=query, batch_size=1)
        return arr[0] if arr is not None and len(arr) else None


_lock = Lock()


@lru_cache(maxsize=1)
def _load():
    return SemanticEmbedder()


def encoder():
    with _lock:
        return _load()
