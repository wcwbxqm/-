# -*- coding: utf-8 -*-
"""全局配置与路径。"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("CUOTI_DATA_DIR") or BASE_DIR / "data").resolve()
WEB_DIR = BASE_DIR / "web"
DEMO_DIR = DATA_DIR / "demo_images"
DB_PATH = DATA_DIR / "app.db"

# 检索 / 图谱参数
EMBED_BACKEND = os.getenv("EMBED_BACKEND", "auto").lower().strip()
SEMANTIC_MODEL_DIR = Path(os.getenv("SEMANTIC_MODEL_DIR") or BASE_DIR / "data/models/bge-small-zh-v1.5")
EMBED_DIM = 768
RRF_K = 60.0


def setting(key, default, lo, hi):
    value = float(os.environ.get(key, default))
    if not lo <= value <= hi:
        raise ValueError(f"{key} 应在 {lo} 到 {hi} 之间")
    return value


# 排期参数
REVIEW_TARGET = setting("REVIEW_TARGET", 0.90, 0.8, 0.97)  # 目标记忆保留率
FSRS_FACTOR = 19.0 / 81.0  # FSRS-4.5 衰减系数
FSRS_DECAY = -0.5
MIN_INTERVAL = 1.0
MAX_INTERVAL = 180.0

# BKT 参数（Corbett & Anderson, 1995）
BKT_SLIP = setting("BKT_SLIP", 0.10, 0.01, 0.45)
BKT_GUESS = setting("BKT_GUESS", 0.20, 0.01, 0.45)
BKT_LEARN = setting("BKT_LEARN", 0.15, 0, 0.6)

# 前置门控阈值
PREREQ_GATE = setting("PREREQ_GATE", 0.60, 0.4, 0.9)

# 溯源参数
TRACE_DEPTH_DECAY = 0.85  # 每上升一层的路径衰减
TRACE_DIRECT_DISCOUNT = 0.72  # 直接知识点自身的折扣（更强调根因）
TRACE_TOP_K = 5
TRACE_TEMPERATURE = float(os.environ.get("TRACE_TEMPERATURE", "0.12"))


def llm_config() -> dict:
    """大模型配置；兼容 OpenAI / DeepSeek 接口。

    Key 优先级：进程/环境变量 > 系统凭据库（可选兼容旧版本；不读 .env 文件）。
    """
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    if not api_key:
        try:
            from .secret_store import get_llm_key
            api_key = get_llm_key()
        except Exception:
            api_key = ""
    return {
        "base_url": os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1").rstrip("/"),
        "api_key": api_key,
        "model": os.environ.get("LLM_MODEL", "deepseek-chat"),
        "timeout": min(20, max(1, float(os.environ.get("LLM_TIMEOUT", "8")))),
    }
