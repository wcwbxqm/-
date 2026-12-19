# -*- coding: utf-8 -*-
"""5 分钟结题报告：8 页，突出痛点、技术、Demo 与挑战。"""
from __future__ import annotations

from pathlib import Path

from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Cm, Pt

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets" / "acceptance"
OUT = ROOT.parent / "错题溯源-5分钟结题报告.pptx"

W, H = 33.8667, 19.05
BG = RGBColor(0xF7, 0xF7, 0xF8)
NAVY = RGBColor(0x0D, 0x1B, 0x2A)
BODY = RGBColor(0x3E, 0x4C, 0x5C)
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
    sh.fill.solid(); sh.fill.fore_color.rgb = BG
    sh.line.fill.background(); sh.shadow.inherit = False


def rect(slide, x, y, w, h, fill=WHITE, line=LINE):
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Cm(x), Cm(y), Cm(w), Cm(h))
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid(); sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line; sh.line.width = Pt(0.75)
    sh.shadow.inherit = False
    return sh


def text(slide, content, x, y, w, h, size=13, color=BODY, bold=False,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.12):
    box = slide.shapes.add_textbox(Cm(x), Cm(y), Cm(w), Cm(h))
    tf = box.text_frame; tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    for i, ln in enumerate(str(content).split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align; p.line_spacing = spacing
        r = p.add_run(); r.text = ln; set_run(r, size, color, bold)
    return box


def title(slide, content):
    text(slide, content, 2.8, 1.7, 28.2, 1.2, 27, NAVY, True)
    sh = slide.shapes.add_connector(1, Cm(2.8), Cm(3.65), Cm(31.0), Cm(3.65))
    sh.line.color.rgb = LINE; sh.line.width = Pt(1.0)


def fit_picture(slide, path, x, y, w, h, margin=0.0):
    iw, ih = Image.open(path).size
    aw, ah = max(0.1, w - margin * 2), max(0.1, h - margin * 2)
    scale = min(aw / iw, ah / ih)
    nw, nh = iw * scale, ih * scale
    px = x + margin + (aw - nw) / 2
    py = y + margin + (ah - nh) / 2
    return slide.shapes.add_picture(str(path), Cm(px), Cm(py), Cm(nw), Cm(nh))


def image_card(slide, name, x, y, w, h, label, sub=""):
    rect(slide, x, y, w, h, WHITE, LINE)
    fit_picture(slide, ASSETS / name, x, y, w, h - 1.05, 0.18)
    text(slide, label, x + 0.3, y + h - 0.9, w - 0.6, 0.38, 11.2, NAVY, True)
    if sub:
        text(slide, sub, x + 0.3, y + h - 0.5, w - 0.6, 0.3, 9.3, MUTED)


def card(slide, x, y, w, h, heading, body, num=""):
    rect(slide, x, y, w, h, WHITE, LINE)
    if num:
        text(slide, num, x + 0.35, y + 0.35, 1.2, 0.5, 11, GOLD, True)
    text(slide, heading, x + 0.4, y + 0.85, w - 0.8, 0.55, 14, NAVY, True)
    text(slide, body, x + 0.4, y + 1.65, w - 0.8, h - 1.9, 10.8, BODY, spacing=1.4)


# ============================================================ 1 封面
s = prs.slides.add_slide(BLANK); bg(s)
rect(s, 0, 0, 0.45, H, NAVY, None)
text(s, "错题溯源", 2.8, 5.7, 28, 3.0, 58, NAVY, True)
text(s, "5 分钟结题报告", 2.8, 9.3, 18, 1.2, 23, GOLD, True)
line = s.shapes.add_connector(1, Cm(2.8), Cm(5.0), Cm(7.0), Cm(5.0))
line.line.color.rgb = GOLD; line.line.width = Pt(3.0)
text(s, "从错题记录，到先修定位与复习决策", 2.8, 11.4, 28, 0.9, 14, BODY)
text(s, "AI 智能应用实践 · 课程结题", 2.8, 15.7, 16, 0.8, 12.5, MUTED)
text(s, "2026 年 12 月", 21.5, 15.7, 9.3, 0.8, 12.5, MUTED, align=PP_ALIGN.RIGHT)

# ============================================================ 2 痛点
s = prs.slides.add_slide(BLANK); bg(s)
title(s, "问题：错题本只记录，不回答下一步")
cards = [
    ("01", "不知道为什么错", "只保存题干和答案，\n没有关联知识点与错误链。"),
    ("02", "不知道先补什么", "错题往往卡在先修概念，\n不是当前知识点本身。"),
    ("03", "不知道何时复习", "凭感觉翻看，\n没有掌握度与间隔安排。"),
]
for i, (num, head, body) in enumerate(cards):
    card(s, 2.8 + i * 9.4, 5.2, 8.8, 5.2, head, body, num)
text(s, "目标：把 录入 → 识别 → 溯源 → 排期 → 复习 做成一条可演示的流程。", 2.8, 11.0, 28.2, 0.8, 15, NAVY, True)
text(s, "当前范围：170 道题 · 119 个知识点 · 160 条先修边；其中计算机408 132 道题、50 个知识点。",
     2.8, 12.5, 28.2, 0.8, 11.5, MUTED)
text(s, "以大学计算机408为主，保留数学、物理基础题。", 2.8, 13.5, 28.2, 0.7, 11.5, MUTED)

# ============================================================ 3 方案与架构
s = prs.slides.add_slide(BLANK); bg(s)
title(s, "解决方案：一条可解释的复习链路")
steps = [
    ("录入", "图片 / 文件 / 手动"),
    ("识别", "RapidOCR + 结构化"),
    ("召回", "三路检索 + 科目过滤"),
    ("溯源", "先修图 + noisy-AND"),
    ("排期", "FSRS + BKT + 门控"),
    ("复习", "题目 / 答案 / 回写"),
]
for i, (head, sub) in enumerate(steps):
    x = 2.8 + i * 5.05
    rect(s, x, 6.2, 4.1, 3.0, WHITE, LINE)
    text(s, head, x + 0.2, 6.65, 3.7, 0.6, 13.5, NAVY, True, align=PP_ALIGN.CENTER)
    text(s, sub, x + 0.15, 7.55, 3.8, 0.9, 9.2, MUTED, align=PP_ALIGN.CENTER)
    if i < len(steps) - 1:
        ar = s.shapes.add_connector(1, Cm(x + 4.15), Cm(7.7), Cm(x + 5.0), Cm(7.7))
        ar.line.color.rgb = GOLD; ar.line.width = Pt(1.3)
text(s, "输入：一道题；输出：可解释的薄弱链 + 明天要做的具体题目。", 2.8, 10.8, 28.2, 0.8, 14, NAVY, True)
text(s, "主应用在本地运行；核心检索、溯源和状态更新不依赖外部模型；无模型时走规则降级。",
     2.8, 12.0, 28.2, 0.8, 11.5, MUTED)

# ============================================================ 4 核心技术
s = prs.slides.add_slide(BLANK); bg(s)
title(s, "核心技术：不是只调一个大模型接口")
techs = [
    ("本地 OCR", "RapidOCR / PP-OCR ONNX\nCPU 识别，结果可人工改\n不把图片交给视觉模型", "识别"),
    ("图增强检索", "BGE + 字符 n-gram 双路（无模型时纯哈希）\n+ BM25 + 知识图谱扩展 + RRF 融合\n先按科目过滤，避免跨科", "召回"),
    ("溯源与排期", "连续掌握度上的 noisy-AND\n两阶段补漏链\nFSRS + BKT + 前置门控", "决策"),
]
for i, (head, body, tag) in enumerate(techs):
    x = 2.8 + i * 9.4
    rect(s, x, 5.1, 8.8, 6.2, WHITE, LINE)
    text(s, tag, x + 0.4, 5.55, 2.0, 0.45, 10, GOLD, True)
    text(s, head, x + 0.4, 6.15, 7.9, 0.65, 15, NAVY, True)
    text(s, body, x + 0.4, 7.05, 7.9, 3.4, 11, BODY, spacing=1.5)
text(s, "大模型只做解析、生成题和新知识点抽取；核心状态机在本地完成。", 2.8, 12.3, 28.2, 0.8, 13, NAVY, True)

# ============================================================ 5 Demo 1
s = prs.slides.add_slide(BLANK); bg(s)
title(s, "Demo 1：408 题库与题目识别")
image_card(s, "ui_questions_cs.png", 2.8, 4.5, 14.1, 8.9, "408 题库：132 道，四门课程", "数据结构 / 组成原理 / 操作系统 / 计算机网络")
image_card(s, "ui_capture_cs.png", 17.0, 4.5, 14.1, 8.9, "录入：先选 408，再识别", "知识点候选、错因、答案都可人工校正")
text(s, "题目多、范围广，但入口仍然是：先选科目 → 识别 → 修改 → 保存。",
     2.8, 14.3, 28.2, 0.8, 11.5, MUTED)

# ============================================================ 6 Demo 2
s = prs.slides.add_slide(BLANK); bg(s)
title(s, "Demo 2：408 知识图谱与复习计划")
image_card(s, "ui_graph_cs.png", 2.8, 4.5, 14.1, 8.9, "408 图谱：50 个知识点、62 条边", "数据结构 / 组成原理 / 操作系统 / 计算机网络")
image_card(s, "ui_review_cs.png", 17.0, 4.5, 14.1, 8.9, "复习计划：408 每天 4 题", "缺题时生成，参考答案随题显示")
text(s, "图用于找先修关系；计划把知识点落成具体题目，评分后回写状态。",
     2.8, 14.3, 28.2, 0.8, 11.5, MUTED)

# ============================================================ 7 挑战
s = prs.slides.add_slide(BLANK); bg(s)
title(s, "遇到的挑战与处理")
challenges = [
    ("OCR 不可靠", "清晰度检查、置信度、人工校正；复杂公式不假装识别正确。"),
    ("模型输出不稳定", "JSON/Schema 校验，失败降级规则；检索、溯源、排期由本地状态机维护。"),
    ("先修关系难判断", "知识图谱扩展 + noisy-AND 评分；前置未达标时提高补漏任务优先级。"),
    ("科目混用", "识别前先选科目；检索先按科目过滤，新科目不回退到数学/物理。"),
]
for i, (head, body) in enumerate(challenges):
    x = 2.8 + (i % 2) * 14.2
    y = 4.9 + (i // 2) * 3.6
    rect(s, x, y, 13.4, 2.9, WHITE, LINE)
    text(s, head, x + 0.35, y + 0.35, 12.6, 0.5, 13, NAVY, True)
    text(s, body, x + 0.35, y + 1.0, 12.6, 1.4, 10.5, BODY, spacing=1.35)
text(s, "验证方式：25 项功能自测；合成对照只做开发自查，没有真实教学数据，不当作学习效果结论。",
     2.8, 13.3, 28.2, 0.8, 11.2, MUTED)

# ============================================================ 8 总结
s = prs.slides.add_slide(BLANK); bg(s)
title(s, "总结与下一步")
rect(s, 2.8, 4.7, 8.8, 7.1, WHITE, LINE)
text(s, "当前完成", 3.25, 5.15, 7.9, 0.5, 13, NAVY, True)
text(s, "• 170 道题 / 119 个知识点 / 160 条边\n• 计算机408 132 道题、50 个知识点\n• 本地 OCR、检索、溯源、排期可跑通\n• 25 项功能自测通过", 3.25, 5.9, 7.9, 4.8, 10.7, BODY, spacing=1.45)
rect(s, 12.5, 4.7, 8.8, 7.1, WHITE, LINE)
text(s, "当前局限", 12.95, 5.15, 7.9, 0.5, 13, GOLD, True)
text(s, "• 只有合成对照，没有真实教学数据\n• 手写、复杂公式 OCR 仍需人工校正\n• 单用户原型，提示词目前共享\n• 408 是课程样例，不是完整考纲", 12.95, 5.9, 7.9, 4.8, 10.7, BODY, spacing=1.45)
rect(s, 22.2, 4.7, 8.8, 7.1, WHITE, LINE)
text(s, "下一步", 22.65, 5.15, 7.9, 0.5, 13, NAVY, True)
text(s, "• 采集真实错题与复习记录\n• 校准阈值、改进 OCR\n• 增加多用户数据隔离\n• 做小规模课堂试用", 22.65, 5.9, 7.9, 4.8, 10.7, BODY, spacing=1.45)
text(s, "团队：刘慧剑  刘凯琛  李林肖（共同完成设计、实现、测试与答辩）", 2.8, 13.5, 28.2, 0.8, 11.2, MUTED)
text(s, "谢谢", 2.8, 15.0, 12, 0.9, 20, NAVY, True)

prs.save(str(OUT))
print("saved", OUT)
