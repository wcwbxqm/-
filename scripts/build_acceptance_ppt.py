# -*- coding: utf-8 -*-
"""验收演示 PPT：以截图为主，不使用表格。"""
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
OUT = ROOT.parent / "错题溯源-最终答辩.pptx"

W, H = 33.8667, 19.05
BG = RGBColor(0xF7, 0xF7, 0xF8)
NAVY = RGBColor(0x0D, 0x1B, 0x2A)
BODY = RGBColor(0x3E, 0x4C, 0x5C)
MUTED = RGBColor(0x64, 0x74, 0x8B)
GOLD = RGBColor(0xC9, 0xA6, 0x6B)
LINE = RGBColor(0xDC, 0xE0, 0xE6)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
SOFT = RGBColor(0xF1, 0xF4, 0xF8)
FONT = "Noto Sans SC"

prs = Presentation()
prs.slide_width = Cm(W)
prs.slide_height = Cm(H)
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


def text(slide, content, x, y, w, h, size=13, color=BODY, bold=False,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.12):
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
    text(slide, content, 2.8, 1.8, 28.2, 1.2, 27, NAVY, True)
    sh = slide.shapes.add_connector(1, Cm(2.8), Cm(3.8), Cm(31.0), Cm(3.8))
    sh.line.color.rgb = LINE
    sh.line.width = Pt(1.0)


def note(slide, content):
    slide.notes_slide.notes_text_frame.text = content


def fit_picture(slide, path: Path, x, y, w, h, margin=0.0):
    iw, ih = Image.open(path).size
    aw, ah = max(0.1, w - margin * 2), max(0.1, h - margin * 2)
    scale = min(aw / iw, ah / ih)
    nw, nh = iw * scale, ih * scale
    px = x + margin + (aw - nw) / 2
    py = y + margin + (ah - nh) / 2
    return slide.shapes.add_picture(str(path), Cm(px), Cm(py), Cm(nw), Cm(nh))


def full_shot(slide, name: str, caption: str, y=4.7, h=13.0):
    x, w = 2.8, 28.2
    rect(slide, x, y, w, h, WHITE, LINE, 0.8)
    fit_picture(slide, ASSETS / name, x, y, w, h, 0.25)
    text(slide, caption, x, y + h + 0.25, w, 0.5, 10.5, MUTED)


def card_image(slide, name: str, x, y, w, h, label, sub=""):
    rect(slide, x, y, w, h, WHITE, LINE, 0.8)
    fit_picture(slide, ASSETS / name, x, y, w, h - 1.15, 0.22)
    text(slide, label, x + 0.35, y + h - 0.95, w - 0.7, 0.38, 11.5, NAVY, True)
    if sub:
        text(slide, sub, x + 0.35, y + h - 0.56, w - 0.7, 0.3, 9.3, MUTED)



def stat_card(slide, x, y, w, h, num, label, sub):
    rect(slide, x, y, w, h, WHITE, LINE, 0.8)
    text(slide, num, x + 0.45, y + 0.65, w - 0.9, 1.45, 30, NAVY, True)
    text(slide, label, x + 0.45, y + 2.2, w - 0.9, 0.55, 12.5, NAVY, True)
    text(slide, sub, x + 0.45, y + 2.9, w - 0.9, 0.7, 9.6, MUTED)


def chart_card(slide, name, x, y, w, h):
    rect(slide, x, y, w, h, WHITE, LINE, 0.8)
    fit_picture(slide, ASSETS / name, x, y, w, h, 0.18)


# ============================================================ 1 封面
s = prs.slides.add_slide(BLANK)
bg(s)
rect(s, 0, 0, 0.45, H, NAVY, None)
text(s, "错题溯源", 2.8, 5.6, 28, 3.0, 58, NAVY, True)
text(s, "最终答辩", 2.8, 9.2, 18, 1.3, 23, GOLD, True)
line = s.shapes.add_connector(1, Cm(2.8), Cm(4.9), Cm(7.0), Cm(4.9))
line.line.color.rgb = GOLD
line.line.width = Pt(3.0)
text(s, "汇报人：刘慧剑  刘凯琛  李林肖", 2.8, 15.7, 16, 0.8, 12.5, MUTED)
text(s, "2026 年 11 月", 21.5, 15.7, 9.3, 0.8, 12.5, MUTED, align=PP_ALIGN.RIGHT)
note(s, "验收演示：以实际界面截图为主。")

# ============================================================ 2 系统概览
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "系统概览")
full_shot(s, "ui_dashboard.png", "170 道题目 · 119 个知识点 · 每日 12 个复习任务", y=4.6, h=13.1)
note(s, "从概览进入，展示题目、知识点、复习任务和遗忘曲线。")


# ============================================================ 2.5 数据与范围
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "数据与范围")
scope = [
    ("119", "知识点", "数学48 · 物理21 · 计算机408 50"),
    ("160", "先修边", "含计算机408 62 条"),
    ("170", "种子题", "计算机408 132 · 数学24 · 物理14"),
    ("50 / 132", "计算机408", "50 个知识点 · 132 道题"),
]
for i, (num, label, sub) in enumerate(scope):
    x = 2.8 + i * 7.25
    stat_card(s, x, 5.2, 6.6, 4.2, num, label, sub)
rect(s, 2.8, 10.4, 13.6, 4.8, WHITE, LINE, 0.8)
text(s, "学段覆盖", 3.3, 10.95, 12.4, 0.5, 12.5, NAVY, True)
text(s, "初中 24 · 高中 35 · 大学 60", 3.3, 11.85, 12.4, 0.7, 16, NAVY, True)
text(s, "计算机408：数据结构、计算机组成原理、操作系统、计算机网络", 3.3, 12.95, 12.4, 1.0, 10.2, MUTED)
rect(s, 17.5, 10.4, 13.5, 4.8, WHITE, LINE, 0.8)
text(s, "范围说明", 18.0, 10.95, 12.4, 0.5, 12.5, NAVY, True)
text(s, "数学、物理、计算机408；题目数以计算机408为主；408 为四门课程样例，覆盖完整考纲仍待补充。",
     18.0, 11.85, 12.4, 1.6, 11.2, BODY, spacing=1.4)
text(s, "不把课程样例说成完整考纲覆盖；当前主要验证机制与课程范围。", 18.0, 13.85, 12.4, 0.7, 9.6, MUTED)
note(s, "范围：数学、物理、计算机408；共119个知识点、160条先修边、170道题；计算机408为50个知识点、132道题。"
        "大学学段60个知识点，其中50个来自408样例；避免说成覆盖完整408考纲。")

# ============================================================ 3 题目录入
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "题目录入")
full_shot(s, "ui_capture.png", "图片、文件或手动输入；先选科目；RapidOCR 本地识别", y=4.6, h=13.1)
note(s, "先选科目再识别，避免跨科目误匹配；支持图片、TXT/MD/DOCX/PDF 和手动粘贴。")

# ============================================================ 4 处理流程
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "从题目到复习")
steps = [
    ("图像质检", "清晰度与亮度"),
    ("文本识别", "RapidOCR"),
    ("三路召回", "向量 · BM25 · 图扩展"),
    ("根因溯源", "noisy-AND"),
    ("复习排期", "FSRS-4.5 · BKT"),
]
for i, (name, sub) in enumerate(steps):
    x = 2.8 + i * 6.0
    rect(s, x, 7.3, 5.0, 3.0, WHITE, LINE, 0.8)
    text(s, name, x + 0.35, 7.75, 4.3, 0.6, 13.5, NAVY, True, align=PP_ALIGN.CENTER)
    text(s, sub, x + 0.2, 8.55, 4.6, 0.8, 9.8, MUTED, align=PP_ALIGN.CENTER)
    if i < len(steps) - 1:
        ar = s.shapes.add_connector(1, Cm(x + 5.1), Cm(8.8), Cm(x + 6.0), Cm(8.8))
        ar.line.color.rgb = GOLD
        ar.line.width = Pt(1.4)
text(s, "系统按“先理解、再补漏、后复习”的顺序组织任务。", 2.8, 12.0, 28.2, 0.7, 11.5, MUTED)
note(s, "技术链路：RapidOCR → 三路混合检索 → noisy-AND 溯源 → FSRS/BKT 排期。")


# ============================================================ 4.5 核心机制
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "三个核心机制")
cards = [
    ("混合检索", "score(d) = Σ w_r / (60 + rank_r(d))", "语义向量 1.0（BGE） · BM25 1.2 · 图扩展 0.8\n先按科目过滤，再做 RRF 融合"),
    ("根因评分", "s(v) = (1-p)^0.8 · Πw^0.8\n       · λ^d · δ · (1+0.18e)", "softmax 置信度\n主导缺陷 → 最弱先修"),
    ("双状态排期", "R(t,S) = (1 + 19/81 · t/S)^-0.5\npriority = 0.45(1-R) + 0.35(1-p)\n           + 0.20·err + gate", "FSRS 记忆 · BKT 掌握\n前置门控进入优先级"),
]
for i, (name, formula, desc) in enumerate(cards):
    x = 2.8 + i * 9.4
    rect(s, x, 5.0, 8.8, 8.2, WHITE, LINE, 0.8)
    text(s, name, x + 0.45, 5.55, 7.9, 0.6, 14, NAVY, True)
    text(s, formula, x + 0.45, 6.55, 7.9, 2.8, 11.5, NAVY, False, spacing=1.5)
    text(s, desc, x + 0.45, 10.1, 7.9, 1.6, 10, MUTED, spacing=1.4)
text(s, "参数为启发式权重或公开默认值；评测为合成数据，真实数据校准列入下一步。",
     2.8, 14.4, 28.2, 0.8, 11, MUTED)
note(s, "三个机制分别对应：检索（RRF、科目约束）、溯源（连续掌握度 noisy-AND、softmax、两阶段链）、"
        "排期（FSRS 可提取性、BKT 后验、前置门控）。诚实边界：参数未用真实学生数据学习。")

# ============================================================ 5 溯源
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "根因溯源")
full_shot(s, "ui_trace.png", "因式分解 → 配方法 → 二次函数图象与性质 → 顶点式与最值", y=4.6, h=13.1)
note(s, "Q001 展示完整补漏链，节点标注起点、中间环节与主要薄弱点。")

# ============================================================ 6 复习计划
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "复习计划")
full_shot(s, "ui_review.png", "数学、物理分科；错题优先；题目不足时 AI 生成", y=4.6, h=13.1)
note(s, "先生成题，再按 FSRS/BKT 间隔回写；重新规划会更换知识点和题目。")

# ============================================================ 7 学生设置
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "学生可调设置")
x, y, w, h = 7.0, 4.5, 19.8, 12.8
rect(s, x, y, w, h, WHITE, LINE, 0.8)
fit_picture(s, ASSETS / "ui_settings.png", x, y, w, h, 0.2)
note(s, "学生可调整每科任务数、复习重点和提示词；保存后计划缓存清空，下一次生成按新偏好执行。")

# ============================================================ 8 图谱
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "知识图谱")
full_shot(s, "ui_graph.png", "数学48 / 物理21 / 计算机408 50；共119节点、160边；支持联网补全", y=4.6, h=13.1)
note(s, "新科目建库后，AI 根据已有题目和网络检索补全知识点与先修边。")


# ============================================================ 9 文献
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "相关文献")
refs = [
    ("ref_lightrag.png", "LightRAG · 2024", "图索引与向量检索结合", 2.8, 4.6),
    ("ref_graphrag.png", "GraphRAG · 2024", "实体图与社区摘要", 17.0, 4.6),
    ("ref_nougat.png", "Nougat · 2024", "公式与文档结构解析", 2.8, 10.85),
    ("ref_mathvista.png", "MathVista · 2024", "数学多模态评测", 17.0, 10.85),
]
for name, label, sub, x, y in refs:
    card_image(s, name, x, y, 14.0, 5.85, label, sub)
note(s, "截图来源：arXiv:2410.05779（LightRAG）、arXiv:2404.16130（GraphRAG）、arXiv:2308.13418（Nougat）、arXiv:2310.02255（MathVista）。")

# ============================================================ 10 工具
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "工具链")
tools = [
    ("tool_rapidocr.png", "RapidOCR", "本地 CPU OCR", 2.8),
    ("tool_sqlite.png", "SQLite", "图谱与计划存储", 12.4),
    ("tool_deepseek.png", "DeepSeek API", "理解与生成", 22.0),
]
for name, label, sub, x in tools:
    card_image(s, name, x, 5.0, 9.0, 8.0, label, sub)
note(s, "RapidOCR：本地 OCR；SQLite：单文件持久化；DeepSeek API：语义理解、题目生成与新科目建库。")

# ============================================================ 13 技术难点与取舍
s = prs.slides.add_slide(BLANK)
bg(s)
title(s, "技术难点与取舍")
rect(s, 2.8, 5.0, 13.5, 9.2, WHITE, LINE, 0.8)
rect(s, 17.5, 5.0, 13.5, 9.2, WHITE, LINE, 0.8)
text(s, "技术难点", 3.35, 5.55, 12.4, 0.6, 14, NAVY, True)
text(s, "• 无 GPU 条件：字符 n-gram 哈希 + BM25 + 图扩展，RRF 融合；先按科目过滤\n"
        "• 连续掌握度：noisy-AND 根因评分，softmax 置信度 + 两阶段补漏链\n"
        "• 双状态排期：FSRS-4.5 记忆 + BKT 掌握；前置门控进入优先级",
     3.35, 6.45, 12.2, 6.0, 12, BODY, spacing=1.65)
text(s, "当前边界", 18.05, 5.55, 12.4, 0.6, 14, GOLD, True)
text(s, "• 权重与参数未用真实学生数据学习\n"
        "• 没有真实教学对照；合成实验只作开发自查\n"
        "• 手写/复杂公式 OCR、多用户隔离未完成\n"
        "• 不声称提出新算法",
     18.05, 6.45, 12.2, 6.0, 12, BODY, spacing=1.65)
note(s, "技术难点与边界：检索、溯源、排期三个机制均可解释；参数是启发式权重/公开默认值；"
        "没有真实教学数据，不把合成评测当作学习效果。")

# ============================================================ 12 结束
s = prs.slides.add_slide(BLANK)
bg(s)
rect(s, 0, 0, 0.45, H, NAVY, None)
text(s, "谢谢", 2.8, 7.3, 12, 2.0, 54, NAVY, True)
text(s, "Q & A", 2.8, 10.2, 12, 1.0, 22, GOLD, True)
note(s, "演示结束，进入问答。")

prs.save(str(OUT))
print("saved", OUT)



