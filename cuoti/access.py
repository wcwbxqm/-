"""运行期身份、请求边界与每个学习档案的存储范围。"""

from __future__ import annotations

import base64
import ipaddress
import json
import os
import re
import secrets
import threading
import time
from collections import deque
from contextvars import ContextVar
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit

profile = ContextVar("profile", default="owner")
active = ContextVar("access", default="local")
_login = {}
_lan = {}
_sessions = {}
_attempts = {}
_lock = threading.Lock()
_locks = {}
TTL = 8 * 3600


def directory(base):
    return base if profile.get() == "owner" else base / "profiles" / profile.get()


def account_lock():
    with _lock:
        return _locks.setdefault(profile.get(), threading.RLock())


def configure():
    """只从操作系统环境中取密钥。默认只建立一个本机账户。"""
    global _login, _lan
    _login = json.loads(os.getenv("CUOTI_USERS", "{}"))
    _lan = json.loads(os.getenv("CUOTI_AI_TOKENS", "{}"))
    if not isinstance(_login, dict) or not isinstance(_lan, dict):
        raise ValueError("账户配置应为 JSON 对象")
    if not _login:
        code = os.getenv("CUOTI_LOCAL_TOKEN")
        if os.getenv("MAIN_AUTH_USER") or os.getenv("MAIN_AUTH_PASSWORD"):
            if not os.getenv("MAIN_AUTH_USER") or not os.getenv("MAIN_AUTH_PASSWORD") or code:
                raise ValueError("请只配置一套本机登录方式")
            code = os.environ["MAIN_AUTH_PASSWORD"]
        if not code:
            code = secrets.token_urlsafe(18)
            print("本次启动登录码（仅在本机使用）", code, flush=True)
        _login = {"owner": code}
    if os.getenv("AI_API_TOKEN"):
        _lan["owner"] = os.environ["AI_API_TOKEN"]
    for group in (_login, _lan):
        for uid, token in group.items():
            if not re.fullmatch("[a-z][a-z0-9_-]{0,31}", uid) or uid not in _login:
                raise ValueError("账户名无效，局域网账户须对应本机账户")
            if not isinstance(token, str) or not re.fullmatch(r"[!-~]{16,256}", token):
                raise ValueError("令牌需为 16 至 256 位可见 ASCII 字符")
    codes = [*_login.values(), *_lan.values()]
    if len(set(codes)) != len(codes):
        raise ValueError("本机和局域网各账户应使用不同令牌")
    with _lock:
        _sessions.clear()
        _attempts.clear()
    return list(_login)


def lan_enabled():
    return bool(_lan)


def allowed_origin(handler):
    origin = handler.headers.get("Origin")
    allowed = {url.strip() for url in os.getenv("AI_ALLOWED_ORIGINS", "").split(",")}
    if origin and origin in allowed and origin.startswith(("https://", "http://")):
        return origin
    return None


def _match(provided, group):
    if not isinstance(provided, str) or not provided.isascii():
        return None
    return next((k for k, v in group.items() if secrets.compare_digest(provided, v)), None)


def identify(handler, lan=False):
    key = handler.headers.get("X-API-Key") or handler.headers.get("Authorization", "").removeprefix("Bearer ")
    if lan:
        return _match(key, _lan)
    if key.startswith("Basic ") and os.getenv("MAIN_AUTH_USER") and not os.getenv("CUOTI_USERS"):
        try:
            name, password = base64.b64decode(key[6:], validate=True).decode("utf8").split(":", 1)
            if name == os.getenv("MAIN_AUTH_USER"):
                return _match(password, _login)
        except ValueError:
            return None
    if key:
        return _match(key, _login)
    try:
        session = SimpleCookie(handler.headers.get("Cookie", ""))["cuoti"].value
    except Exception:
        return None
    with _lock:
        uid, exp = _sessions.get(session, (None, 0))
        if exp > time.monotonic():
            return uid
        _sessions.pop(session, None)


def login(handler, code):
    uid = _match(code, _login)
    if not uid:
        return handler.json({"error": "登录码不正确"}, 401)
    ticket = secrets.token_urlsafe(32)
    with _lock:
        now = time.monotonic()
        for k in list(_sessions):
            if _sessions[k][1] < now:
                del _sessions[k]
        if len(_sessions) >= 128:
            del _sessions[next(iter(_sessions))]
        _sessions[ticket] = uid, now + TTL
    cookie = f"cuoti={ticket}; HttpOnly; Path=/; SameSite=Strict; Max-Age={TTL}"
    handler.text('{"ok":true}', 200, "application/json", {"Set-Cookie": cookie})


def logout(handler):
    try:
        ticket = SimpleCookie(handler.headers.get("Cookie", ""))["cuoti"].value
        with _lock:
            _sessions.pop(ticket, None)
    except Exception:
        pass
    handler.text(
        '{"ok":true}',
        200,
        "application/json",
        {"Set-Cookie": "cuoti=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"},
    )


def permit(key, maximum, seconds=60):
    now = time.monotonic()
    with _lock:
        if len(_attempts) > 2048:
            _attempts.pop(next(iter(_attempts)))
        q = _attempts.setdefault(key, deque())
        while q and q[0] <= now - seconds:
            q.popleft()
        if len(q) >= maximum:
            return False
        q.append(now)
        return True


def local_origin(handler):
    host = (handler.headers.get("Host") or "").strip().lower()
    port = handler.server.server_port
    if not host or handler.headers.get("Origin", f"http://{host}") != f"http://{host}":
        return False
    if host in {f"127.0.0.1:{port}", f"localhost:{port}"}:
        return True
    configured = {
        value.strip().lower() for value in os.getenv("CUOTI_WEB_ALLOW_HOSTS", "").split(",")
        if value.strip()
    }
    if "*" in configured or host in configured:
        return True
    # 局域网 IP 直接访问时，允许同源的 Host / Origin。
    try:
        parsed = urlsplit("//" + host)
        if parsed.port not in (None, port):
            return False
        address = ipaddress.ip_address(parsed.hostname or "")
        return address.is_private or address.is_loopback
    except ValueError:
        return False


def read_body(handler, limit):
    if handler.headers.get_content_type() != "application/json":
        raise ValueError("需要 JSON 请求")
    n = int(handler.headers.get("Content-Length", "0"))
    if not 0 < n <= limit:
        raise ValueError("请求体为空或过大")
    raw = handler.rfile.read(n)
    if len(raw) != n:
        raise ValueError("上传不完整")
    data = json.loads(raw.decode("utf8"))
    if not isinstance(data, dict):
        raise ValueError("需要对象")
    return data


class Server(ThreadingHTTPServer):
    """限制工作线程数和闲置连接，适合本机和小班演示。"""

    request_queue_size = 24

    def __init__(self, *args, **kwargs):
        self.slots = threading.BoundedSemaphore(12)
        super().__init__(*args, **kwargs)

    def process_request(self, request, address):
        request.settimeout(25)
        if not self.slots.acquire(False):
            try:
                request.sendall(b"HTTP/1.0 503 Busy\r\nContent-Length: 0\r\n\r\n")
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()
