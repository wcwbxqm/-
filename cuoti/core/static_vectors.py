"""中文 fastText 静态词向量，最长词匹配，常见双语术语对齐。"""

import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from .text import normalize

aliases = {
    "minimum spanning tree": "最小生成树",
    "shortest path": "最短路径",
    "depth first search": "深度优先遍历",
    "breadth first search": "广度优先遍历",
    "binary search tree": "二叉搜索树",
    "binary tree": "二叉树",
    "linked list": "链表",
    "deadlock": "死锁",
    "page replacement": "页面置换",
    "virtual memory": "虚拟内存",
    "time complexity": "时间复杂度",
    "operating system": "操作系统",
    "hash table": "哈希表",
    "last in first out": "后进先出 栈",
    "first in first out": "先进先出 队列",
    "queue": "队列",
    "stack": "栈",
    "quadratic function": "二次函数",
    "derivative": "导数",
    "integral": "积分",
    "acceleration": "加速度",
    "momentum": "动量",
    "kinetic energy": "动能",
    "resistance": "电阻",
    "先来先服务的数据结构": "队列",
    "后进来的先出去": "后进先出 栈",
    "互相等待资源": "死锁",
    "访问网页时将域名": "域名系统",
    r"\int": "积分",
    r"\lim": "极限",
    r"\frac": "分式",
    r"\sqrt": "根式",
    r"\sum": "求和",
}


def expand(text):
    text = normalize(text)
    low = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", text.casefold())
    terms = [
        v
        for k, v in aliases.items()
        if (re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", low) if k[0].isascii() else k in low)
    ]
    return text + " " + " ".join(terms) if terms else text


@lru_cache(maxsize=1)
def model():
    p = Path(__file__).parent.parent / "resources" / "zh_vectors.npz"
    if not p.is_file():
        return None
    with np.load(p, allow_pickle=False) as data:
        vectors = data["vectors"].astype(np.float32)
        vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-6)
        return json.loads(data["terms"].item().decode()), vectors


def encode(text):
    data = model()
    v = np.zeros(300, np.float32)
    if not data:
        return v
    vocab, matrix = data
    for word in re.findall(r"[\u4e00-\u9fff]+", text[:3000]):
        i = 0
        while i < len(word):
            for length in range(min(6, len(word) - i), 0, -1):
                part = word[i : i + length]
                if part in vocab:
                    if part not in (
                        "是",
                        "的",
                        "了",
                        "什么",
                        "如下",
                        "求",
                        "这个",
                        "请",
                        "在",
                        "一个",
                        "如何",
                    ):
                        v += matrix[vocab[part]] * min(3, length)
                    i += length
                    break
            else:
                i += 1
    return v / max(float(np.linalg.norm(v)), 1e-6)
