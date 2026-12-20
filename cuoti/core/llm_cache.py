# -*- coding: utf-8 -*-
"""模型结果的本地缓存。缓存键包含题目、题型定义和提示词版本。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta


def make_key(namespace: str, payload) -> str:
    raw = json.dumps(
        {"namespace": namespace, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get(conn, key: str, max_age_days: int = 7):
    row = conn.execute("SELECT payload, created FROM llm_cache WHERE cache_key=?", (key,)).fetchone()
    if not row:
        return None
    try:
        created = datetime.fromisoformat(row["created"])
        if created < datetime.now() - timedelta(days=max_age_days):
            return None
        return json.loads(row["payload"])
    except (ValueError, TypeError, json.JSONDecodeError):
        return None


def put(conn, key: str, value) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO llm_cache(cache_key, payload, created) VALUES(?,?,?)",
        (
            key,
            json.dumps(value, ensure_ascii=False),
            datetime.now().isoformat(sep=" ", timespec="seconds"),
        ),
    )
    conn.commit()
