"""独立计划接口，只接收独立的档案令牌。"""

import json
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

from . import access
from .core.db import get_conn, get_preferences, save_preferences
from .core.kg import KnowledgeGraph
from .core.plan import get_plan


class AIHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, status, data=None):
        body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode() if data is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        origin = access.allowed_origin(self)
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key, Authorization")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def handle_api(self):
        url = urlsplit(self.path)
        if url.path not in {"/api/ai/health", "/api/ai/preferences", "/api/ai/plan"}:
            return self.send_json(404, {"error": "not found"})
        if self.headers.get("Origin") and not access.allowed_origin(self):
            return self.send_json(403, {"error": "不允许的来源"})
        if self.command == "OPTIONS":
            return self.send_json(204)
        if not access.permit(("lan", self.client_address[0]), 90):
            return self.send_json(429, {"error": "请求过于频繁"})
        uid = access.identify(self, True)
        if not uid:
            return self.send_json(401, {"error": "需要局域网令牌"})
        access.profile.set(uid)
        access.active.set("lan")
        if self.command == "POST" and url.path != "/api/ai/preferences":
            return self.send_json(405)
        if url.path == "/api/ai/health":
            return self.send_json(200, {"ok": True})
        try:
            body = access.read_body(self, 8192) if self.command == "POST" else None
            with access.account_lock(), closing(get_conn()) as conn:
                if body is not None:
                    fields = {"study_prompt", "focus", "plan_per_subject", "retention", "gate"}
                    if not set(body) <= fields:
                        raise ValueError()
                    data = {"preferences": save_preferences(conn, body)}
                elif url.path.endswith("preferences"):
                    data = {"preferences": get_preferences(conn)}
                else:
                    sub = parse_qs(url.query).get("subject", [""])[0]
                    if not conn.execute("SELECT 1 FROM knowledge_points WHERE subject=?", (sub,)).fetchone():
                        raise ValueError()
                    plan = get_plan(
                        conn,
                        KnowledgeGraph.load(conn),
                        subject=sub,
                        max_questions=get_preferences(conn)["plan_per_subject"],
                    )
                    data = {"plan": plan}
            return self.send_json(200, data)
        except (ValueError, TypeError, OverflowError):
            return self.send_json(400, {"error": "检查科目与偏好格式"})
        except Exception:
            return self.send_json(500, {"error": "计划暂时不可用"})

    do_GET = do_POST = do_OPTIONS = handle_api


def start_background(host="0.0.0.0", port=8788):
    if not access.lan_enabled() or port == 0:
        return None
    server = access.Server((host, port), AIHandler)
    threading.Thread(target=server.serve_forever, name="plans", daemon=True).start()
    print(f"局域网计划接口 {host}:{port}，需独立令牌")
    return server
