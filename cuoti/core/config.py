# -*- coding: utf-8 -*-
"""全局配置与路径。"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
WEB_DIR = BASE_DIR / "web"
DEMO_DIR = DATA_DIR / "demo_images"
DB_PATH = DATA_DIR / "app.db"

# 检索 / 图谱参数
EMBED_DIM = 768
RRF_K = 60.0
# auto：本地有 BGE 模型就用语义向量，否则回退字符 n-gram；也可显式设 bge / hash
EMBED_BACKEND = os.environ.get("EMBED_BACKEND", "auto").strip().lower()
SEMANTIC_MODEL_DIR = Path(os.environ.get(
    "SEMANTIC_MODEL_DIR", DATA_DIR / "models" / "bge-small-zh-v1.5"))

# 排期参数（可通过环境变量调整；默认值为固定启发式参数）
REVIEW_TARGET = float(os.environ.get("REVIEW_TARGET", "0.90"))   # 目标记忆保留率
FSRS_FACTOR = 19.0 / 81.0
FSRS_DECAY = -0.5
MIN_INTERVAL = 1.0
MAX_INTERVAL = 180.0

# BKT 参数（Corbett & Anderson, 1995；可通过环境变量覆盖）
BKT_SLIP = float(os.environ.get("BKT_SLIP", "0.10"))
BKT_GUESS = float(os.environ.get("BKT_GUESS", "0.20"))
BKT_LEARN = float(os.environ.get("BKT_LEARN", "0.15"))

# 前置门控阈值
PREREQ_GATE = float(os.environ.get("PREREQ_GATE", "0.60"))

# 溯源参数
TRACE_DEPTH_DECAY = 0.85       # 每上升一层的路径衰减
TRACE_DIRECT_DISCOUNT = 0.72   # 直接知识点自身的折扣（更强调根因）
TRACE_TOP_K = 5


def load_env() -> None:
    """读取项目根目录 .env（不覆盖已有环境变量）。"""
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def llm_config() -> dict:
    """大模型配置；兼容 OpenAI / DeepSeek 接口。"""
    return {
        "base_url": os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1").rstrip("/"),
        "api_key": os.environ.get("LLM_API_KEY", ""),
        "model": os.environ.get("LLM_MODEL", "deepseek-chat"),
        "timeout": float(os.environ.get("LLM_TIMEOUT", "40")),
    }

