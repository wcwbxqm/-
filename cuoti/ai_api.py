# -*- coding: utf-8 -*-
"""只暴露 AI 提示词与 AI 计划的独立 API 端口，不暴露主应用 API。"""
from __future__ import annotations

import json
import os
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .core import llm
from .core.config import load_env
from .core.db import get_conn, get_preferences, init_db, save_preferences
from .core.kg import KnowledgeGraph
from .core.plan import get_plan

SERVICE = "cuoti-ai"


def _token_ok(handler) -> bool:
    token = os.environ.get("AI_API_TOKEN", "").strip()
    if not token:
        return True
    got = (handler.headers.get("X-API-Key")
           or handler.headers.get("Authorization", "").removeprefix("Bearer ").strip())
    return got == token


def _cors_origin(handler) -> str:
    """默认不开放跨域；需要浏览器调用时在 AI_ALLOWED_ORIGINS 配置白名单。"""
    raw = os.environ.get("AI_ALLOWED_ORIGINS", "").strip()
    if not raw:
        return ""
    allowed = {p.strip() for p in raw.split(",") if p.strip()}
    origin = handler.headers.get("Origin", "")
    if "*" in allowed:
        return "*"
    return origin if origin in allowed else ""


class AIHandler(BaseHTTPRequestHandler):
    server_version = "CuotiAI/1.0"

    def log_message(self, fmt, *args):
        print("[ai-api] " + (fmt % args))

    def _send(self, code=200, body=None, ctype="application/json; charset=utf-8"):
        raw = (json.dumps(body, ensure_ascii=False) if not isinstance(body, (bytes, str))
               else body).encode("utf-8") if not isinstance(body, bytes) else body
        if isinstance(body, str) and ctype.startswith("application/json"):
            raw = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        origin = _cors_origin(self)
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key, Authorization")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, body, code=200):
        self._send(code, body)

    def _read_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return {}

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_GET(self):
        if not _token_ok(self):
            return self._json({"error": "unauthorized"}, 401)
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        if parsed.path == "/api/ai/health":
            return self._json({"ok": True, "service": SERVICE, "llm": llm.status()})
        if parsed.path == "/api/ai/preferences":
            conn = get_conn()
            try:
                return self._json({"preferences": get_preferences(conn)})
            finally:
                conn.close()
        if parsed.path == "/api/ai/plan":
            subject = (qs.get("subject") or [""])[0].strip()
            refresh = (qs.get("refresh") or ["0"])[0] in ("1", "true", "yes")
            if not subject:
                return self._json({"error": "subject required"}, 400)
            conn = get_conn()
            try:
                prefs = get_preferences(conn)
                kg = KnowledgeGraph.load(conn)
                plan = get_plan(conn, kg, subject=subject, refresh=refresh,
                                max_questions=prefs["plan_per_subject"])
                return self._json({"preferences": prefs, "plan": plan})
            finally:
                conn.close()
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        if not _token_ok(self):
            return self._json({"error": "unauthorized"}, 401)
        parsed = urlparse(self.path)
        if parsed.path != "/api/ai/preferences":
            return self._json({"error": "not found"}, 404)
        body = self._read_body()
        conn = get_conn()
        try:
            prefs = save_preferences(conn, body)
            conn.execute("DELETE FROM plans")
            conn.commit()
            return self._json({"ok": True, "preferences": prefs})
        except Exception as e:
            return self._json({"error": str(e)}, 400)
        finally:
            conn.close()


def start_background(host: str = "0.0.0.0", port: int = 8788) -> ThreadingHTTPServer:
    load_env()
    init_db()

    def run():
        server = ThreadingHTTPServer((host, port), AIHandler)
        print(f"AI API 已启动： http://{host}:{port}")
        if host in ("0.0.0.0", "::") and not os.environ.get("AI_API_TOKEN", "").strip():
            print("[AI API 警告] 当前监听局域网但未设置 AI_API_TOKEN；仅建议在受信网络使用。")
        if host in ("0.0.0.0", "::"):
            import socket
            try:
                lan = socket.gethostbyname(socket.gethostname())
                print(f"AI API 局域网： http://{lan}:{port}")
            except Exception:
                pass
        server.serve_forever()

    t = threading.Thread(target=run, name="ai-api", daemon=True)
    t.start()
    return t
