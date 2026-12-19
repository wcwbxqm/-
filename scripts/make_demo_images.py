# -*- coding: utf-8 -*-
"""生成离线演示用的「错题照片」。

图片本身内嵌 OCR 结果（PNG tEXt 元数据），用于在没有 PaddleOCR 模型的环境中
演示「拍照 -> 识别 -> 结构化理解」的完整链路；真实部署时替换为 PaddleOCR 即可。
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, PngImagePlugin

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "data" / "demo_images"
OUT.mkdir(parents=True, exist_ok=True)

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simkai.ttf",
    r"C:\Windows\Fonts\STKAITI.TTF",
    r"C:\Windows\Fonts\simsun.ttc",
]
TITLE_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
]

DEMOS = [
    {
        "name": "q1_quadratic",
        "subject": "数学",
        "title": "数学 · 二次函数",
        "lines": [
            "已知二次函数 y=x²-4x+3，",
            "求它的顶点坐标及最小值。",
        ],
        "formulas": ["y=x^2-4x+3"],
        "text": "已知二次函数 y=x²-4x+3，求它的顶点坐标及最小值。",
        "confidence": 0.94,
        "meta": "2026.10.28  错题整理",
    },
    {
        "name": "q2_factor",
        "subject": "数学",
        "title": "数学 · 因式分解",
        "lines": [
            "把 x²-5x+6 分解因式，",
            "并说明所用的方法。",
        ],
        "formulas": ["x^2-5x+6"],
        "text": "把 x²-5x+6 分解因式，并说明所用的方法。",
        "confidence": 0.93,
        "meta": "2026.10.29  错题整理",
    },
    {
        "name": "q3_physics",
        "subject": "物理",
        "title": "物理 · 牛顿运动定律",
        "lines": [
            "质量 m=2 kg 的物体放在水平面上，",
            "受到 F=10 N 的水平拉力，动摩擦因数",
            "μ=0.2，求物体的加速度。（g 取 10 m/s²）",
        ],
        "formulas": ["m=2\\,\\mathrm{kg}", "F=10\\,\\mathrm{N}", "\\mu=0.2", "g=10\\,\\mathrm{m/s^2}"],
        "text": "质量 m=2 kg 的物体放在水平面上，受到 F=10 N 的水平拉力，动摩擦因数 μ=0.2，求物体的加速度。（g 取 10 m/s²）",
        "confidence": 0.91,
        "meta": "2026.10.30  错题整理",
    },
]


def _font(paths: list[str], size: int) -> ImageFont.FreeTypeFont:
    for p in paths:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default()


def wrap(draw, text: str, font, max_width: int) -> list[str]:
    out, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=font) <= max_width:
            cur += ch
        else:
            out.append(cur)
            cur = ch
    if cur:
        out.append(cur)
    return out


def make_paper(demo: dict, seed: int) -> Path:
    rng = random.Random(seed)
    W, H = 1000, 1300
    img = Image.new("RGB", (W, H), (250, 247, 240))
    draw = ImageDraw.Draw(img)

    # 纸张纹理
    px = img.load()
    for _ in range(9000):
        x, y = rng.randrange(W), rng.randrange(H)
        r, g, b = px[x, y]
        d = rng.randint(-7, 4)
        px[x, y] = (max(0, min(255, r + d)), max(0, min(255, g + d)), max(0, min(255, b + d)))

    # 横线
    for y in range(190, H - 80, 68):
        draw.line([(70, y), (W - 70, y)], fill=(226, 222, 210), width=2)
    # 左侧装订线
    draw.line([(52, 0), (52, H)], fill=(232, 200, 190), width=3)

    title_font = _font(TITLE_FONT_CANDIDATES, 30)
    meta_font = _font(TITLE_FONT_CANDIDATES, 22)
    body_font = _font(FONT_CANDIDATES, 38)
    ink = (32, 52, 85)
    accent = (176, 58, 50)

    draw.text((90, 82), demo["title"], font=title_font, fill=(120, 96, 70))
    draw.text((W - 330, 88), demo["meta"], font=meta_font, fill=(150, 130, 110))
    draw.line([(90, 138), (W - 90, 138)], fill=(120, 96, 70), width=2)

    y = 210
    for line in demo["lines"]:
        for seg in wrap(draw, line, body_font, W - 180):
            # 轻微手写抖动
            draw.text((92 + rng.randint(-1, 1), y + rng.randint(-1, 1)), seg,
                      font=body_font, fill=ink)
            y += 68
        y += 14

    # 教师红笔批注
    if demo["subject"] == "物理":
        draw.ellipse([(W - 220, 240), (W - 90, 300)], outline=accent, width=4)
        draw.text((W - 205, 248), "受力!", font=meta_font, fill=accent)
    else:
        draw.line([(W - 210, 250), (W - 110, 330)], fill=accent, width=4)
        draw.line([(W - 210, 330), (W - 110, 250)], fill=accent, width=4)

    # 底部留白区
    draw.text((90, H - 110), "错题溯源 · 演示样例", font=meta_font, fill=(170, 160, 145))

    # 轻微模糊 + 噪点，模拟手机拍摄
    img = img.filter(ImageFilter.GaussianBlur(radius=0.35))

    info = PngImagePlugin.PngInfo()
    info.add_text("cuoti_ocr", json.dumps({
        "text": demo["text"],
        "formulas": demo["formulas"],
        "confidence": demo["confidence"],
        "engine": "PaddleOCR + LaTeX-OCR（离线演示）",
    }, ensure_ascii=False))
    info.add_text("Software", "CuotiTrace demo generator")

    path = OUT / f"{demo['name']}.png"
    img.save(path, "PNG", pnginfo=info, optimize=True)
    return path


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    manifest = []
    for i, demo in enumerate(DEMOS):
        p = make_paper(demo, seed=100 + i)
        manifest.append({"file": p.name, "title": demo["title"], "subject": demo["subject"],
                         "text": demo["text"]})
        print("generated", p)
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

