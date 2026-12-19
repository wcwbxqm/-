# -*- coding: utf-8 -*-
"""图像/文本采集：图像质检 + OCR + 文本中的公式片段提取。

当前实现：RapidOCR（PP-OCR 的 ONNX 版本，Du et al., 2020）识别印刷/手写文本，
再从识别文本中提取公式片段；没有接入视觉大模型，也没有完整公式 OCR。
LaTeX-OCR / Nougat 属于后续可选方向，当前复杂公式需要人工校正。

本仓库在无 GPU、无 OCR 模型的环境下提供两条可演示路径：
1) 图片内嵌识别结果（PNG tEXt 元数据，由 scripts/make_demo_images.py 生成）；
2) 手动输入题干（UI 支持边看原图边校正）。
默认使用 RapidOCR（pip install -r requirements-ocr.txt）；也保留 PaddleOCR 适配器。
"""
from __future__ import annotations

import io
import json
import os

import numpy as np

from .text import extract_math_spans, normalize

try:
    from PIL import Image
except Exception:  # pragma: no cover - Pillow 属于环境内置依赖
    Image = None


def _quality(img) -> dict:
    gray = img.convert("L")
    # 控制计算量：长边缩到 800
    if max(gray.size) > 800:
        ratio = 800.0 / max(gray.size)
        gray = gray.resize((max(1, int(gray.width * ratio)), max(1, int(gray.height * ratio))))
    arr = np.asarray(gray, dtype=np.float32)
    if arr.size < 16:
        return {"score": 0.3, "brightness": 0.0, "blur": 0.0, "level": "low"}
    # 4 邻域拉普拉斯方差（清晰度）
    lap = (4 * arr[1:-1, 1:-1] - arr[:-2, 1:-1] - arr[2:, 1:-1]
           - arr[1:-1, :-2] - arr[1:-1, 2:])
    blur = float(lap.var())
    brightness = float(arr.mean())
    blur_score = min(1.0, blur / 500.0)
    bright_score = 1.0 - min(1.0, abs(brightness - 128) / 128.0)
    score = round(0.55 * blur_score + 0.25 * bright_score + 0.20 * min(1.0, max(img.size) / 1600), 3)
    level = "high" if score >= 0.65 else ("medium" if score >= 0.4 else "low")
    return {"score": score, "brightness": round(brightness, 1),
            "blur": round(blur, 1), "level": level}


def _embedded_ocr(info: dict) -> dict | None:
    raw = info.get("cuoti_ocr") or info.get("CUOTI_OCR")
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


_RAPID_ENGINE = None


def _rapid_ocr(img) -> dict | None:
    """本地 CPU OCR：RapidOCR（PP-OCR 模型的 ONNX 版本）。"""
    global _RAPID_ENGINE
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore
    except Exception:
        return None
    try:
        if _RAPID_ENGINE is None:
            _RAPID_ENGINE = RapidOCR()
        result, _ = _RAPID_ENGINE(np.asarray(img))
        lines, scores = [], []
        for item in result or []:
            if len(item) < 3:
                continue
            text = str(item[1] or "").strip()
            if text:
                lines.append(text)
                scores.append(float(item[2] or 0))
        if not lines:
            return None
        return {
            "text": "\n".join(lines),
            "confidence": round(sum(scores) / len(scores), 3) if scores else 0.75,
            "engine": "rapidocr",
        }
    except Exception:
        return None


def _paddle_ocr(img) -> dict | None:
    if os.environ.get("ENABLE_PADDLEOCR", "0") != "1":
        return None
    try:
        from paddleocr import PaddleOCR  # type: ignore
    except Exception:
        return None
    try:
        engine = PaddleOCR(use_angle_cls=True, lang="ch", show_log=False)
        result = engine.ocr(np.asarray(img), cls=True)
        lines = []
        for page in result or []:
            for item in page or []:
                text = item[1][0] if len(item) > 1 and item[1] else ""
                if text:
                    lines.append(text)
        return {"text": "\n".join(lines), "confidence": 0.85, "engine": "paddleocr"}
    except Exception:
        return None




def analyze(image_bytes: bytes | None, manual_text: str = "") -> dict:
    """返回图像质检 + 识别结果 + 流水线步骤。"""
    steps = []
    result = {
        "text": normalize(manual_text),
        "formulas": [],
        "confidence": 1.0 if manual_text else 0.0,
        "engine": "manual" if manual_text else "unknown",
        "quality": None,
        "warnings": [],
        "steps": steps,
    }

    if image_bytes:
        try:
            img = Image.open(io.BytesIO(image_bytes))
            img.load()
        except Exception:
            result["warnings"].append("图片无法解析，请更换 JPG/PNG 格式")
            steps.append({"name": "图像质检", "status": "error", "detail": "解码失败"})
            return result

        quality = _quality(img)
        result["quality"] = quality
        steps.append({
            "name": "图像质检",
            "status": "ok" if quality["level"] != "low" else "warn",
            "detail": f"清晰度分值 {quality['score']:.2f}，亮度 {quality['brightness']:.0f}",
        })
        if quality["level"] == "low":
            result["warnings"].append("图片偏模糊或偏暗，建议重拍；系统已保留原图以便人工校正")

        rapid = _rapid_ocr(img)
        if rapid:
            result["text"] = normalize(rapid["text"] + ("\n" + manual_text if manual_text else ""))
            result["confidence"] = rapid["confidence"]
            result["engine"] = "rapidocr"
            steps.append({"name": "文本识别", "status": "ok",
                          "detail": f"RapidOCR 置信度 {rapid['confidence']:.2f}"})
            steps.append({"name": "公式识别", "status": "ok",
                          "detail": f"还原 {len(extract_math_spans(result['text']))} 处公式/符号"})
        else:
            paddle = _paddle_ocr(img)
            if paddle:
                result["text"] = normalize(paddle["text"] + ("\n" + manual_text if manual_text else ""))
                result["confidence"] = paddle["confidence"]
                result["engine"] = paddle["engine"]
                steps.append({"name": "文本识别", "status": "ok",
                              "detail": f"PaddleOCR 置信度 {paddle['confidence']:.2f}"})
            else:
                embedded = _embedded_ocr(getattr(img, "info", {}) or {})
                if embedded:
                    result["text"] = normalize(embedded.get("text", "") or manual_text)
                    result["formulas"] = embedded.get("formulas") or extract_math_spans(result["text"])
                    result["confidence"] = float(embedded.get("confidence", 0.9))
                    result["engine"] = embedded.get("engine", "demo-ocr")
                    steps.append({"name": "文本识别", "status": "ok",
                                  "detail": f"{result['engine']} · 置信度 {result['confidence']:.2f}"})
                else:
                    steps.append({"name": "文本识别", "status": "warn",
                                  "detail": "OCR 未读到文字，请在右侧手动校对题干"})
            if not result["text"]:
                result["warnings"].append("OCR 未读到文字：可手动粘贴题干，或换一张更清晰的照片")

        result["image_size"] = f"{img.width}×{img.height}"
        result["format"] = img.format or "PNG"

    if result["text"]:
        spans = extract_math_spans(result["text"])
        if spans and not result["formulas"]:
            result["formulas"] = spans
        if not result["formulas"]:
            formula_lines = [ln for ln in result["text"].splitlines() if any(c in ln for c in "=^\\")]
            result["formulas"] = formula_lines[:4]

    steps.append({
        "name": "结构化解析",
        "status": "ok" if result["text"] else "pending",
        "detail": f"文本 {len(result['text'])} 字 · 公式 {len(result['formulas'])} 处",
    })
    return result
