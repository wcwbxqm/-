# -*- coding: utf-8 -*-
"""生成新版 5 分钟课程结题答辩 PPT：8 页正式内容 + 4 页答辩备用。

项目名称：错因验证与自适应复习系统
副标题：从错题溯源到可验证的学习证据
数据来源：当前仓库实现、data/results.json、docs/检索消融.md、
docs/公开题库自查.json、docs/合成数据说明.md。
"""
from __future__ import annotations

from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets" / "five_minute"
OUT = ROOT / "docs" / "错因验证与自适应复习系统-5分钟结题答辩.pptx"

FONT = "Microsoft YaHei"
INK = RGBColor(26, 37, 51)
MUTED = RGBColor(86, 100, 114)
BLUE = RGBColor(27, 67, 106)
BLUE2 = RGBColor(57, 100, 143)
PALE = RGBColor(243, 247, 251)
PALE2 = RGBColor(229, 238, 246)
WARM = RGBColor(248, 239, 225)
WARM_BORDER = RGBColor(183, 133, 72)
BORDER = RGBColor(194, 209, 223)
GRID = RGBColor(216, 225, 233)
WHITE = RGBColor(255, 255, 255)
WARN = RGBColor(145, 95, 42)


def set_run(run, size=20, color=INK, bold=False, font=FONT, italic=False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    run.font.name = font
    rpr = run._r.get_or_add_rPr()
    if rpr.find(qn("a:ea")) is None:
        ea = etree.SubElement(rpr, qn("a:ea"))
        ea.set("typeface", font)


def add_text(slide, x, y, w, h, lines, size=20, color=INK, bold=False,
             align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, space_after=5,
             line_spacing=1.15):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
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
    add_text(slide, 0.65, 0.30, 11.9, 0.55, text, size=30, bold=True)
    line = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.65), Inches(0.98), Inches(12.03), Inches(0.012)
    )
    line.fill.solid()
    line.fill.fore_color.rgb = BORDER
    line.line.fill.background()
    line.shadow.inherit = False


def add_page(slide, n):
    add_text(slide, 12.15, 7.12, 0.52, 0.25, str(n), size=10, color=MUTED, align=PP_ALIGN.RIGHT)


def add_notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def add_box(slide, text, x, y, w, h, fill=PALE, line=BORDER, size=17,
            bold=False, color=INK, warm=False):
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    box.fill.solid()
    box.fill.fore_color.rgb = fill
    box.line.color.rgb = WARM_BORDER if warm else line
    box.line.width = Pt(0.75)
    box.shadow.inherit = False
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.06)
    tf.margin_top = tf.margin_bottom = Inches(0.03)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    p.space_after = Pt(0)
    run = p.add_run()
    run.text = text
    set_run(run, size=size, color=color, bold=bold)
    return box


def add_arrow(slide, x, y, w=0.16, h=0.20, color=BLUE2):
    a = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x), Inches(y), Inches(w), Inches(h))
    a.fill.solid()
    a.fill.fore_color.rgb = color
    a.line.fill.background()
    a.shadow.inherit = False


def add_table(slide, rows, x, y, w, h, col_widths=None, font_size=18,
              align=None, header=True):
    table = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(h)).table
    table.horz_banding = False
    if col_widths:
        for i, cw in enumerate(col_widths):
            table.columns[i].width = Inches(cw)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = table.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.07)
            cell.margin_top = cell.margin_bottom = Inches(0.035)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = BLUE if header and r == 0 else (WHITE if r % 2 else PALE)
            p = cell.text_frame.paragraphs[0]
            p.alignment = align[c] if align else (PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER)
            p.space_after = Pt(0)
            run = p.add_run()
            run.text = str(value)
            set_run(run, size=font_size, color=WHITE if header and r == 0 else INK,
                    bold=(header and r == 0))
    return table


def add_bar_chart(slide, x, y, w, h, categories, values, max_value=100,
                  number_format='0.00"%"', title_color=BLUE, horizontal=False, inside=False):
    cd = ChartData()
    cd.categories = categories
    cd.add_series("值", tuple(values))
    chart = slide.shapes.add_chart(
        (XL_CHART_TYPE.BAR_CLUSTERED if horizontal else XL_CHART_TYPE.COLUMN_CLUSTERED), Inches(x), Inches(y), Inches(w), Inches(h), cd
    ).chart
    chart.has_legend = False
    chart.has_title = False
    chart.font.name = FONT
    chart.font.size = Pt(15)
    chart.font.color.rgb = title_color
    plot = chart.plots[0]
    plot.gap_width = 70
    plot.vary_by_categories = False
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.number_format = number_format
    labels.number_format_is_linked = False
    labels.position = XL_LABEL_POSITION.INSIDE_END if inside else XL_LABEL_POSITION.OUTSIDE_END
    labels.font.size = Pt(15)
    labels.font.color.rgb = WHITE if inside else INK
    plot.series[0].format.fill.solid()
    plot.series[0].format.fill.fore_color.rgb = BLUE2
    chart.value_axis.minimum_scale = 0
    chart.value_axis.maximum_scale = max_value
    chart.value_axis.has_major_gridlines = True
    chart.value_axis.major_gridlines.format.line.color.rgb = GRID
    chart.value_axis.major_gridlines.format.line.width = Pt(0.5)
    chart.value_axis.tick_labels.font.size = Pt(15)
    chart.category_axis.tick_labels.font.size = Pt(15)
    chart.value_axis.format.line.color.rgb = BORDER
    chart.category_axis.format.line.color.rgb = BORDER
    return chart


def add_image(slide, path, x, y, w):
    pic = slide.shapes.add_picture(str(path), Inches(x), Inches(y), width=Inches(w))
    pic.line.color.rgb = BORDER
    pic.line.width = Pt(0.75)
    pic.shadow.inherit = False
    return pic


def add_connector(slide, x1, y1, x2, y2):
    c = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2)
    )
    c.line.color.rgb = BLUE2
    c.line.width = Pt(1.2)
    return c


def add_cover_graph(slide):
    nodes = {
        "complexity": (8.95, 1.55, 1.25, "复杂度\n分析"),
        "array": (9.10, 3.05, 1.50, "顺序表\n与数组"),
        "stack": (11.35, 2.25, 1.10, "栈"),
        "queue": (10.95, 4.15, 1.10, "队列"),
        "tree": (8.25, 3.95, 1.10, "树"),
    }
    def center(key):
        x, y, d, _ = nodes[key]
        return x + d / 2, y + d / 2
    for a, b in [("complexity", "array"), ("array", "stack"), ("array", "queue"), ("array", "tree")]:
        x1, y1 = center(a); x2, y2 = center(b)
        add_connector(slide, x1, y1, x2, y2)
    for key, (x, y, d, label) in nodes.items():
        oval = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
        oval.fill.solid()
        oval.fill.fore_color.rgb = PALE2
        oval.line.color.rgb = BLUE2
        oval.line.width = Pt(1.2)
        oval.shadow.inherit = False
        tf = oval.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Inches(0.01)
        tf.margin_top = tf.margin_bottom = Inches(0.01)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        run = p.add_run()
        run.text = label
        set_run(run, size=13.5, color=BLUE, bold=True)


prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
prs.core_properties.title = "错因验证与自适应复习系统"
prs.core_properties.subject = "从错题溯源到可验证的学习证据"
prs.core_properties.author = "刘慧剑"

def blank():
    return prs.slides.add_slide(prs.slide_layouts[6])

# ================================================================ 1 封面
s = blank()
s.background.fill.solid(); s.background.fill.fore_color.rgb = WHITE
add_text(s, 0.90, 1.30, 7.1, 1.05, "错因验证与自适应复习系统", size=34, bold=True)
add_text(s, 0.93, 2.28, 7.0, 0.55, "从错题溯源到可验证的学习证据", size=20, color=BLUE)
line = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.93), Inches(2.95), Inches(1.9), Inches(0.04))
line.fill.solid(); line.fill.fore_color.rgb = BLUE2; line.line.fill.background(); line.shadow.inherit = False
add_text(s, 0.93, 3.24, 7.0, 1.35, [
    ("AI 智能应用实践课程项目", {"size": 20, "color": BLUE}),
    ("答辩人：刘慧剑", {"size": 18, "color": MUTED}),
    ("2026 年 12 月", {"size": 18, "color": MUTED}),
], space_after=7)
add_cover_graph(s)
add_notes(s, "各位老师好，我是刘慧剑。我汇报的课程项目是错因验证与自适应复习系统。它从错题溯源出发，进一步验证错误解释，并把验证结果接回复习安排。")

# ================================================================ 2 背景与目标
s = blank(); add_title(s, "项目背景与目标"); add_page(s, 2)
add_text(s, 0.65, 1.25, 5.8, 0.4, "学习中的问题", size=22, bold=True, color=BLUE)
add_text(s, 0.65, 1.80, 5.75, 3.4, [
    "•  错题本通常只保存题目和答案，难以解释错误原因。",
    "•  仅凭相似度给出的知识点只是候选，缺少验证。",
    "•  复习内容和时间多凭个人感觉，缺少掌握度依据。",
], size=20, space_after=16, line_spacing=1.25)
add_text(s, 6.95, 1.25, 5.4, 0.4, "项目目标", size=22, bold=True, color=BLUE)
add_text(s, 6.95, 1.80, 5.45, 3.4, [
    "•  识别并关联知识点，提出候选错因。",
    "•  用对照题、反例、迁移题和延时复测验证解释。",
    "•  将验证结果接入每日复习，形成学习闭环。",
], size=20, space_after=16, line_spacing=1.25)
add_text(s, 0.65, 5.80, 11.8, 0.8,
         "例如：顺序表删除题，系统不仅定位相关知识点，还通过改变删除位置区分可能的错误解法。",
         size=20, color=INK)
add_notes(s, "传统错题本主要解决保存问题，学生仍然需要自己判断错在哪个知识点、为什么错、什么时候复习。我们希望系统完成题目识别和知识点关联，提出候选错因，再用对照题、反例、迁移题和延时复测验证。以顺序表删除题为例，改变删除位置可以区分不同算法解释，而不是只给一个相似知识点。")

# ================================================================ 3 系统整体设计
s = blank(); add_title(s, "系统整体设计"); add_page(s, 3)
flows = [
    ("错题录入", "图片 / 文本"),
    ("识别与定位", "OCR / 检索"),
    ("图谱溯源", "先修路径"),
    ("错因验证", "对照 / 反例"),
    ("迁移与复测", "新题 / 延时"),
    ("复习安排", "FSRS / BKT"),
]
for i, (head, sub) in enumerate(flows):
    x = 0.65 + i * 1.98
    warm = i in (1, 3)
    add_box(s, f"{head}\n{sub}", x, 1.55, 1.82, 1.55,
            fill=WARM if warm else PALE,
            line=WARM_BORDER if warm else BORDER,
            size=16, warm=warm)
    if i < len(flows) - 1:
        add_arrow(s, x + 1.84, 2.22)
add_text(s, 0.65, 3.65, 11.8, 0.45,
         "橙色步骤可使用模型；模型不可用时由规则接替；OCR 与数值复算留在本地。",
         size=18, color=MUTED)
add_text(s, 0.65, 4.70, 11.8, 1.35, [
    ("输入：题目图片或文本；输出：可验证的错因解释与复习任务。", {"size": 20}),
    ("本地负责 OCR、检索、图谱排序、表达式校验与排期；模型负责理解、题型草案和文本评分。", {"size": 20, "color": BLUE}),
], space_after=10, line_spacing=1.25)
add_notes(s, "系统流程分为六步：录入题目；完成文字和公式识别并定位知识点；沿知识图谱回溯先修关系；用对照题、反例等验证错因；通过迁移题和延时复测确认是否真正掌握；最后接入 FSRS、BKT 和先修约束。模型参与题目理解、扩展题型草案和文本评分，检索、图谱排序、数值复算和排期由本地程序完成。")

# ================================================================ 4 核心技术
s = blank(); add_title(s, "核心技术"); add_page(s, 4)
techs = [
    ("可验证的错因诊断",
     ["数值题由本地公式复算或核对两组参考答案；", "文本题按分阶段评分要点判断并双次复核。"]),
    ("知识图谱与混合检索",
     ["字符向量、BM25、语义与图扩展经 RRF 融合；", "沿先修关系回溯并排序候选薄弱点。"]),
    ("个性化复习计划",
     ["FSRS 估计记忆状态，BKT 更新掌握度；", "先修约束决定复习顺序，过程保留版本。"]),
]
for i, (head, body) in enumerate(techs):
    y = 1.25 + i * 1.62
    add_text(s, 0.65, y, 7.55, 0.4, f"{i + 1}　{head}", size=21, bold=True, color=BLUE)
    add_text(s, 1.05, y + 0.42, 7.1, 0.85, body, size=20, color=INK, line_spacing=1.2)
add_image(s, ASSETS / "tech_graph.png", 8.65, 1.55, 3.85)
add_notes(s, "技术部分有三点。第一，错因诊断强调可验证：数值题由本地公式独立复算，没有本地规则的题型需要两组不同参数的参考答案；文本题按原题、对照题、迁移题分别评分，并要求逐条给出依据，再进行第二次复核。第二，检索和溯源仍然使用字符向量、BM25、语义检索和图扩展，用 RRF 融合，再沿先修关系排序候选薄弱点。第三，复习安排同时使用 FSRS 和 BKT，前者估计记忆状态，后者更新掌握度，并受先修关系约束。已经开始的一轮验证会固定当时的题型版本，编辑或回退不影响本轮。")

# ================================================================ 5 系统演示
s = blank(); add_title(s, "系统演示"); add_page(s, 5)
add_text(s, 0.65, 1.14, 11.9, 0.36, "案例：顺序表删除操作", size=18, color=MUTED)
labels = ["1　录入与识别", "2　错因验证", "3　复习计划"]
images = [("demo_capture.png", 645, 480), ("demo_verify_crop.png", 750, 560), ("demo_review.png", 1345, 925)]
for i, (name, pw, ph) in enumerate(images):
    x = 0.65 + i * 4.0
    add_text(s, x, 1.55, 3.8, 0.35, labels[i], size=20, bold=True, color=BLUE)
    add_image(s, ASSETS / name, x, 1.98, 3.80)
add_text(s, 0.65, 5.18, 3.8, 0.8, "题干、公式和知识点候选", size=18, color=MUTED)
add_text(s, 4.65, 5.18, 3.8, 0.8, "只改一个条件，区分错误解法", size=18, color=MUTED)
add_text(s, 8.65, 5.18, 3.8, 0.8, "今日复习任务与推荐题目", size=18, color=MUTED)
add_notes(s, "演示使用同一道顺序表删除题。先看录入结果，系统识别题干、三个公式和知识点候选，并给出错因类型和参考答案。再看错因验证：先提交 4000，系统把删除位置从第 1 个改为第 2 个，用对照题区分可能的解法，随后进入迁移题和延时复测。最后看复习计划，这道题进入今日任务，系统同时给出预计时间和开始按钮。三个界面来自同一道题，不是把不同案例拼在一起。")

# ================================================================ 6 实验结果
s = blank(); add_title(s, "实验结果"); add_page(s, 6)
add_text(s, 0.65, 1.16, 3.8, 0.4, "知识点检索（%）", size=21, bold=True, color=BLUE)
add_text(s, 0.65, 1.57, 3.8, 0.35, "170 条种子题查询，BGE 后端", size=15, color=MUTED)
add_bar_chart(s, 0.55, 1.95, 3.95, 2.55, ["R@1", "R@3", "R@5"], [77.65, 96.47, 98.24], number_format='0.00', horizontal=True, inside=True)
add_text(s, 4.55, 1.16, 3.8, 0.4, "溯源排序（%）", size=21, bold=True, color=BLUE)
add_text(s, 4.55, 1.57, 3.8, 0.35, "5,000 例合成案例", size=15, color=MUTED)
add_bar_chart(s, 4.45, 1.95, 3.95, 2.55,
              ["直接知识点", "最低掌握度", "路径排序"], [24.84, 53.58, 63.14], number_format='0.00', horizontal=True, inside=True)
add_text(s, 4.55, 4.65, 3.8, 0.35, "路径排序 Top-3：95.24%", size=17, color=INK)
add_text(s, 8.45, 1.16, 3.8, 0.4, "复习模拟", size=21, bold=True, color=BLUE)
add_text(s, 8.45, 1.57, 3.8, 0.35, "90 天 × 100 个随机种子", size=15, color=MUTED)
rows = [
    ["策略", "平均复习次数", "最终掌握度"],
    ["固定间隔", "168.00", "97.02%"],
    ["双通道", "83.42", "98.52%"],
]
add_table(s, rows, 8.45, 1.98, 3.65, 1.65, col_widths=[1.0, 1.45, 1.2], font_size=15)
add_text(s, 8.45, 3.95, 3.65, 0.9, "双通道：FSRS + BKT + 先修约束", size=17, color=INK, line_spacing=1.25)
add_text(s, 0.65, 6.10, 11.8, 0.7,
         "均为离线评测：检索查询来自种子题，溯源为合成案例，复习为模拟；不代表真实教学效果。",
         size=18, color=MUTED)
add_notes(s, "检索实验使用 170 条种子题查询，Recall@1、3、5 分别是 77.65、96.47 和 98.24。溯源实验使用 5,000 例合成案例，直接知识点的 Top-1 是 24.84，最低掌握度方法是 53.58，路径排序提高到 63.14，Top-3 是 95.24。复习模拟使用 90 天、100 个随机种子，固定间隔平均复习 168 次，双通道降到 83.42 次，最终掌握度从 97.02 提高到 98.52。这三组都是离线评测，合成数据不能代表真实教学效果。")

# ================================================================ 7 技术难点
s = blank(); add_title(s, "技术难点与解决方案"); add_page(s, 7)
add_text(s, 0.65, 1.25, 5.8, 0.45, "模型生成题型不可靠", size=22, bold=True, color=BLUE)
add_text(s, 0.65, 1.80, 5.65, 2.9, [
    "困难：模型可能编造公式、漏掉条件，或只通过一组样例。",
    "处理：本地解析受限表达式；已知题型独立复算，其他题型要求两组参考答案；条件或模板不符即拒绝。",
], size=20, space_after=14, line_spacing=1.3)
add_text(s, 6.95, 1.25, 5.4, 0.45, "文本评分标准不统一", size=22, bold=True, color=BLUE)
add_text(s, 6.95, 1.80, 5.35, 2.9, [
    "困难：三道题共用一套标准，评分容易只看结论。",
    "处理：三道题分别保存参考答案和评分要点；按当前题评分、要求答案原文依据，两次不一致则降级。",
], size=20, space_after=14, line_spacing=1.3)
add_notes(s, "新版主要解决两个可靠性问题。第一，模型生成的数值题型不能自证正确：系统用受限表达式解析，已知题型由本地公式独立复算，其他题型要求两组不同参数的参考答案，并检查模板和原题条件。第二，文本评分不再让三道题共用一套标准：原题、对照题和迁移题分别保存参考答案和评分要点，模型按当前题评分，必须给出答案原文依据；两次评分不一致就降级为需复核。")

# ================================================================ 8 总结与展望
s = blank(); add_title(s, "项目总结与展望"); add_page(s, 8)
add_text(s, 0.65, 1.25, 5.7, 0.4, "已完成", size=22, bold=True, color=BLUE)
add_text(s, 0.65, 1.78, 5.65, 3.8, [
    "•  实现错题录入、识别、知识点匹配与图谱溯源。",
    "•  实现数值与文本错因验证，以及对照、迁移和延时复测。",
    "•  将验证结果接入 FSRS/BKT 复习安排。",
    "•  动态题型支持核对、版本历史和模型调用缓存。",
    "•  模型或网络不可用时，保留本地 OCR、检索、复算和排期能力。",
], size=19, space_after=10, line_spacing=1.3)
add_text(s, 6.85, 1.25, 5.5, 0.4, "不足与后续", size=22, bold=True, color=BLUE)
add_text(s, 6.85, 1.78, 5.45, 3.8, [
    "•  文本评分仍依赖模型，需要人工复核。",
    "•  当前实验以构造与合成案例为主，实际教学效果仍需验证。",
    "•  自动知识点审核和跨课程先修仍需完善。",
], size=20, space_after=14, line_spacing=1.3)
add_text(s, 0.65, 5.95, 11.8, 0.4,
         "项目成员：刘慧剑、刘凯琛、李林肖；共同完成设计、实现与测试。",
         size=18, color=MUTED)
add_text(s, 0.65, 6.55, 11.8, 0.4, "谢谢各位老师", size=20, color=INK)
add_notes(s, "项目已经形成从错题录入、知识定位、图谱溯源，到错因验证、迁移复测和复习安排的闭环。数值题可以独立复算或核对两组参考答案，文本题按三个阶段分别评分并做第二次复核；动态题型还支持版本历史和模型调用缓存。不足是文本评分仍依赖模型，实际教学效果还需要后续验证，自动知识点审核和跨课程先修也仍需完善。我的汇报到这里，谢谢各位老师。")

# ================================================================ 9 备用1 详细架构
s = blank(); add_title(s, "系统详细架构"); add_page(s, 9)
for label, yy in [("前端", 1.38), ("接入", 2.18), ("核心", 3.13), ("本地能力", 4.42), ("数据", 5.72)]:
    add_text(s, 0.65, yy, 0.82, 0.35, label, size=13, bold=True, color=MUTED, anchor=MSO_ANCHOR.MIDDLE)
add_box(s, "Web：概览 / 录入 / 题库 / 错因验证 / 文本评分 / 图谱 / 复习 / 报告",
        1.65, 1.30, 9.0, 0.55, fill=PALE2, size=14)
for i, text in enumerate(["登录码与会话", "档案目录隔离", "AI API 令牌", "来源校验与限流"]):
    add_box(s, text, 1.65 + i * 2.31, 2.05, 2.18, 0.55, fill=WHITE, size=12.5)
for i, text in enumerate(["录入 / OCR", "理解", "检索", "溯源", "验证 / 评分", "排期 / 报告"]):
    add_box(s, text, 1.65 + i * 1.50, 2.98, 1.38, 0.92, fill=PALE2, size=13.5, bold=True)
for i, text in enumerate(["RapidOCR", "rapid-latex-ocr", "BGE / fastText", "BM25 / 字符向量", "FSRS / BKT", "规则 / 表达式复算"]):
    add_box(s, text, 1.65 + i * 1.50, 4.25, 1.38, 1.0, fill=WHITE, size=12.5)
for i, text in enumerate(["SQLite：题库 / 图谱 / 进度 / 题型", "上传图片与导入文件", "本地模型权重", "系统凭据库"]):
    add_box(s, text, 1.65 + i * 2.31, 5.55, 2.18, 0.72, fill=PALE, size=12)
add_box(s, "可选外部\nLLM API\n公开资料检索", 10.90, 1.98, 1.75, 3.40, fill=WHITE, size=12.5)

# ================================================================ 10 备用2 检索消融
s = blank(); add_title(s, "混合检索与消融"); add_page(s, 10)
routes = [
    ["路由", "权重", "作用"],
    ["字符向量", "0.80", "字符 n-gram 与哈希"],
    ["BM25", "1.20", "名称、别名、描述词项"],
    ["图扩展", "0.55", "从锚点补祖先"],
    ["BGE 语义", "0.85", "本地句向量相似度"],
]
add_table(s, routes, 0.65, 1.30, 6.0, 2.55, col_widths=[1.25, 0.9, 3.85], font_size=15)
add_text(s, 0.65, 4.15, 5.9, 0.55, "RRF 融合，k=60；名称命中加分不超过 0.025。", size=16, color=MUTED)
rows = [
    ["配置", "R@1", "R@3", "R@5", "MRR"],
    ["四路全开", "0.7765", "0.9647", "0.9824", "0.8688"],
    ["仅 BM25", "0.7765", "0.9647", "0.9765", "0.8674"],
    ["去 BM25", "0.7412", "0.8882", "0.9647", "0.8259"],
    ["去图扩展", "0.7765", "0.9824", "0.9882", "0.8740"],
    ["去语义", "0.7882", "0.9529", "0.9765", "0.8716"],
    ["去字符", "0.7529", "0.9588", "0.9882", "0.8610"],
]
add_table(s, rows, 0.65, 4.95, 11.7, 2.0, col_widths=[2.1, 2.35, 2.35, 2.35, 2.35], font_size=14)

# ================================================================ 11 备用3 溯源
s = blank(); add_title(s, "溯源排序"); add_page(s, 11)
add_text(s, 0.65, 1.25, 7.2, 0.55,
         "score = (1 − m)^0.8 · w^0.8 · λ^d · s\n        · (1 + 0.18 · min(e, 4))",
         size=18, bold=True)
add_text(s, 0.65, 2.05, 7.2, 1.55,
         "m：掌握度　w：路径强度　d：深度　λ：按错因类型取的深度衰减　s：直接点折扣　e：近 30 天错误数\n"
         "候选按分数排序，深度最多 4；softmax 温度 T=0.11 得到展示用相对权重。",
         size=15, color=MUTED, line_spacing=1.35)
rows = [
    ["方法", "Top-1", "Top-3", "MRR"],
    ["直接知识点", "24.84%", "—", "—"],
    ["最低掌握度", "53.58%", "—", "—"],
    ["路径排序", "63.14%", "95.24%", "0.7882"],
]
add_table(s, rows, 8.05, 1.30, 4.6, 2.3, col_widths=[1.5, 1.1, 1.0, 1.0], font_size=14)
add_text(s, 7.55, 4.0, 4.9, 1.55,
         "5,000 例合成案例；T=0.11；NLL 1.02350→1.01720；ECE 0.08425→0.08202。\n"
         "排序是启发式权重，合成标签与公式同源，不是概率模型",
         size=14, color=MUTED, line_spacing=1.35)

# ================================================================ 12 备用4 错因验证与模型边界
s = blank(); add_title(s, "错因验证与模型边界"); add_page(s, 12)
add_text(s, 0.65, 1.25, 5.8, 0.4, "数值题", size=22, bold=True, color=BLUE)
add_text(s, 0.65, 1.80, 5.65, 3.4, [
    "•  五类已知公式由本地独立复算。",
    "•  其他扩展题型至少核对两组不同参数的参考答案。",
    "•  检查原题数字、单位、限制条件和模板。",
    "•  已开始的练习固定当时的题型版本。",
], size=20, space_after=14, line_spacing=1.3)
add_text(s, 6.95, 1.25, 5.4, 0.4, "文本题", size=22, bold=True, color=BLUE)
add_text(s, 6.95, 1.80, 5.35, 3.4, [
    "•  原题、对照题、迁移题各自保存参考答案和评分要点。",
    "•  按当前题评分，逐条要点要求给出答案原文依据。",
    "•  两次评分结论不一致时降级为无法判断。",
    "•  文本评分不更新知识点掌握度，也不写入 BKT。",
], size=20, space_after=14, line_spacing=1.3)
add_text(s, 0.65, 5.85, 11.8, 0.55,
         "模型负责提出题目与解释，本地程序负责校验、流程状态和版本；模型结论保留人工复核空间。",
         size=20, color=INK)

OUT.parent.mkdir(parents=True, exist_ok=True)
prs.save(OUT)
print(OUT)
