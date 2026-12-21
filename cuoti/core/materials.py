"""仅在当前档案保存可定位的课件文字，不向模型上传。"""
import base64
import hashlib
import io
import posixpath
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from .bm25 import BM25
from .db import now_str
from .importer import extract_text
from .study import checked, topic
from .text import tokenize

MAX_PAGES = 500
MAX_BYTES = 16 * 1024 * 1024


def decode(payload):
    if not isinstance(payload, str):
        raise ValueError("请选择文件")
    data = base64.b64decode(payload.split(",", 1)[-1], validate=True)
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("单个文件须小于等于 16 MB 且不能为空")
    return data


def read_ppt(data):
    # 采用演示文稿关系表中的播放顺序，不能按 slide 文件名排序。
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries = z.infolist()
        if len(entries) > 6000 or sum(i.file_size for i in entries) > 120 * 1024**2:
            raise ValueError()

        def xml(name):
            if z.getinfo(name).file_size > 4 * 1024**2:
                raise ValueError()
            src = z.read(name)
            if b"<!DOCTYPE" in src or b"<!ENTITY" in src:
                raise ValueError()
            return ET.fromstring(src)

        rels = xml("ppt/_rels/presentation.xml.rels")
        paths = {r.get("Id"): posixpath.normpath(posixpath.join("ppt", r.get("Target", ""))).lstrip("/")
                 for r in rels if r.get("Type", "").endswith("/slide") and r.get("TargetMode") != "External"}
        slides = xml("ppt/presentation.xml").findall("./{*}sldIdLst/{*}sldId")
        if len(slides) > MAX_PAGES:
            raise ValueError()
        seen = set()
        for s in slides:
            path = paths[next(k for a, k in s.attrib.items() if a.endswith("}id"))]
            if not path.startswith("ppt/slides/") or path in seen:
                raise ValueError()
            seen.add(path)
            yield "\n".join("".join(t.text or "" for t in p.findall(".//{*}t"))
                            for p in xml(path).findall(".//{*}p"))


def extract(name, data):
    ext = Path(name).suffix.lower()
    if ext not in (".pptx", ".pdf", ".txt", ".md", ".docx"):
        raise ValueError("支持 PPTX、PDF、DOCX、TXT、MD，旧版 PPT 请先另存为 PPTX")
    unit = "页"
    try:
        if ext == ".pptx":
            pages = read_ppt(data)
        elif ext == ".pdf":
            from pypdf import PdfReader
            pdf = PdfReader(io.BytesIO(data))
            if pdf.is_encrypted or len(pdf.pages) > MAX_PAGES:
                raise ValueError()
            pages = (p.extract_text() or "" for p in pdf.pages)
        else:
            unit = "段"
            pages = [p for p in extract_text(name, data).splitlines() if p.strip()]
        out = []
        size = 0
        for i, value in enumerate(pages, 1):
            text = re.sub(r"[ \t]+", " ", value.replace("\x00", "")).strip()
            size += len(text)
            if i > MAX_PAGES or len(text) > 50000 or size > 900000:
                raise ValueError()
            out.append(text)
    except Exception as exc:
        raise ValueError("解析失败。请检查文件格式、加密状态或拆分到 500 页（段）以内") from exc
    if not any(out):
        raise ValueError("未提取到文字。扫描件请先进行 OCR 识别")
    return unit, out


def catalog(conn, subject):
    return [dict(r) for r in conn.execute("""
        SELECT d.id,d.name,d.unit,d.total,d.created,count(p.seq) AS indexed
        FROM course_docs d LEFT JOIN course_pages p ON p.doc_id=d.id
        WHERE d.subject=? GROUP BY d.id ORDER BY d.id DESC""", (subject,))]


def upload(conn, subject, body):
    name = checked(body["name"], 200, True).replace("\\", "/").split("/")[-1]
    data = decode(body["data"])
    digest = hashlib.sha256(data).hexdigest()
    prev = conn.execute("SELECT id FROM course_docs WHERE subject=? AND digest=?", (subject,digest)).fetchone()
    if prev:
        return {"id": prev[0], "duplicate": True}
    unit, pages = extract(name, data)
    did = conn.execute("INSERT INTO course_docs(subject,name,digest,unit,total,created) VALUES(?,?,?,?,?,?)",
                       (subject, name, digest, unit, len(pages), now_str())).lastrowid
    conn.executemany("INSERT INTO course_pages VALUES(?,?,?)",
                     ((did, n, v) for n, v in enumerate(pages, 1) if v))
    return {"id": did, "indexed": sum(bool(v) for v in pages)}


def remove(conn, subject, did):
    if not conn.execute("DELETE FROM course_docs WHERE subject=? AND id=?", (subject, int(did))).rowcount:
        raise ValueError("当前科目没有此资料")
    return {"ok": True}


def search(conn, kg, subject, query="", kid="", doc_id=0, seq=0):
    terms = set()
    query = checked(query, 200)
    if kid:
        n = topic(kg, subject, kid)
        terms.add(n["name"].casefold())
        terms.update(s.casefold() for s in (n["aliases"] or "").split() if len(s) >= 2)
    if query:
        terms.add(query.casefold())
    terms.discard("")
    sql = """SELECT p.doc_id,d.name,d.unit,p.seq,p.content FROM course_pages p
             JOIN course_docs d ON d.id=p.doc_id WHERE d.subject=?"""
    args = [subject]
    if doc_id:
        sql += " AND d.id=?"
        args.append(int(doc_id))
    if seq:
        sql += " AND p.seq=?"
        args.append(int(seq))
    rows = conn.execute(sql + " ORDER BY d.id DESC,p.seq", args)
    matches = []
    bm = BM25()
    for row in rows:
        text = row["content"]
        if seq:
            return {"pages": [dict(row)]}
        # 检索结果必须能在原文中找到关键词或别名，避免无关页面充当出处。
        folded = text.casefold()
        hits = [w for w in terms if w in folded]
        if terms and not hits:
            continue
        word = max(hits, key=lambda w: (len(w), -folded.index(w))) if hits else ""
        at = max(0, folded.find(word) - 42)
        snippet = ("…" if at else "") + text[at:at + 154] + ("…" if len(text) > at + 154 else "")
        key = len(matches)
        if terms:
            bm.add(key, tokenize(text[:4500]))
        matches.append({"doc_id": row["doc_id"], "name": row["name"], "seq": row["seq"],
                        "unit": row["unit"], "snippet": snippet, "hit": word})
    if terms:
        rank = dict(bm.search(tokenize(" ".join(sorted(terms))), limit=len(matches)))
        matches = [m for _, m in sorted(enumerate(matches), key=lambda pair: -rank.get(pair[0], 0))]
    return {"pages": matches[:20] if terms else matches, "count": len(matches)}
