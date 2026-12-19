# -*- coding: utf-8 -*-
"""生成正式答辩 PPT：错题溯源系统设计与实现。

内容依据当前仓库实现、docs/局限与整改.md、docs/检索消融.md、
docs/答辩十问.md 与 data/results.json。
"""
from __future__ import annotations

from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "错题溯源-正式答辩.pptx"
ASSETS = ROOT / "docs" / "assets" / "final_ppt"

# ---------------------------------------------------------------- 基础样式
FONT = "Microsoft YaHei"
INK = RGBColor(27, 38, 52)
MUTED = RGBColor(89, 101, 114)
BLUE = RGBColor(31, 73, 116)
BLUE2 = RGBColor(56, 103, 149)
PALE = RGBColor(243, 247, 251)
PALE2 = RGBColor(231, 239, 247)
BORDER = RGBColor(197, 211, 225)
GRID = RGBColor(216, 224, 232)
WHITE = RGBColor(255, 255, 255)
RED = RGBColor(151, 60, 60)
WARN = RGBColor(151, 95, 38)


def set_run(run, size=18, color=INK, bold=False, font=FONT, italic=False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    run.font.name = font
    rpr = run._r.get_or_add_rPr()
    # 中文回退字体：避免只设置 latin 后中文落到主题字体。
    if rpr.find(qn("a:ea")) is None:
        ea = etree.SubElement(rpr, qn("a:ea"))
        ea.set("typeface", font)


def add_text(slide, x, y, w, h, lines, size=18, color=INK, bold=False,
             align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, space_after=5,
             line_spacing=1.12, margins=(0.0, 0.0, 0.0, 0.0)):
    """lines: str 或 [(text, dict), ...]；dict 可覆盖 size/color/bold。"""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left, tf.margin_right, tf.margin_top, tf.margin_bottom = (
        Inches(v) for v in margins
    )
    tf.vertical_anchor = anchor
    if isinstance(lines, str):
        lines = [lines]
    tf.clear()
    for i, item in enumerate(lines):
        if isinstance(item, str):
            text, opts = item, {}
        else:
            text, opts = item
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = opts.get("align", align)
        p.space_after = Pt(opts.get("space_after", space_after))
        p.line_spacing = opts.get("line_spacing", line_spacing)
        run = p.add_run()
        run.text = text
        set_run(
            run,
            size=opts.get("size", size),
            color=opts.get("color", color),
            bold=opts.get("bold", bold),
        )
    return box


def add_title(slide, text):
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = WHITE
    add_text(slide, 0.65, 0.30, 11.9, 0.55, text, size=30, bold=True, color=INK)
    line = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.65), Inches(0.98), Inches(12.03), Inches(0.012)
    )
    line.fill.solid()
    line.fill.fore_color.rgb = BORDER
    line.line.fill.background()
    line.shadow.inherit = False


def add_page(slide, n):
    add_text(
        slide, 12.15, 7.12, 0.52, 0.25, str(n), size=10, color=MUTED, align=PP_ALIGN.RIGHT
    )


def add_notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def add_box(slide, text, x, y, w, h, fill=PALE, line=BORDER, size=14,
            bold=False, color=INK, dashed=False):
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    box.fill.solid()
    box.fill.fore_color.rgb = fill
    box.line.color.rgb = line
    box.line.width = Pt(0.75)
    if dashed:
        box.line.dash_style = 4  # MSO_LINE_DASH_STYLE.DASH
    box.shadow.inherit = False
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.06)
    tf.margin_right = Inches(0.06)
    tf.margin_top = Inches(0.03)
    tf.margin_bottom = Inches(0.03)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = text
    set_run(run, size=size, color=color, bold=bold)
    return box


def add_arrow_down(slide, x, y, w=0.18, h=0.20, color=BLUE2):
    a = slide.shapes.add_shape(MSO_SHAPE.DOWN_ARROW, Inches(x), Inches(y), Inches(w), Inches(h))
    a.fill.solid()
    a.fill.fore_color.rgb = color
    a.line.fill.background()
    a.shadow.inherit = False
    return a


def add_arrow_right(slide, x, y, w=0.28, h=0.16, color=BLUE2):
    a = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x), Inches(y), Inches(w), Inches(h))
    a.fill.solid()
    a.fill.fore_color.rgb = color
    a.line.fill.background()
    a.shadow.inherit = False
    return a


def add_image(slide, path, x, y, w, caption=None, caption_y=None):
    pic = slide.shapes.add_picture(str(path), Inches(x), Inches(y), width=Inches(w))
    pic.line.color.rgb = BORDER
    pic.line.width = Pt(0.75)
    pic.shadow.inherit = False
    h = pic.height / Inches(1)
    if caption:
        add_text(
            slide, x, caption_y if caption_y is not None else y + h + 0.10,
            w, 0.36, caption, size=12.5, color=MUTED
        )
    return pic


def add_table(slide, rows, x, y, w, h, col_widths=None, font_size=14,
              header=True, align=None, row_height=None):
    shape = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(h))
    table = shape.table
    table.horz_banding = False
    if col_widths:
        for i, cw in enumerate(col_widths):
            table.columns[i].width = Inches(cw)
    if row_height:
        for i, rh in enumerate(row_height):
            table.rows[i].height = Inches(rh)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = table.cell(r, c)
            cell.margin_left = Inches(0.07)
            cell.margin_right = Inches(0.07)
            cell.margin_top = Inches(0.035)
            cell.margin_bottom = Inches(0.035)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = BLUE if header and r == 0 else (WHITE if r % 2 else PALE)
            p = cell.text_frame.paragraphs[0]
            p.alignment = (align[c] if align else (PP_ALIGN.CENTER if c else PP_ALIGN.LEFT))
            p.space_after = Pt(0)
            run = p.add_run()
            run.text = str(value)
            set_run(run, size=font_size, color=WHITE if header and r == 0 else INK,
                    bold=(header and r == 0))
    return table


def add_bar_chart(slide, x, y, w, h, categories, values, max_value=None,
                  number_format="0.000"):
    cd = ChartData()
    cd.categories = categories
    cd.add_series("值", tuple(values))
    chart = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(y), Inches(w), Inches(h), cd
    ).chart
    chart.has_legend = False
    chart.has_title = False
    chart.font.name = FONT
    chart.font.size = Pt(12)
    chart.font.color.rgb = INK
    plot = chart.plots[0]
    plot.gap_width = 75
    plot.vary_by_categories = False
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.number_format = number_format
    labels.number_format_is_linked = False
    labels.position = XL_LABEL_POSITION.OUTSIDE_END
    labels.font.size = Pt(11)
    labels.font.color.rgb = INK
    plot.series[0].format.fill.solid()
    plot.series[0].format.fill.fore_color.rgb = BLUE2
    chart.value_axis.minimum_scale = 0
    if max_value is not None:
        chart.value_axis.maximum_scale = max_value
    chart.value_axis.has_major_gridlines = True
    chart.value_axis.major_gridlines.format.line.color.rgb = GRID
    chart.value_axis.major_gridlines.format.line.width = Pt(0.5)
    chart.value_axis.tick_labels.font.size = Pt(11)
    chart.category_axis.tick_labels.font.size = Pt(11)
    chart.value_axis.format.line.color.rgb = BORDER
    chart.category_axis.format.line.color.rgb = BORDER
    return chart


def new_deck():
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    return prs


def blank(prs):
    return prs.slides.add_slide(prs.slide_layouts[6])


# ================================================================ 1 封面
prs = new_deck()
s = blank(prs)
s.background.fill.solid()
s.background.fill.fore_color.rgb = WHITE
# 极简版式：标题、项目信息，不放装饰图形。
add_text(s, 0.95, 1.55, 11.5, 1.0, "错题溯源系统设计与实现", size=36, bold=True, color=INK)
line = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.98), Inches(2.72), Inches(2.1), Inches(0.04))
line.fill.solid(); line.fill.fore_color.rgb = BLUE2; line.line.fill.background(); line.shadow.inherit = False
add_text(
    s, 0.98, 3.05, 8.0, 1.5,
    [
        ("AI 智能应用实践课程项目", {"size": 20, "color": BLUE}),
        ("答辩人：刘慧剑　刘凯琛　李林肖", {"size": 17, "color": MUTED, "space_after": 4}),
        ("2026 年 12 月", {"size": 17, "color": MUTED}),
    ],
    space_after=8,
)
add_notes(s, "本项目面向大学计算机基础课程与数学、物理错题复习，目标是把题目录入、知识点关联、路径溯源、复习排期和诊断报告放在一个本地可运行的 Web 应用中。下面先说明项目要解决的问题，再说明实现和验证。")

# ================================================================ 2 背景
s = blank(prs); add_title(s, "项目背景与目标"); add_page(s, 2)
add_text(s, 0.65, 1.28, 5.8, 0.4, "问题", size=21, bold=True, color=BLUE)
add_text(
    s, 0.65, 1.78, 5.75, 3.8,
    [
        "•  错题本主要记录题干与答案，没有知识点、先修关系和复习时机。",
        "•  新课程、新题型没有现成知识点时，人工建点成本高。",
        "•  通用大模型调用不稳定，离线或无模型 Key 时不能作为唯一入口。",
    ],
    size=18, space_after=14, line_spacing=1.25,
)
add_text(s, 6.95, 1.28, 5.5, 0.4, "目标", size=21, bold=True, color=BLUE)
add_text(
    s, 6.95, 1.78, 5.55, 3.8,
    [
        "•  覆盖题目录入、识别、知识点关联、路径排序、复习与周报流程。",
        "•  图谱、检索、排期与报告由程序执行；模型可选",
        "•  保留人工校对、可编辑图谱、重复检查和有限数值验算。",
    ],
    size=18, space_after=14, line_spacing=1.25,
)
add_text(
    s, 0.65, 5.92, 12.0, 0.7,
    "当前范围：数学、物理与计算机四门课程；内置 170 道种子题；本地 Web 应用运行在 127.0.0.1:8787。",
    size=15, color=MUTED,
)
add_notes(s, "项目关注的是错题记录之后仍缺少知识点、先修关系和复习时机。系统把 OCR、检索、路径排序、排期和报告放在本地完成；模型只参与题意理解、归纳和生成，并在不可用时降级。范围以计算机四门课程和数学、物理种子题为主。")

# ================================================================ 3 需求
s = blank(prs); add_title(s, "需求分析"); add_page(s, 3)
add_text(s, 0.65, 1.28, 5.9, 0.4, "功能范围", size=21, bold=True, color=BLUE)
add_text(
    s, 0.65, 1.78, 5.85, 4.4,
    [
        "•  录题：图片、TXT/DOCX/PDF 文本与手动粘贴。",
        "•  识别：RapidOCR 文本与可选公式 OCR，可校对。",
        "•  知识：知识点、别名、先修边；四门课程独立。",
        "•  学习：混合检索、路径排序、每日复习、周报导出。",
        "•  档案：本机登录会话；多档案按数据库目录隔离。",
    ],
    size=17, space_after=12, line_spacing=1.2,
)
add_text(s, 6.95, 1.28, 5.5, 0.4, "实现约束", size=21, bold=True, color=BLUE)
add_text(
    s, 6.95, 1.78, 5.45, 4.4,
    [
        "•  无 GPU、无外网、无 Key 仍可运行；可降级。",
        "•  检索与排序可解释；限制与数据在文档中说明。",
        "•  生成题需检查；复杂公式和答案仍需人工核对。",
        "•  默认单 owner；8788 局域网接口需独立令牌。",
    ],
    size=17, space_after=12, line_spacing=1.2,
)
add_text(
    s, 0.65, 6.05, 12.0, 0.5,
    "不采集真实学生数据；开发评测使用种子题、程序合成数据和公开宽学科数据。",
    size=14, color=MUTED,
)
add_notes(s, "需求分为功能与约束两半。功能包含录题、识别、知识组织、检索、溯源、复习、报告和档案；约束强调本地可运行、可降级、可解释和可编辑。这里的边界很重要：真实学生数据尚未采集，当前评测只覆盖种子题、合成数据和 CMMLU 宽学科。")

# ================================================================ 4 架构
s = blank(prs); add_title(s, "系统总体架构"); add_page(s, 4)
# 左侧层标签
for label, yy in [("前端", 1.38), ("接入", 2.18), ("核心", 3.13), ("本地能力", 4.42), ("数据", 5.72)]:
    add_text(s, 0.65, yy, 0.82, 0.35, label, size=13, bold=True, color=MUTED, anchor=MSO_ANCHOR.MIDDLE)
# 前端
add_box(s, "Web 前端：概览 / 题目录入 / 题库 / 溯源图谱 / 复习计划 / 诊断报告 / 设置",
        1.65, 1.30, 9.0, 0.55, fill=PALE2, size=14)
# 接入
access = ["登录码与会话", "档案目录隔离", "AI API 令牌", "来源校验与限流"]
for i, text in enumerate(access):
    add_box(s, text, 1.65 + i * 2.31, 2.05, 2.18, 0.55, fill=WHITE, size=12.5)
# 核心流程
core = ["录入 / OCR", "理解", "检索", "溯源", "排期", "报告"]
for i, text in enumerate(core):
    add_box(s, text, 1.65 + i * 1.50, 2.98, 1.38, 0.92, fill=PALE2, size=13.5, bold=True)
# 本地能力
local = ["RapidOCR", "rapid-latex-ocr", "BGE / fastText", "BM25 / 字符向量", "FSRS / BKT", "规则引擎"]
for i, text in enumerate(local):
    add_box(s, text, 1.65 + i * 1.50, 4.25, 1.38, 1.0, fill=WHITE, size=12.5)
# 数据
data = ["SQLite：题库 / 图谱 / 进度", "上传图片与导入文件", "本地模型权重", "系统凭据库"]
for i, text in enumerate(data):
    add_box(s, text, 1.65 + i * 2.31, 5.55, 2.18, 0.72, fill=PALE, size=12)
# 可选外部
add_box(s, "可选外部\nLLM API\n公开资料检索", 10.90, 1.98, 1.75, 3.40,
        fill=WHITE, size=12.5, dashed=True)
# 说明
add_text(s, 0.65, 6.58, 12.0, 0.42,
         "实线框为本地主流程，虚线框为可选外部服务。主应用监听 127.0.0.1:8787；AI API 仅在配置独立令牌后监听 0.0.0.0:8788。",
         size=12, color=MUTED)
add_notes(s, "架构按层展示：前端通过 JSON API 接入，接入层负责登录会话、档案隔离、AI token 和请求边界；核心处理是录题、理解、检索、溯源、排期和报告；本地能力包括 OCR、向量、BM25、图与规则；数据落在 SQLite、文件、模型权重和系统凭据库。LLM 和公开资料是可选的，模型不可用时主流程仍能运行。")

# ================================================================ 5 数据
s = blank(prs); add_title(s, "数据与知识图谱"); add_page(s, 5)
rows = [
    ["学科", "种子题", "知识点", "同科先修边"],
    ["数学", "24", "48", "67"],
    ["物理", "14", "21", "26"],
    ["数据结构", "33", "14", "20"],
    ["计算机组成原理", "33", "12", "14"],
    ["操作系统", "33", "12", "12"],
    ["计算机网络", "33", "12", "13"],
    ["合计", "170", "119", "152"],
]
add_table(s, rows, 0.65, 1.30, 6.75, 4.45, col_widths=[1.95, 1.15, 1.25, 1.55], font_size=14)
add_text(s, 0.65, 5.92, 6.6, 0.45,
         "数据来源：seed_kg.py、seed_cs.py；同科边按 KnowledgeGraph 加载规则统计。",
         size=12, color=MUTED)
add_text(s, 7.85, 1.28, 4.7, 0.4, "组织方式", size=21, bold=True, color=BLUE)
add_text(
    s, 7.85, 1.78, 4.75, 4.5,
    [
        "•  408 已拆为四门独立学科：",
        "    数据结构、组成原理、操作系统、计算机网络。",
        "•  数据库保留 8 条跨学科候选边，含 3 条组成原理→操作系统；单科图谱只加载同科边。",
        "•  当前演示库另有 1 道『分布式计算』用户题，界面显示 171 题；评测按 170 道种子题统计。",
        "•  知识点包含名称、别名、简述和先修边；新科目支持自动补充。",
    ],
    size=15, space_after=10, line_spacing=1.2,
)
add_notes(s, "基础图谱是数学 24 题/48 点、物理 14 题/21 点，以及四门计算机课程各 33 题；总种子 170 题、119 点、152 条同科边。408 拆成四门后，原有组成原理到操作系统的 3 条边成为跨科边，连同其他跨科边共 8 条留在数据库但不在单科图谱中加载。这里也说明当前演示库多出 1 道分布式计算用户题，所以截图会显示 171，不改变种子评测口径。")

# ================================================================ 6 录入
s = blank(prs); add_title(s, "题目录入与识别"); add_page(s, 6)
steps = [
    "输入：图片 / 文件 / 文本",
    "OCR：RapidOCR 文本；可选公式 OCR",
    "理解：LLM 或规则引擎；结构化题干",
    "检索：同科知识点候选",
    "保存：去重 / 数值验算 / 生成溯源",
]
for i, text in enumerate(steps):
    yy = 1.30 + i * 0.97
    add_box(s, text, 0.65, yy, 5.35, 0.62, fill=PALE if i % 2 else PALE2, size=14)
    if i < len(steps) - 1:
        add_arrow_down(s, 2.95, yy + 0.66, w=0.16, h=0.22)
add_text(s, 0.65, 6.18, 5.55, 0.6,
         "图片和文件在本机处理；无模型时退回规则路径。公式回归：fraction.png → \\frac{x^{2}+1}{\\sqrt{x+2}}。",
         size=12.5, color=MUTED)
add_image(s, ASSETS / "crop_ui_capture_result.png", 6.25, 1.30, 6.20,
          caption="当前题目录入结果：题干、公式、关联知识点与参考答案均可校对。", caption_y=5.68)
add_notes(s, "录入支持图片、文件文本层和手动粘贴。图片先做质量检查，RapidOCR 读文字，单图公式可以走 rapid-latex-ocr；之后用模型或规则引擎生成结构化题干、题型和候选知识点。公式回归图实际输出分式和根号，说明该路径在当前环境不是占位。没有模型时仍能识别、检索和保存草稿。")

# ================================================================ 7 自动知识点
s = blank(prs); add_title(s, "知识点自动补充"); add_page(s, 7)
add_text(
    s, 0.65, 1.30, 6.15, 4.6,
    [
        ("触发：当前科目检索后没有候选知识点。", {"bold": True, "size": 16, "color": BLUE}),
        ("模型路径：LLM 抽取 1–3 个知识点；Pydantic 校验后写入图谱。", {"size": 15}),
        ("兜底：模型不可用或输出无效时，规则生成 1 个知识点。", {"size": 15}),
        ("落库：章节『自动补充』；建立初始掌握度；结果页可改。", {"size": 15}),
        ("状态：识别时写入；取消不回滚；暂无确认、删除、合并、撤销", {"size": 15, "color": WARN}),
        ("验证：3 项新增单元测试；真实 LLM 临时库生成『CAP定理』；当前演示库『分布式计算』已有 3 个知识点。", {"size": 13, "color": MUTED}),
    ],
    size=15, space_after=10, line_spacing=1.18,
)
add_image(s, ASSETS / "crop_ui_graph_new_subject.png", 6.95, 1.30, 5.55,
          caption="分布式计算图谱：3 个知识点、2 条关系；当前演示库含 1 道用户题。",
          caption_y=5.25)
add_notes(s, "自动补充是为了解决新科目首次录入没有候选知识点、必须手工建点的问题。有模型时抽 1 到 3 个点，模型不可用时用规则生成一个兜底点，章节标记自动补充；这些点直接入库，结果页仍能修改。这里也主动说明治理缺口：目前没有待确认队列、删除、合并、撤销和来源审计，自动点如果名称不准会影响检索，这是下一阶段的工程任务。演示库分布式计算当前有 3 个知识点，是这一流程的实际例子之一。")

# ================================================================ 8 检索
s = blank(prs); add_title(s, "混合检索"); add_page(s, 8)
add_text(s, 0.65, 1.28, 5.8, 0.4, "四路召回", size=21, bold=True, color=BLUE)
rows = [
    ["路由", "权重", "作用"],
    ["字符向量", "0.80", "字符 n-gram 与哈希相似度"],
    ["BM25", "1.20", "名称、别名、描述词项"],
    ["图扩展", "0.55", "从高排名锚点补祖先"],
    ["BGE 语义", "0.85", "本地句向量相似度"],
]
add_table(s, rows, 0.65, 1.75, 5.95, 2.45, col_widths=[1.35, 0.85, 3.55], font_size=13.5)
add_text(
    s, 0.65, 4.45, 5.95, 1.9,
    [
        "•  RRF 融合，k=60；名称命中额外加分不超过 0.025。",
        "•  后端：BGE → fastText → 字符哈希；无模型仍可检索。",
        "•  同科检索，top_k=5；图扩展只补祖先节点。",
    ],
    size=15, space_after=8, line_spacing=1.2,
)
add_text(s, 7.0, 1.28, 5.4, 0.4, "170 条种子查询（BGE）", size=21, bold=True, color=BLUE)
metrics = [
    ["指标", "结果"],
    ["Recall@1", "77.65%"],
    ["Recall@3", "96.47%"],
    ["Recall@5", "98.24%"],
    ["MRR", "0.8688"],
]
add_table(s, metrics, 7.0, 1.75, 5.05, 2.85, col_widths=[2.6, 2.45], font_size=16,
          align=[PP_ALIGN.LEFT, PP_ALIGN.CENTER])
add_text(s, 7.0, 5.0, 5.2, 1.2,
         "查询来自 170 道种子题题干；不是独立测试集。\n评测文件：data/results.json；路由消融见下页。",
         size=13, color=MUTED, line_spacing=1.3)
add_notes(s, "检索有四路：字符向量、BM25、图扩展和 BGE 语义；RRF 权重分别是 0.8、1.2、0.55、0.85，名称命中只做小幅加分。BGE 不可用时退回 fastText 或字符哈希。种子查询上的 R@1 77.65、R@5 98.24、MRR 0.8688；这只能是种子查询效果，不能当作独立泛化指标，所以下一页做路由消融。")

# ================================================================ 9 消融
s = blank(prs); add_title(s, "检索消融"); add_page(s, 9)
rows = [
    ["配置", "R@1", "R@3", "R@5", "MRR"],
    ["四路全开", "0.7765", "0.9647", "0.9824", "0.8688"],
    ["仅 BM25", "0.7765", "0.9647", "0.9765", "0.8674"],
    ["去 BM25", "0.7412", "0.8882", "0.9647", "0.8259"],
    ["去图扩展", "0.7765", "0.9824", "0.9882", "0.8740"],
    ["去语义", "0.7882", "0.9529", "0.9765", "0.8716"],
    ["去字符", "0.7529", "0.9588", "0.9882", "0.8610"],
]
add_table(s, rows, 0.65, 1.28, 7.25, 3.95, col_widths=[1.55, 1.35, 1.35, 1.35, 1.35], font_size=14)
add_text(s, 8.25, 1.25, 4.2, 0.35, "MRR 对比", size=17, bold=True, color=BLUE)
add_bar_chart(s, 8.15, 1.55, 4.25, 3.45,
              ["全部", "去BM25", "去图扩", "去语义", "去字符"],
              [0.8688, 0.8259, 0.8740, 0.8716, 0.8610], max_value=1.0)
add_text(
    s, 0.65, 5.65, 12.0, 1.2,
    [
        "•  去掉 BM25 后 R@1 从 0.7765 降到 0.7412、MRR 从 0.8688 降到 0.8259。",
        "•  去掉图扩展后 R@3/R@5/MRR 反而更好，当前不能声称图扩展有正贡献。",
        "•  查询来自种子题；名称命中加成和候选池共享；四路权重尚未针对独立集优化。",
    ],
    size=14.5, space_after=5, line_spacing=1.2,
)
add_notes(s, "这页是负结果。用临时替换 RRF 输入的方式做单路和留一法，发现 BM25 是核心：去掉后 R@1 和 MRR 明显下降。但去掉图扩后 R@3、R@5 和 MRR 反而提高；图扩单路只能返回祖先，不能召回目标本身。所有查询来自种子题，名称命中和候选池仍共享，所以不能声称四路融合已经最优。这一结论反过来支持后续先做独立检索集、再决定是否保留图扩。数据来自 scripts/ablation_retrieval.py 和 docs/检索消融.md。")

# ================================================================ 10 溯源
s = blank(prs); add_title(s, "溯源排序"); add_page(s, 10)
add_text(s, 0.65, 1.22, 6.6, 1.05,
         "score = (1 − m)^0.8 · w^0.8 · λ^d · s"
         "\n        · (1 + 0.18 · min(e, 4))",
         size=18, bold=True, color=INK)
add_text(s, 0.65, 2.38, 6.65, 1.35,
         "m：掌握度　w：路径强度　d：深度　λ：错因先验　s：直接点折扣　e：近30天错误数\n"
         "候选按分数排序，深度最多 4；softmax 温度 T=0.11 得到展示用相对权重。",
         size=14, color=MUTED, line_spacing=1.35)
# 示例链
chain = [("因式分解", "42%"), ("配方法", "36%"), ("顶点式", "44%"), ("综合应用", "47%")]
for i, (name, val) in enumerate(chain):
    xx = 0.65 + i * 1.70
    add_box(s, f"{name}\n{val}", xx, 4.05, 1.42, 0.72, fill=PALE, size=12.5)
    if i < len(chain) - 1:
        add_arrow_right(s, xx + 1.45, 4.32, w=0.20, h=0.16)
add_text(s, 0.65, 4.88, 6.55, 0.35, "示例补漏链（界面展示）", size=11.5, color=MUTED)
# 结果表
add_text(s, 7.55, 1.25, 5.0, 0.35, "5,000 例合成案例", size=18, bold=True, color=BLUE)
rows = [
    ["方法", "Top-1", "Top-3", "MRR"],
    ["直接知识点", "24.84%", "—", "—"],
    ["最低掌握度", "53.58%", "—", "—"],
    ["路径排序", "63.14%", "95.24%", "0.7882"],
]
add_table(s, rows, 7.55, 1.62, 4.85, 2.35, col_widths=[1.6, 1.15, 1.05, 1.05], font_size=13.5)
add_text(
    s, 7.55, 4.15, 4.95, 1.75,
    "合成校准：T=0.11；NLL 1.02350→1.01720；ECE 0.08425→0.08202。\n"
    "这是启发式排序权重，不是概率；合成标签与公式同源。",
    size=13.5, color=MUTED, line_spacing=1.35,
)
add_notes(s, "溯源公式是六个因子的乘积：掌握缺口、路径强度、深度衰减、错因先验、直接点折扣和近期失误差分。它排序后展示候选链，再给 softmax 相对权重；当前温度 0.11，NLL 和 ECE 都有小幅变化，但数据来自同一套合成图谱与标签，不能证明真实根因概率。5000 例上 Top-1 63.14、Top-3 95.24，相对直接知识点和最低掌握度基线有提升，但这只是合成数据内部比较。")

# ================================================================ 11 排期
s = blank(prs); add_title(s, "复习排期"); add_page(s, 11)
add_text(
    s, 0.65, 1.28, 6.25, 1.8,
    [
        "•  记忆通道：FSRS 估计稳定性与可提取性，评分后更新。",
        "•  掌握度通道：BKT 估计 P(known)，答对/答错均更新。",
        "•  排期：先修达标门控后生成每日具体题目；报告汇总进度。",
    ],
    size=16, space_after=8, line_spacing=1.2,
)
rows = [
    ["策略", "复习次数", "最终掌握度", "先修违规率"],
    ["固定间隔", "168.00", "97.02%", "1.32%"],
    ["纯 FSRS", "81.74", "98.29%", "2.07%"],
    ["+ 掌握度", "82.81", "98.46%", "1.94%"],
    ["双通道", "83.42", "98.52%", "1.81%"],
]
add_table(s, rows, 0.65, 3.25, 6.25, 2.05, col_widths=[1.6, 1.45, 1.65, 1.55], font_size=13.5)
add_text(s, 0.65, 5.45, 6.2, 0.6,
         "90 天、100 个随机种子；合成模拟，不代表真实教学效果。",
         size=12.5, color=MUTED)
add_image(s, ASSETS / "crop_ui_review.png", 7.25, 1.28, 5.40,
          caption="当前演示库：数据结构每日 4 个复习任务。", caption_y=5.25)
add_notes(s, "排期有两条通道：FSRS 管记忆提取，BKT 管掌握度；先修未达标的节点会触发门控。90 天、100 个种子模拟中，双通道把每知识点复习次数从固定间隔的 168 降到约 83，最终掌握度 98.52%，先修违规率低于纯 FSRS。这里仍然是合成学生模拟，不能当作真实学习效果。")

# ================================================================ 12 系统实现
s = blank(prs); add_title(s, "系统实现"); add_page(s, 12)
add_image(s, ASSETS / "crop_ui_graph.png", 0.65, 1.25, 5.75,
          caption="数据结构图谱：14 个知识点、20 条关系；掌握度着色与路径定位。",
          caption_y=5.28)
add_image(s, ASSETS / "crop_ui_report.png", 6.70, 1.25, 5.75,
          caption="周报：弱项、错因结构、复习次数与计划（演示库 171 题）。",
          caption_y=5.28)
add_text(s, 0.65, 5.95, 11.9, 0.8,
         "界面覆盖概览、题目录入、题库、溯源图谱、复习计划、诊断报告和开发自查；设置可调整每科任务数、先修达标线和目标保留率。",
         size=14, color=MUTED, line_spacing=1.2)
add_notes(s, "这里展示两个实际界面：左边是数据结构图谱，14 个知识点、20 条关系；右边是周报，能看到弱项、错因结构、复习次数和明日行动清单。当前演示库里有 1 道用户题，所以界面显示 171；种子评测仍按 170 题。系统本身的模块在侧栏和设置里都能看到。")

# ================================================================ 13 验证
s = blank(prs); add_title(s, "验证数据与结果"); add_page(s, 13)
add_text(s, 0.65, 1.18, 5.9, 0.4, "CMMLU 宽学科（fastText）", size=18, bold=True, color=BLUE)
add_bar_chart(s, 0.60, 1.55, 5.95, 3.25,
              ["计算机四门", "大学数学", "高中数学", "高中物理"],
              [86.6, 82.7, 82.1, 73.1], max_value=100, number_format='0.0"%"')
add_text(s, 0.65, 4.85, 5.95, 0.7,
         "174/201、86/104、133/162、79/108；合计 472/575。\n隐藏学科，仅检查宽学科首条命中；不能用于知识点或根因。",
         size=12.5, color=MUTED, line_spacing=1.3)
add_text(s, 6.85, 1.18, 5.5, 0.4, "程序合成数据", size=18, bold=True, color=BLUE)
rows = [
    ["任务", "结果"],
    ["20,000 例溯源", "Top-1 61.76% · Top-3 94.99% · MRR 0.7792"],
    ["1,360 条查询", "Recall@5 98.31%"],
    ["112,945 次复习", "正确率 80.31%"],
    ["温度校准", "T=0.11 · NLL 1.02350→1.01720 · ECE 0.08425→0.08202"],
]
add_table(s, rows, 6.85, 1.58, 5.25, 3.55, col_widths=[1.75, 3.5], font_size=13)
add_text(s, 6.85, 5.35, 5.25, 0.8,
         "外部数据只有宽学科标签；合成数据验证系统自洽；两者都不能推出真实教学效果。",
         size=13, color=MUTED, line_spacing=1.3)
add_notes(s, "这一页把两类证据分开：CMMLU 是外部宽学科检查，强制 fastText、隐藏学科，575 条中 472 条首条一致；它只能说明宽学科分类有信号。程序合成数据有 20,000 条溯源案例、1,360 条查询、112,945 次复习，说明系统在这套生成分布上自洽，但标签由同一套假设生成，不能推出真实教学效果。温度校准的 NLL/ECE 只是合成分布上的数字。")

# ================================================================ 14 工程与安全
s = blank(prs); add_title(s, "工程实现与安全边界"); add_page(s, 14)
add_text(s, 0.65, 1.25, 5.9, 0.4, "测试与发布", size=20, bold=True, color=BLUE)
add_text(
    s, 0.65, 1.75, 5.85, 4.3,
    [
        "•  27 项单元测试、20 项端到端自查、10 项扩展检查通过；公式回归实际运行。",
        "•  运行环境 Python 3.12 / numpy 1.26；BGE、rapid-latex-ocr 与系统凭据库本机可用。",
        "•  启动脚本检查必需依赖；BGE、公式和 keyring 缺失时提示并降级。",
        "•  发布包按 allowlist 打包；排除 .env、数据库、模型权重、合成数据；包含评测和消融。",
        "•  当前 dist 只保留最新 ZIP；测试按修改时间选包，避免文件名字典序误选。",
    ],
    size=14.5, space_after=8, line_spacing=1.2,
)
add_text(s, 6.95, 1.25, 5.5, 0.4, "访问控制", size=20, bold=True, color=BLUE)
add_text(
    s, 6.95, 1.75, 5.45, 4.3,
    [
        "•  默认单 owner；CUOTI_USERS 可配置多账户，每个档案独立 SQLite 目录。",
        "•  登录 Cookie 为 HttpOnly、SameSite=Strict；登录 12 次/分钟。",
        "•  8788 仅在配置独立 AI token 后启动；X-API-Key/Bearer；90 次/分钟；来源白名单；只暴露 health/plan/preferences。",
        "•  HTTP 明文，仅限受信局域网；没有 TLS、RBAC、教师审计；学习记录内部仍用 u1。",
    ],
    size=14.5, space_after=10, line_spacing=1.2,
)
add_text(s, 0.65, 6.30, 11.9, 0.45,
         "LLM Key 在 Windows 凭据库；.env 已删除；CUOTI_LOCAL_TOKEN 与 AI_API_TOKEN 已迁到用户环境变量。",
         size=12, color=MUTED)
add_notes(s, "工程实现包括测试、依赖和发布：27 项单元、20 项 selftest、10 项扩展检查；当前 Python 3.12 环境和公式 OCR 实际跑通。发布包使用 allowlist，模型、数据库、合成数据和 .env 不进入包；启动脚本区分必需与可选能力。安全边界是本机或受信局域网：默认单 owner，Cookie 有 HttpOnly 和 SameSite，AI API 需独立 token 且只暴露计划相关接口；HTTP 明文、没有 TLS、RBAC 和教师审计，不能称为生产级多租户。")

# ================================================================ 15 不足
s = blank(prs); add_title(s, "不足与改进"); add_page(s, 15)
rows = [
    ["问题", "证据 / 影响", "改进方向"],
    ["真实数据与标注", "无学生记录或教师根因标签；指标来自种子、合成、CMMLU 宽学科", "收集 100–300 道真实错题，独立标注知识点与根因"],
    ["概率与校准", "排序是启发式权重；温度 T=0.11 只在合成数据拟合", "用独立根因标签检验；报告分类指标，不把权重当概率"],
    ["检索消融", "去掉图扩展后 R@3/R@5/MRR 更好；查询来自种子题", "建立独立查询集；重调或删除图扩展；比较 BGE/fastText"],
    ["自动知识点", "识别时直接写入；无确认、删除、合并、撤销；名称可能不准", "待确认队列、来源审计、合并/删除、撤销与去重"],
    ["跨课程与部署", "8 条跨科边不参与单科图谱；HTTP 明文、默认单 owner、无干净机器 CI", "跨科先修模式；TLS/RBAC/审计；锁定依赖与干净安装测试"],
]
add_table(s, rows, 0.65, 1.25, 12.0, 5.0, col_widths=[2.05, 5.25, 4.7], font_size=13,
          align=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.LEFT])
add_text(s, 0.65, 6.45, 11.8, 0.4,
         "详细证据：docs/局限与整改.md；检索消融：docs/检索消融.md；答辩问答：docs/答辩十问.md。",
         size=11.5, color=MUTED)
add_notes(s, "不足按证据列出：真实数据缺失；溯源和温度校准只在合成数据上；检索消融显示图扩没有正贡献；自动知识点没有确认、删除、合并、撤销；跨课程先修被隔离；部署仍是本机或受信局域网。每个改进方向都对应前面的证据，不做空泛承诺。")

# ================================================================ 16 总结
s = blank(prs); add_title(s, "项目总结"); add_page(s, 16)
add_text(s, 0.65, 1.25, 3.8, 0.4, "实现", size=20, bold=True, color=BLUE)
add_text(
    s, 0.65, 1.75, 3.75, 4.0,
    [
        "•  本地 Web 应用：录题、OCR、题库、图谱、复习、报告与档案。",
        "•  四门计算机课程独立组织；支持新科目自动补充知识点。",
        "•  BGE/fastText、BM25、图扩展、路径排序和 FSRS/BKT 组成基础流程。",
    ],
    size=16, space_after=10, line_spacing=1.25,
)
add_text(s, 4.75, 1.25, 3.8, 0.4, "验证", size=20, bold=True, color=BLUE)
add_text(
    s, 4.75, 1.75, 3.75, 4.0,
    [
        "•  单元、端到端、扩展、公开宽学科与合成评测均有脚本和结果。",
        "•  公式 OCR 与 BGE 在本机真实可运行；发布包含准备脚本与测试脚本。",
        "•  负结果保留：图扩展未证明增益，合成标签同源，自动知识点治理未完成。",
    ],
    size=16, space_after=10, line_spacing=1.25,
)
add_text(s, 8.75, 1.25, 3.7, 0.4, "下一步", size=20, bold=True, color=BLUE)
add_text(
    s, 8.75, 1.75, 3.65, 4.0,
    [
        "•  真实错题与教师独立标注。",
        "•  独立检索集与路由消融；自动知识点审核、删除与合并。",
        "•  跨课程先修模式；干净机器 CI 与安全加固。",
    ],
    size=16, space_after=10, line_spacing=1.25,
)
add_text(s, 0.65, 6.25, 11.9, 0.45,
         "本项目没有证明真实教学效果、根因概率或因果诊断；当前结论限定在工程流程、合成数据和公开宽学科检查。",
         size=13, color=MUTED)
add_notes(s, "总结三件事：第一，系统已经形成可本地运行、可编辑、可降级的工程流程；第二，验证覆盖单元、端到端、公开宽学科和合成数据，但没有真实教学效果；第三，下一步优先补真实标注、独立检索、自动知识点治理和跨课程先修。没有把启发式排序说成概率，也没有把自动补充说成治理完成。汇报结束，请各位老师提问。")

# 保存
OUT.parent.mkdir(parents=True, exist_ok=True)
prs.save(OUT)
print(OUT)
