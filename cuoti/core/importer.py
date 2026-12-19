# -*- coding: utf-8 -*-
"""文件导入：从 TXT/MD/DOCX/PDF 提取文字，并拆成多道题。"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

QUESTION_START = re.compile(
    r"^\s*(?:\d{1,3}\s*(?:[.．](?!\d)|[、)])|[一二三四五六七八九十]{1,3}\s*[、.]|第\s*\d{1,3}\s*题)\s*"
)


def extract_text(filename: str, data: bytes) -> str:
    ext = Path(filename or "").suffix.lower()
    if len(data) > 16 * 1024**2:
        raise ValueError("文件超过 16 MB")
    if ext == ".docx":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 1000 or sum(item.file_size for item in entries) > 40 * 1024**2:
                raise ValueError("文档解压后过大，请分批导入")
        from docx import Document

        doc = Document(io.BytesIO(data))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        if len(reader.pages) > 50:
            raise ValueError("PDF 最多 50 页")
        return "\n".join((page.extract_text() or "")[:24000] for page in reader.pages)
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        from . import ocr

        return ocr.analyze(data).get("text") or ""
    if ext not in (".txt", ".md"):
        raise ValueError("文件格式不支持")
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def split_questions(text: str, limit: int = 30) -> list[dict]:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    starts = [
        m.start()
        for m in re.finditer(
            r"(?m)^\s*(?:\d{1,3}\s*(?:[.．](?!\d)|[、)])|[一二三四五六七八九十]{1,3}\s*[、.]|第\s*\d{1,3}\s*题)",
            text,
        )
    ]
    blocks = []
    if len(starts) >= 1:
        for i, pos in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else len(text)
            block = text[pos:end].strip()
            if block:
                blocks.append(block)
    if not blocks and re.search(r"(?m)^\s*[(（]\d+[)）]", text):
        blocks = [text]
    if not blocks:
        blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    out = []
    for block in blocks[:limit]:
        block = QUESTION_START.sub("", block, count=1).strip()
        block = re.sub(r"\n{3,}", "\n\n", block)
        if len(block) < 4:
            continue
        answer = ""
        m = re.search(r"\n\s*(?:答案|答)[：:]\s*(.+)", block, re.S)
        if m:
            answer = m.group(1).strip()
            block = block[: m.start()].strip()
        out.append({"stem": block[:4000], "answer": answer[:2000], "question_type": "错题"})
    return out
