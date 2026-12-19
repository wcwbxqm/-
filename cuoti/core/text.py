# -*- coding: utf-8 -*-
"""文本处理：归一化、分词、公式片段识别。

中文检索不依赖第三方分词器：采用「单字 + 二元组」混合切分，
对 K12 题干这类短文本召回稳定，且离线可复现。
"""
from __future__ import annotations

import re
import unicodedata

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
ASCII_WORD_RE = re.compile(r"[a-z0-9]+(?:[._][a-z0-9]+)*")
MATH_INLINE_RE = re.compile(r"\$\$?([^$]+)\$\$?")
LATEX_CMD_RE = re.compile(r"\\[a-zA-Z]+")
MATH_LIKE_RE = re.compile(r"[A-Za-z0-9\\{}^_=+\-*/()\[\]<>.,\s]*[\\^_=][A-Za-z0-9\\{}^_=+\-*/()\[\]<>.,\s]*")

FULLWIDTH_MAP = {
    ord("（"): "(", ord("）"): ")", ord("："): ":", ord("，"): ",",
    ord("；"): ";", ord("？"): "?", ord("！"): "!", ord("＋"): "+",
    ord("－"): "-", ord("＝"): "=", ord("×"): "*", ord("÷"): "/",
    ord("　"): " ", ord("［"): "[", ord("］"): "]",
}


def normalize(text: str) -> str:
    if not text:
        return ""
    text = text.replace("²", "^2").replace("³", "^3").replace("¹", "^1")
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(FULLWIDTH_MAP)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def is_cjk(ch: str) -> bool:
    return bool(CJK_RE.match(ch))


def tokenize(text: str) -> list[str]:
    """混合切分：CJK 单字 + 二元组，ASCII 词/数字整体保留。"""
    text = normalize(text).lower()
    tokens: list[str] = []
    cjk_buf: list[str] = []

    def flush_cjk() -> None:
        if not cjk_buf:
            return
        buf = cjk_buf
        if len(buf) == 1:
            tokens.append(buf[0])
        else:
            # 只用二元组/三元组：单字在短题干中噪声过大
            tokens.extend("".join(buf[i:i + 2]) for i in range(len(buf) - 1))
            tokens.extend("".join(buf[i:i + 3]) for i in range(len(buf) - 2))
        cjk_buf.clear()

    for ch in text:
        if is_cjk(ch):
            cjk_buf.append(ch)
        else:
            flush_cjk()
    flush_cjk()
    tokens.extend(ASCII_WORD_RE.findall(text))
    return [t for t in tokens if t.strip()]


def char_ngrams(text: str, ns: tuple[int, ...] = (1, 2, 3)) -> list[str]:
    """字符 n-gram，用于轻量哈希向量与公式近似匹配。"""
    text = normalize(text).lower()
    text = re.sub(r"\s+", "", text)
    grams: list[str] = []
    for n in ns:
        grams.extend(text[i:i + n] for i in range(max(0, len(text) - n + 1)))
    return grams


def extract_math_spans(text: str) -> list[str]:
    """提取题干中的公式片段（$...$ 或含 LaTeX 命令/上下标的片段）。"""
    text = normalize(text)
    spans = [m.group(1).strip() for m in MATH_INLINE_RE.finditer(text)]
    for m in LATEX_CMD_RE.finditer(text):
        start = max(0, m.start() - 24)
        end = min(len(text), m.end() + 48)
        seg = text[start:end].strip(" ，。；,;:：")
        if len(seg) > 1:
            spans.append(seg)
    seen, out = set(), []
    for s in spans:
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out[:8]


def split_stem(text: str) -> tuple[str, list[str]]:
    """把 $...$ 公式抽出，返回（纯文本, 公式列表）。"""
    text = normalize(text)
    formulas = [m.group(1).strip() for m in MATH_INLINE_RE.finditer(text)]
    plain = MATH_INLINE_RE.sub(" [公式] ", text)
    plain = re.sub(r"\s+", " ", plain).strip()
    return plain, formulas


def contains_any(text: str, words: list[str]) -> bool:
    return any(w and w in text for w in words)


def clip(text: str, limit: int = 80) -> str:
    text = normalize(text).replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"

