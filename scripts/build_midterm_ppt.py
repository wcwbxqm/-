# -*- coding: utf-8 -*-
"""中期汇报 PPT v3：极简功能演示，去掉一切角落短句与标题修饰。"""
from __future__ import annotations

import sys
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Cm, Pt

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"
OUT = ROOT.parent / "错题溯源-中期汇报.pptx"

W, H = 33.8667, 19.05
BG = RGBColor(0xF7, 0xF7, 0xF8)
NAVY = RGBColor(0x0D, 0x1B, 0x2A)
MUTED = RGBColor(0x64, 0x74, 0x8B)
GOLD = RGBColor(0xC9, 0xA6, 0x6B)
LINE = RGBColor(0xDC, 0xE0, 0xE6)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "Noto Sans SC"

prs = Presentation()
prs.slide_width = Cm(W)
prs.slide_height = Cm(H)
BLANK = prs.slide_layouts[6]


def set_run(run, size, color, bold=False):
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    latin = rPr.find(qn("a:latin"))
    if latin is not None:
        ea = rPr.find(qn("a:ea"))
        if ea is None:
            ea = etree.SubElement(rPr, qn("a:ea"))
            latin.addnext(ea)
        ea.set("typeface", FONT)


def bg(slide):
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Cm(W), Cm(H))
    sh.fill.solid()
    sh.fill.fore_color.rgb = BG
    sh.line.fill.background()
    sh.shadow.inherit = False


def rect(slide, x, y, w, h, fill=WHITE, line=LINE, line_w=0.75):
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
    return sh


def text(slide, content, x, y, w, h, size=14, color=NAVY, bold=False,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.1):
    box = slide.shapes.add_textbox(Cm(x), Cm(y), Cm(w), Cm(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    for i, ln in enumerate(str(content).split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        r = p.add_run()
        r.text = ln
        set_run(r, size, color, bold)
    return box


def title(slide, content):
    text(slide, content, 2.8, 2.5, 28.2, 1.5, 30, NAVY, True)
    # 细分隔线，仅作为版式分隔，不承载文字
    sh = slide.shapes.add_connector(1, Cm(2.8), Cm(4.35), Cm(31.0), Cm(4.35))
    sh.line.color.rgb = LINE
    sh.line.width = Pt(1.0)


def shot(slide, name):
    x, y, w = 3.0, 5.0, 27.6
    h = w / (1902 / 932)
    rect(slide, x - 0.05, y - 0.05, w + 0.1, h + 0.1, None, LINE, 1.0)
    slide.shapes.add_picture(str(ASSETS / name), Cm(x), Cm(y), Cm(w), Cm(h))


def note(slide, content):
    slide.notes_slide.notes_text_frame.text = content


# ============================================================ 1 封面
s = prs.slides.add_slide(BLANK)
bg(s)
rect(s, 0, 0, 0.5, H, NAVY, None)
text(s, "错题溯源", 2.8, 6.3, 28.9, 3.3, 60, NAVY, True)
text(s, "中期汇报", 2.8, 10.2, 12, 1.2, 20, GOLD, True)
line = s.shapes.add_connector(1, Cm(2.8), Cm(5.3), Cm(6.3), Cm(5.3))
line.line.color.rgb = GOLD
line.line.width = Pt(3.0)
text(s, "汇报人：刘慧剑  刘凯琛  李林肖", 2.8, 15.1, 16, 1.0, 14, MUTED)
text(s, "2026 年 11 月", 19.5, 15.1, 11.5, 1.0, 14, MUTED, align=PP_ALIGN.RIGHT)
note(s, "封面：项目中期汇报。")

# ============================================================ 2 拍照录入
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "拍照录入 · OCR")
shot(s, "ui_capture_wide.png")
note(s, "演示图片进入系统后的识别与结构化。先选科目，理解阶段按科目过滤；新科目不回退到数学或物理；没有匹配时自动检索知识库。支持拍照、手动粘贴、文件导入多题；题目可为错题、普通题或例题。技术：拉普拉斯方差质检、RapidOCR 本地识别、PaddleOCR/LaTeX-OCR 适配、LLM JSON Schema、离线规则兜底。")

# ============================================================ 3 错题溯源
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "错题溯源 · 知识图谱")
shot(s, "ui_trace_wide.png")
note(s, "演示 Q001 的补漏链。技术：69 节点/98 边图谱、noisy-AND 打分、BKT 证据回写、两阶段补漏链。")

# ============================================================ 4 每日复习
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "每日复习 · FSRS")
shot(s, "ui_review_wide.png")
note(s, "演示数学 4 个、物理 4 个复习任务与完成回写；错题不足时先检索网络原题，再按知识图谱生成；新科目联网补充知识库。技术：FSRS-4.5、BKT、前置门控 60%、分科缓存（日期|科目）。")

# ============================================================ 5 知识图谱
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "知识图谱 · 三路检索")
shot(s, "ui_graph_wide.png")
note(s, "演示图谱与检索。技术：向量、BM25、图扩展，RRF；修复重复计分后 Recall@1 从 26.7% 提升到 71.9%。")

# ============================================================ 6 实验结果
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "评测结果")
metrics = [
    ("溯源 Top-1", "60.0%"),
    ("溯源 Top-3", "96.3%"),
    ("检索 Recall@5", "93.8%"),
    ("分科计划", "4 / 4"),
]
for i, (label, value) in enumerate(metrics):
    x = 2.8 + i * 7.4
    text(s, value, x, 6.4, 6.4, 1.8, 46, NAVY, True)
    text(s, label, x, 8.6, 6.4, 0.8, 13, MUTED)
note(s, "溯源与检索为离线合成评测；每日计划为数学/物理各 4 个任务的实际功能。")

# ============================================================ 7 结束
s = prs.slides.add_slide(BLANK)
bg(s)
rect(s, 0, 0, 12.7, H, NAVY, None)
text(s, "谢谢", 1.8, 7.1, 9.9, 2.1, 40, WHITE, True)
text(s, "Q & A", 14.5, 7.2, 16.6, 2.0, 40, NAVY, True)
line = s.shapes.add_connector(1, Cm(1.8), Cm(6.3), Cm(3.9), Cm(6.3))
line.line.color.rgb = GOLD
line.line.width = Pt(3.0)
note(s, "结束。")

prs.core_properties.title = "错题溯源 · 中期汇报"
prs.core_properties.author = "刘慧剑 刘凯琛 李林肖"
prs.core_properties.comments = "中期检查汇报（功能演示版）"
prs.save(str(OUT))
print("saved", OUT)





