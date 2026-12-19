"""只读取上传内容，不持久化原件。"""

import io
import threading
import zipfile
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

lock = threading.Lock()


@lru_cache(maxsize=1)
def ocr_engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)


def ocr(image):
    if image.width * image.height > 20000000:
        raise ValueError("图片太大，请裁剪到 2000 万像素以下")
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((2600, 2600))
    with lock:
        lines, _ = ocr_engine()(np.array(image)[:, :, ::-1].copy())
    return "\n".join(row[1] for row in lines or [])


def pdf(data):
    import pypdfium2 as pdfium
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted or len(reader.pages) > 15:
        raise ValueError("请使用未加密、15 页以内的 PDF")
    lines = []
    scans = 0
    for i, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        if len(text) < 6:
            scans += 1
            with lock:
                doc = pdfium.PdfDocument(data)
                try:
                    p = doc[i]
                    image = (
                        p.render(scale=min(2, 2400 / max(p.get_size()))).to_pil().copy()
                    )
                finally:
                    doc.close()
            text = ocr(image) or text
        lines.append(text)
    return "\n".join(lines), f"PDF 文本 · {scans} 页使用 OCR"


def extract(filename, data):
    ext = Path(filename).suffix.lower()
    if not data or len(data) > 12 * 1024 * 1024:
        raise ValueError("请选择 12 MB 以内的非空文件")
    if ext in (".txt", ".md"):
        try:
            return data.decode("utf-8-sig"), "文本"
        except UnicodeDecodeError:
            return data.decode("gb18030"), "GB18030 文本"
    if ext == ".docx":
        from docx import Document
        from docx.text.paragraph import Paragraph

        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(f.file_size for f in z.infolist()) > 40000000:
                raise ValueError("解压后过大，请分开导入")
        doc = Document(io.BytesIO(data))
        lines = []
        for part in doc.iter_inner_content():
            if isinstance(part, Paragraph):
                lines.append(part.text)
            else:
                lines.extend(
                    " ".join(cell.text for cell in row.cells) for row in part.rows
                )
        return "\n".join(lines), "DOCX 正文"
    if ext == ".pdf":
        return pdf(data)
    if ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
        return ocr(Image.open(io.BytesIO(data))), "RapidOCR · CPU"
    raise ValueError("暂不支持该文件，请粘贴题干")
