# -*- coding: utf-8 -*-
"""答辩附录：核心代码、文献对应、实现边界。"""
from __future__ import annotations

from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Cm, Pt

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT.parent / "错题溯源-中期汇报.pptx"
OUT = ROOT.parent / "错题溯源-中期汇报-答辩版.pptx"

NAVY = RGBColor(0x0D, 0x1B, 0x2A)
BODY = RGBColor(0x46, 0x56, 0x67)
MUTED = RGBColor(0x64, 0x74, 0x8B)
GOLD = RGBColor(0xC9, 0xA6, 0x6B)
LINE = RGBColor(0xDC, 0xE0, 0xE6)
SOFT = RGBColor(0xF2, 0xF5, 0xFA)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "Noto Sans SC"
MONO = "Consolas"

prs = Presentation(str(MAIN))
BLANK = prs.slide_layouts[6]


def set_run(run, size, color, bold=False, font=FONT):
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    latin = rPr.find(qn("a:latin"))
    if latin is not None:
        latin.set("typeface", font)
        ea = rPr.find(qn("a:ea"))
        if ea is None:
            ea = etree.SubElement(rPr, qn("a:ea"))
            latin.addnext(ea)
        ea.set("typeface", FONT)


def bg(slide):
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Cm(33.8667), Cm(19.05))
    sh.fill.solid()
    sh.fill.fore_color.rgb = RGBColor(0xF7, 0xF7, 0xF8)
    sh.line.fill.background()
    sh.shadow.inherit = False


def rect(slide, x, y, w, h, fill=WHITE, line=None, line_w=0.75):
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Cm(x), Cm(y), Cm(w), Cm(h))
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(line_w)
    sh.shadow.inherit = False


def line(slide, x1, y1, x2, y2, color=LINE, width=0.75):
    sh = slide.shapes.add_connector(1, Cm(x1), Cm(y1), Cm(x2), Cm(y2))
    sh.line.color.rgb = color
    sh.line.width = Pt(width)


def text(slide, content, x, y, w, h, size=11, color=BODY, bold=False,
         align=PP_ALIGN.LEFT, font=FONT, spacing=1.15):
    box = slide.shapes.add_textbox(Cm(x), Cm(y), Cm(w), Cm(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.TOP
    for i, ln in enumerate(str(content).split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        r = p.add_run()
        r.text = ln
        set_run(r, size, color, bold, font)


def title(slide, content):
    text(slide, content, 2.8, 1.8, 28.2, 1.3, 26, NAVY, True)
    line(slide, 2.8, 3.8, 31.0, 3.8, LINE, 1.0)


def note(slide, content):
    slide.notes_slide.notes_text_frame.text = content


# ============================================================ 附录 A 核心代码
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "附录 A｜核心代码")
cards = [
    ("noisy-AND 根因打分", "cuoti/core/trace.py:90",
     "deficit = 1.0 - mastery\n"
     "score = (deficit ** 0.8)\n"
     "      * (path_weight ** 0.8)\n"
     "      * (depth_lambda ** depth)\n"
     "      * self_discount\n"
     "      * (1 + 0.18 * min(errors, 4))",
     ""),
    ("RRF 三路融合", "cuoti/core/retrieve.py:22",
     "for name, ranked in rank_lists.items():\n"
     "    w = weights.get(name, 1.0)\n"
     "    for rank, doc_id in enumerate(ranked, 1):\n"
     "        fused[doc_id] += w / (k + rank)",
     ""),
    ("FSRS-4.5 可提取性", "cuoti/core/scheduler.py:41",
     "def fsrs_retrievability(elapsed, stability):\n"
     "    s = max(stability, 0.1)\n"
     "    return (1 + 19 / 81 * elapsed / s) ** -0.5",
     "Ye (2024), FSRS-4.5"),
    ("BKT 掌握度更新", "cuoti/core/scheduler.py:28",
     "num = p * (1 - slip)\n"
     "den = num + (1 - p) * guess\n"
     "p_obs = num / den\n"
     "p_new = p_obs + (1 - p_obs) * learn",
     ""),
]
for i, (name, path, code, ref) in enumerate(cards):
    x = 2.8 if i % 2 == 0 else 17.1
    y = 4.9 if i < 2 else 11.1
    rect(s, x, y, 13.9, 5.7, WHITE, LINE)
    rect(s, x, y, 13.9, 0.08, GOLD, None)
    text(s, name, x + 0.42, y + 0.28, 12.8, 0.55, 13.5, NAVY, True)
    text(s, path, x + 0.42, y + 0.86, 12.8, 0.45, 9.5, MUTED, False, font=MONO)
    text(s, code, x + 0.42, y + 1.38, 13.0, 3.0, 10.0, BODY, False, font=MONO, spacing=1.18)
    if ref:
        text(s, ref, x + 0.42, y + 4.85, 12.9, 0.5, 9.5, MUTED)
note(s, "代码均为当前仓库实际实现，行号对应中期版本；公式与参数来源见附录 B。")

# ============================================================ 附录 B 文献与实现
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "附录 B｜文献与实现")
cols = [(2.8, 9.3), (12.3, 2.4), (14.9, 7.8), (22.9, 8.1)]
header = ["文献", "年份", "代码位置", "用途 / 状态"]
rect(s, 2.8, 4.9, 28.2, 0.9, NAVY, None)
for (x, w), h in zip(cols, header):
    text(s, h, x + 0.15, 5.1, w - 0.2, 0.6, 10.5, WHITE, True)

rows = [
    ("FSRS-4.5", "2024", "scheduler.py:41", "记忆可提取性与复习间隔"),
    ("LightRAG", "2024", "retrieve.py 架构参考", "未直接调用"),
    ("GraphRAG", "2024", "图扩展参考", "未直接调用"),
    ("TrOCR", "2023", "capture adapter", "未接真实权重"),
    ("Nougat", "2024", "capture adapter", "未接真实权重"),
    ("MathVista", "2024", "评测设计参考", "未直接使用"),
    ("MathDial", "2023", "教学对话背景", "未直接使用"),
]
for i, row in enumerate(rows):
    y = 5.8 + i * 1.5
    if i % 2 == 0:
        rect(s, 2.8, y, 28.2, 1.5, SOFT, None)
    for j, (x, w) in enumerate(cols):
        text(s, row[j], x + 0.15, y + 0.18, w - 0.25, 0.95, 9.8 if j == 0 else 10.2,
             NAVY if j == 0 else BODY, j == 0)
    line(s, 2.8, y + 1.5, 31.0, y + 1.5, LINE, 0.5)
text(s, "完整参考文献与参数说明见中期报告第 3、5 章。", 2.8, 16.8, 28.2, 0.6, 10, MUTED)
note(s, "只列与代码直接对应的文献；LightRAG、GraphRAG、TrOCR、Nougat 明确标为参考或未接权重。")

# ============================================================ 附录 C 实现边界
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "附录 C｜实现边界")
cols = [(2.8, 13.6), (17.4, 13.6)]
header = ["已实现", "适配 / 演示"]
rect(s, 2.8, 4.9, 28.2, 0.9, NAVY, None)
for (x, w), h in zip(cols, header):
    text(s, h, x + 0.2, 5.1, w - 0.3, 0.6, 11, WHITE, True)

rows = [
    ("三路检索与 RRF 融合", "PaddleOCR 适配"),
    ("BKT 与 FSRS-4.5", "LLM JSON 输出"),
    ("noisy-AND 补漏链", "演示图片内嵌识别结果"),
    ("69 节点 / 98 边图谱", "单用户本地 SQLite"),
    ("数学/物理各 4 题计划", "固定随机种子评测"),
]
for i, row in enumerate(rows):
    y = 5.8 + i * 2.1
    if i % 2 == 0:
        rect(s, 2.8, y, 28.2, 2.1, SOFT, None)
    for j, (x, w) in enumerate(cols):
        text(s, row[j], x + 0.2, y + 0.55, w - 0.35, 1.0, 12,
             NAVY if j == 0 else BODY, j == 0)
    line(s, 2.8, y + 2.1, 31.0, y + 2.1, LINE, 0.5)
text(s, "完整说明见中期报告第 7 章；表中“适配 / 演示”不计为已实现。",
     2.8, 16.9, 28.2, 0.6, 10.5, MUTED)
note(s, "只列已实现与适配演示；不把适配说成已实现。")

prs.save(str(OUT))
print("saved", OUT)
