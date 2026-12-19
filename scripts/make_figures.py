# -*- coding: utf-8 -*-
"""生成中期报告插图：系统架构、溯源链、评测对比。"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "assets"
OUT.mkdir(parents=True, exist_ok=True)

FONT = r"C:\Windows\Fonts\msyh.ttc"
FONT_B = r"C:\Windows\Fonts\msyhbd.ttc"


def f(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = FONT_B if bold else FONT
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def center_text(d: ImageDraw.ImageDraw, box, text: str, font, fill, line_gap=6):
    x0, y0, x1, y1 = box
    lines = text.split("\n")
    heights = [d.textbbox((0, 0), ln, font=font)[3] for ln in lines]
    total = sum(heights) + line_gap * (len(lines) - 1)
    y = (y0 + y1 - total) / 2
    for ln, h in zip(lines, heights):
        w = d.textlength(ln, font=font)
        d.text(((x0 + x1 - w) / 2, y), ln, font=font, fill=fill)
        y += h + line_gap


def rounded(d, box, r, fill, outline, width=2):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def arrow_down(d, x, y0, y1, color="#94a3b8"):
    d.line([(x, y0), (x, y1 - 8)], fill=color, width=2)
    d.polygon([(x - 6, y1 - 9), (x + 6, y1 - 9), (x, y1)], fill=color)


def architecture():
    W, H = 1600, 900
    img = Image.new("RGB", (W, H), "#f7f9fc")
    d = ImageDraw.Draw(img)
    # 顶部标题
    d.text((60, 34), "错题溯源 · 四层系统架构", font=f(34, True), fill="#0f172a")
    d.text((60, 78), "采集 → 理解 → 知识关联 → 个性化输出，复习结果反哺下一轮采集",
           font=f(20), fill="#64748b")

    layers = [
        ("输入层", "01", "#0ea5e9", "#e0f2fe", [
            ("多模态采集", "拍照 / 相册导入\n原图保留"),
            ("图像质检", "清晰度（拉普拉斯方差）\n亮度 / 分辨率"),
            ("文本识别", "PaddleOCR\n手写 / 印刷"),
            ("公式识别", "LaTeX-OCR / Nougat\n$...$ 结构化"),
        ]),
        ("理解层", "02", "#6366f1", "#e0e7ff", [
            ("LLM 适配器", "DeepSeek / OpenAI\nJSON Schema"),
            ("离线规则引擎", "无 Key 自动降级\n可解释线索"),
            ("知识点抽取", "三路召回\n置信度排序"),
            ("错因分类", "概念 / 程序 / 计算\n审题 / 策略 / 表达"),
        ]),
        ("知识层", "03", "#8b5cf6", "#ede9fe", [
            ("知识图谱 DAG", "69 节点 / 98 条先修边\n边权 = 依赖强度"),
            ("向量索引", "字符 n-gram 哈希\nL2 归一化"),
            ("关键词检索", "BM25\n中文二元/三元组"),
            ("混合检索", "图扩展 + RRF\nk = 60"),
        ]),
        ("输出层", "04", "#f59e0b", "#fef3c7", [
            ("可解释溯源", "noisy-AND + BKT\n主导缺陷 + 补漏链"),
            ("薄弱诊断", "周报告 / 错因分布\n行动清单"),
            ("复习队列", "FSRS-4.5 + 掌握度\n+ 前置门控"),
            ("闭环回写", "掌握度 / 稳定性\n复习日志"),
        ]),
    ]

    left = 60
    label_w = 120
    box_x0 = left + label_w + 24
    box_w = (W - box_x0 - 60 - 3 * 18) / 4
    y = 130
    row_h = 148
    gap = 44
    for li, (name, num, color, tint, boxes) in enumerate(layers):
        top = y + li * (row_h + gap)
        # 层标签
        rounded(d, (left, top, left + label_w, top + row_h), 14, color, color, 0)
        d.text((left + 18, top + 26), num, font=f(28, True), fill="#ffffff")
        d.text((left + 16, top + 70), name, font=f(26, True), fill="#ffffff")
        # 盒子
        for bi, (title, sub) in enumerate(boxes):
            x0 = box_x0 + bi * (box_w + 18)
            box = (x0, top, x0 + box_w, top + row_h)
            rounded(d, box, 14, tint, color, 2)
            d.rectangle((x0, top + 14, x0 + 5, top + row_h - 14), fill=color)
            d.text((x0 + 22, top + 24), title, font=f(23, True), fill="#0f172a")
            d.multiline_text((x0 + 22, top + 68), sub, font=f(17), fill="#475569", spacing=8)
        # 向下箭头
        if li < len(layers) - 1:
            for bi in range(len(boxes)):
                ax = box_x0 + bi * (box_w + 18) + box_w / 2
                arrow_down(d, ax, top + row_h + 4, top + row_h + gap - 4, color)

    # 反馈回路
    fx = W - 34
    d.line([(W - 52, y + 3 * (row_h + gap) + row_h / 2), (fx, y + 3 * (row_h + gap) + row_h / 2)],
           fill="#94a3b8", width=2)
    d.line([(fx, y + 3 * (row_h + gap) + row_h / 2), (fx, y + row_h / 2)], fill="#94a3b8", width=2)
    d.line([(fx, y + row_h / 2), (W - 52, y + row_h / 2)], fill="#94a3b8", width=2)
    d.polygon([(W - 52, y + row_h / 2 - 6), (W - 52, y + row_h / 2 + 6), (W - 62, y + row_h / 2)],
              fill="#94a3b8")

    d.text((W - 214, 86), "复习结果反哺", font=f(15), fill="#64748b")
    img.save(OUT / "architecture.png")
    print("architecture", OUT / "architecture.png")


def trace_chain():
    W, H = 1500, 430
    img = Image.new("RGB", (W, H), "#fbfcfe")
    d = ImageDraw.Draw(img)
    d.text((40, 28), "二次函数综合题 · 可解释补漏链", font=f(28, True), fill="#0f172a")
    d.text((40, 68), "起点：因式分解（42%） → 配方法 → 二次函数 → 顶点式（主导缺陷） → 综合应用",
           font=f(18), fill="#64748b")

    items = [
        ("因式分解", "掌握度 42%", "补漏起点", "#fb7185", "#fee2e2"),
        ("配方法", "掌握度 36%", "中间先修", "#8b5cf6", "#ede9fe"),
        ("二次函数图象与性质", "掌握度 55%", "中间先修", "#8b5cf6", "#ede9fe"),
        ("二次函数顶点式与最值", "掌握度 44%", "主导缺陷 · 置信 42%", "#f59e0b", "#fef3c7"),
        ("二次函数综合应用", "掌握度 47%", "错题关联点", "#0ea5e9", "#e0f2fe"),
    ]
    n = len(items)
    margin = 40
    gap = 46
    bw = (W - 2 * margin - gap * (n - 1)) / n
    y0 = 150
    bh = 170
    for i, (name, m, role, color, bg) in enumerate(items):
        x0 = margin + i * (bw + gap)
        box = (x0, y0, x0 + bw, y0 + bh)
        rounded(d, box, 16, bg, color, 2)
        d.rectangle((x0 + 16, y0 + 16, x0 + bw - 16, y0 + 42), fill=color)
        # 名称可能较长
        lines = [name] if len(name) <= 8 else [name[:8], name[8:]]
        yy = y0 + 58
        for ln in lines:
            w = d.textlength(ln, font=f(20, True))
            d.text(((x0 + x0 + bw - w) / 2, yy), ln, font=f(20, True), fill="#0f172a")
            yy += 28
        w = d.textlength(m, font=f(17))
        d.text(((x0 + x0 + bw - w) / 2, yy + 6), m, font=f(17), fill="#475569")
        w = d.textlength(role, font=f(14))
        d.text(((x0 + x0 + bw - w) / 2, y0 + bh - 32), role, font=f(14), fill=color)
        if i < n - 1:
            ax0 = x0 + bw + 6
            ax1 = x0 + bw + gap - 6
            ay = y0 + bh / 2
            d.line([(ax0, ay), (ax1 - 7, ay)], fill="#94a3b8", width=3)
            d.polygon([(ax1 - 8, ay - 6), (ax1 - 8, ay + 6), (ax1, ay)], fill="#94a3b8")
            d.text((ax0 + 1, ay - 28), "w=0.85", font=f(12), fill="#94a3b8")

    d.rectangle((40, 360, 44, 396), fill="#fb7185")
    d.text((54, 362), "红色为补漏起点，黄色为主导缺陷，蓝色为错题关联点；边权为图谱依赖强度。",
           font=f(15), fill="#64748b")
    img.save(OUT / "trace_chain.png")
    print("trace_chain", OUT / "trace_chain.png")


def bench_chart():
    W, H = 1500, 520
    img = Image.new("RGB", (W, H), "#ffffff")
    d = ImageDraw.Draw(img)

    # 左：溯源
    ox, oy, pw, ph = 70, 110, 620, 330
    d.text((ox, 40), "根因溯源（80 例模拟学生）", font=f(24, True), fill="#0f172a")
    bars = [("本文 Top-1", 60.0, "#0ea5e9"), ("本文 Top-3", 96.3, "#14b8a6"),
            ("直接知识点", 48.8, "#94a3b8"), ("最低掌握度", 27.5, "#cbd5e1")]
    maxv = 100
    bar_w = 130
    gapx = (pw - bar_w * len(bars)) / (len(bars) + 1)
    for i, (label, val, color) in enumerate(bars):
        h = val / maxv * ph
        x = ox + gapx + i * (bar_w + gapx)
        d.rounded_rectangle((x, oy + ph - h, x + bar_w, oy + ph), radius=8, fill=color)
        d.text((x + 10, oy + ph - h - 30), f"{val:.1f}%", font=f(20, True), fill="#0f172a")
        w = d.textlength(label, font=f(15))
        d.text((x + (bar_w - w) / 2, oy + ph + 12), label, font=f(15), fill="#475569")
    d.line([(ox + 20, oy + ph), (ox + pw, oy + ph)], fill="#cbd5e1", width=2)
    d.text((ox, oy + ph + 54), "Top-3 96.3%，说明正确根因几乎总能进入候选前三。",
           font=f(15), fill="#64748b")

    # 右：排期
    ox2 = 790
    d.text((ox2, 40), "90 天复习排期模拟（每知识点复习次数）", font=f(24, True), fill="#0f172a")
    bars2 = [("固定间隔", 7.0, "#cbd5e1"), ("纯 FSRS", 3.23, "#94a3b8"),
             ("+掌握度", 3.38, "#a78bfa"), ("双通道", 3.42, "#0ea5e9")]
    maxv2 = 8
    ph2 = 330
    bar_w2 = 120
    gapx2 = (620 - bar_w2 * len(bars2)) / (len(bars2) + 1)
    for i, (label, val, color) in enumerate(bars2):
        h = val / maxv2 * ph2
        x = ox2 + gapx2 + i * (bar_w2 + gapx2)
        d.rounded_rectangle((x, oy + ph2 - h, x + bar_w2, oy + ph2), radius=8, fill=color)
        d.text((x + 10, oy + ph2 - h - 30), f"{val:.2f}", font=f(20, True), fill="#0f172a")
        w = d.textlength(label, font=f(15))
        d.text((x + (bar_w2 - w) / 2, oy + ph2 + 12), label, font=f(15), fill="#475569")
    d.line([(ox2 + 20, oy + ph2), (ox2 + 620, oy + ph2)], fill="#cbd5e1", width=2)
    d.text((ox2, oy + ph2 + 54), "复习量约为固定间隔的 49%，最终掌握度 98.6%。",
           font=f(15), fill="#64748b")

    img.save(OUT / "bench_summary.png")
    print("bench_summary", OUT / "bench_summary.png")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    architecture()
    trace_chain()
    bench_chart()

