# -*- coding: utf-8 -*-
"""本机密钥存储：优先使用系统凭据库（Windows Credential Manager / macOS Keychain /
Linux Secret Service），不可用时由调用方回退到环境变量。"""
from __future__ import annotations

SERVICE = "cuoti-trace"
LLM_KEY_NAME = "llm_api_key"


def _keyring():
    try:
        import keyring
        return keyring
    except Exception:
        return None


def get_llm_key() -> str:
    kr = _keyring()
    if kr is None:
        return ""
    try:
        return (kr.get_password(SERVICE, LLM_KEY_NAME) or "").strip()
    except Exception:
        return ""


def set_llm_key(value: str) -> bool:
    kr = _keyring()
    if kr is None:
        return False
    try:
        kr.set_password(SERVICE, LLM_KEY_NAME, value)
        return True
    except Exception:
        return False
