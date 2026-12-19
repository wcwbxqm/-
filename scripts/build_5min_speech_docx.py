# -*- coding: utf-8 -*-
"""Build the speech Word document from markdown."""
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs" / "5分钟结题报告发言稿.md"
OUT = ROOT / "docs" / "5分钟结题报告发言稿.docx"

doc = Document()
style = doc.styles["Normal"]
style.font.name = "Noto Sans SC"
style.font.size = Pt(11)
style._element.rPr.rFonts.set(qn("w:eastAsia"), "Noto Sans SC")
for sec in doc.sections:
    sec.top_margin = sec.bottom_margin = Pt(54)
    sec.left_margin = sec.right_margin = Pt(64)

for raw in SRC.read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line:
        doc.add_paragraph("")
        continue
    if line.startswith("# "):
        p = doc.add_paragraph()
        r = p.add_run(line[2:])
        r.bold = True
        r.font.size = Pt(20)
        r.font.color.rgb = RGBColor(0x0D, 0x1B, 0x2A)
        p.space_after = Pt(12)
    elif line.startswith("## "):
        p = doc.add_paragraph()
        r = p.add_run(line[3:])
        r.bold = True
        r.font.size = Pt(14)
        r.font.color.rgb = RGBColor(0x0D, 0x1B, 0x2A)
        p.space_before = Pt(14)
        p.space_after = Pt(6)
    elif line.startswith("> "):
        p = doc.add_paragraph()
        r = p.add_run(line[2:])
        r.italic = True
        r.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
        p.paragraph_format.left_indent = Pt(18)
    elif line.startswith("- "):
        p = doc.add_paragraph(style="List Bullet")
        p.add_run(line[2:])
    elif line[:3] in ("1. ", "2. ", "3. "):
        p = doc.add_paragraph(style="List Number")
        p.add_run(line[3:])
    else:
        p = doc.add_paragraph(line)
        p.paragraph_format.line_spacing = 1.4

doc.save(OUT)
print(OUT)

