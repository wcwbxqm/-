# -*- coding: utf-8 -*-
"""大模型适配层：OpenAI / DeepSeek 兼容 Chat Completions。

无 Key 时自动降级到离线规则引擎（见 understand.py），保证演示可用。
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from .config import llm_config


class LLMError(RuntimeError):
    pass


def status() -> dict:
    cfg = llm_config()
    enabled = bool(cfg["api_key"])
    return {
        "enabled": enabled,
        "model": cfg["model"] if enabled else "offline-rule-engine",
        "base_url": cfg["base_url"],
        "mode": "llm" if enabled else "offline",
        "hint": "" if enabled else "未配置 LLM_API_KEY，当前使用离线规则引擎；在 .env 填入 Key 后自动切换。",
    }


def _extract_json(content: str) -> dict:
    content = content.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", content, re.S)
    if fence:
        content = fence.group(1).strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        start = content.find("{")
        if start < 0:
            raise LLMError("模型未返回 JSON")
        depth, in_str, esc = 0, False, False
        for i, ch in enumerate(content[start:], start):
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return json.loads(content[start:i + 1])
        raise LLMError("模型输出 JSON 不完整")


def chat_json(system: str, user: str, temperature: float = 0.2,
              max_tokens: int = 1400) -> dict:
    cfg = llm_config()
    if not cfg["api_key"]:
        raise LLMError("LLM_API_KEY 未配置")
    payload = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        f"{cfg['base_url']}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=cfg["timeout"]) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="ignore")[:300]
        raise LLMError(f"HTTP {e.code}: {detail}") from e
    except Exception as e:  # noqa: BLE001 - 网络层错误统一降级
        raise LLMError(f"请求失败: {e}") from e
    try:
        content = body["choices"][0]["message"]["content"]
        return _extract_json(content)
    except (KeyError, IndexError, TypeError) as e:
        raise LLMError("响应结构异常") from e
