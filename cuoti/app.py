# -*- coding: utf-8 -*-
"""HTTP 服务：零依赖（标准库）API + 静态前端。"""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import re
import sys
import threading
import traceback
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import ai_api, bench as bench_mod
from .core import importer, llm, ocr, report, webkb
from .core.config import BASE_DIR, DATA_DIR, DB_PATH, DEMO_DIR, WEB_DIR, load_env
from .core.db import (USER_ID, USER_NAME, days_between, get_conn, get_question,
                      get_preferences, init_db, list_questions, mastery_map, now_str,
                      record_review, retrievability, save_preferences)
from .core.embed import pack, vectorize
from .core.kg import KnowledgeGraph
from .core.plan import get_plan
from .core.retrieve import HybridIndex
from .core.scheduler import due_items, grade_review, readiness
from .core.text import normalize, split_stem
from .core.trace import apply_error_evidence, infer

UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

_ctx_lock = threading.Lock()
_ctx: dict = {"kg": None, "index": None}


def get_ctx(conn):
    with _ctx_lock:
        if _ctx["kg"] is None:
            _ctx["kg"] = KnowledgeGraph.load(conn)
            _ctx["index"] = HybridIndex(conn, _ctx["kg"])
        return _ctx["kg"], _ctx["index"]


def invalidate() -> None:
    with _ctx_lock:
        idx = _ctx.get("index")
        if idx is not None and getattr(idx, "conn", None) is not None:
            try:
                idx.conn.close()
            except Exception:
                pass
        _ctx["kg"] = None
        _ctx["index"] = None


# ---------------------------------------------------------------- 业务组装
PLAN_PER_SUBJECT = 4


def _enrich_subject_async(subject: str) -> None:
    try:
        conn = get_conn()
        try:
            kg = KnowledgeGraph.load(conn)
            webkb.enrich_subject(conn, kg, subject)
        finally:
            conn.close()
        invalidate()
    except Exception as e:
        print(f"[kb enrich] {subject}: {e}")


def _subject_names(kg: KnowledgeGraph) -> list[str]:
    return sorted({n.get("subject") for n in kg.nodes.values() if n.get("subject")})


def _plans_by_subject(conn, kg: KnowledgeGraph, refresh: bool = False) -> dict:
    per = get_preferences(conn)["plan_per_subject"]
    return {
        sub: get_plan(conn, kg, subject=sub, refresh=refresh,
                      max_questions=per)
        for sub in _subject_names(kg)
    }


def _merge_plans(plans: dict) -> dict:
    subjects = list(plans)
    max_n = max((len(p.get("tasks", [])) for p in plans.values()), default=0)
    tasks = []
    for i in range(max_n):
        for sub in subjects:
            items = plans[sub].get("tasks", [])
            if i < len(items):
                tasks.append(items[i])
    total = len(tasks)
    done = sum(1 for t in tasks if t.get("done"))
    return {
        "date": next(iter(plans.values()), {}).get("date", ""),
        "subject": "",
        "total": total,
        "done": done,
        "remaining": total - done,
        "minutes": sum(int(t.get("minutes") or 0) for t in tasks),
        "done_minutes": sum(int(t.get("minutes") or 0) for t in tasks if t.get("done")),
        "kp_count": len({t["kp_id"] for t in tasks}),
        "progress": round(done / total, 3) if total else 0.0,
        "tasks": tasks,
        "generated_at": max((p.get("generated_at", "") for p in plans.values()), default=""),
        "by_subject": {
            sub: {
                "total": p.get("total", 0),
                "done": p.get("done", 0),
                "remaining": p.get("remaining", 0),
                "minutes": p.get("minutes", 0),
            }
            for sub, p in plans.items()
        },
    }


def build_state(conn, kg: KnowledgeGraph, index: HybridIndex) -> dict:
    m_map = mastery_map(conn)
    stats_row = conn.execute(
        "SELECT COUNT(*) AS q, AVG(difficulty) AS d FROM questions").fetchone()
    weak = [m for m in m_map.values() if float(m["p_mastery"]) < 0.6]
    week = conn.execute(
        "SELECT COUNT(*) AS n, SUM(correct) AS ok FROM reviews WHERE user_id=? "
        "AND datetime(ts) >= datetime('now','-7 day')", (USER_ID,)).fetchone()
    due = due_items(conn, kg, limit=12)
    plans = _plans_by_subject(conn, kg)
    plan = _merge_plans(plans)
    recent = list_questions(conn, limit=5)
    for q in recent:
        q["kp_name"] = kg.name(q["kp_primary"])

    type_rows = conn.execute(
        "SELECT error_type, COUNT(*) AS n FROM questions GROUP BY error_type ORDER BY n DESC").fetchall()
    week_n = int(week["n"] or 0)
    # 平均保留率预测：优先使用已经复习过的知识点，按“上次复习至今 + 未来天数”计算；
    # 没有复习记录时，用初始记忆状态展示模型曲线，不把刚录入的知识说成已经复习过。
    reviewed = [m for m in m_map.values() if m.get("last_review")]
    curve_rows = reviewed if reviewed else list(m_map.values())
    if not curve_rows:
        curve_rows = [{"stability": 3.0, "last_review": None}]
    curve_basis = "reviewed" if reviewed else "initial"
    current = now_str()
    curve = []
    for day in range(0, 31):
        total_r = 0.0
        for m in curve_rows:
            s_val = max(float(m.get("stability", 1.0)), 0.1)
            last = m.get("last_review")
            elapsed = max(0.0, days_between(last, current)) if last else 0.0
            total_r += retrievability(elapsed + day, s_val)
        curve.append({"day": day, "retention": round(total_r / len(curve_rows), 4)})

    today = datetime.now().strftime("%Y-%m-%d")
    streak, d = 0, datetime.now().date()
    dates = {r[0] for r in conn.execute("SELECT DISTINCT date(ts) FROM reviews WHERE user_id=?", (USER_ID,))}
    while d.strftime("%Y-%m-%d") in dates:
        streak += 1
        d = d.fromordinal(d.toordinal() - 1)

    q_count = {r["kp_primary"]: r["n"] for r in conn.execute(
        "SELECT kp_primary, COUNT(*) AS n FROM questions GROUP BY kp_primary")}

    return {
        "user": {"id": USER_ID, "name": USER_NAME, "grade": "初三"},
        "llm": llm.status(),
        "today": today,
        "stats": {
            "questions": int(stats_row["q"] or 0),
            "kps": len(kg.nodes),
            "edges": sum(len(v) for v in kg.children.values()),
            "avg_mastery": round(sum(float(m["p_mastery"]) for m in m_map.values()) / max(len(m_map), 1), 3),
            "weak_count": len(weak),
            "due_today": int(plan["remaining"]),
            "week_reviews": week_n,
            "week_accuracy": round(float(week["ok"] or 0) / week_n, 3) if week_n else 0.0,
            "streak": streak,
            "avg_difficulty": round(float(stats_row["d"] or 0.5), 3),
            "embedding_backend": index.vector_backend,
        },
        "due_preview": plan["tasks"][:4],
        "subjects": _subject_names(kg),
        "preferences": get_preferences(conn),
        "plan": {k: plan[k] for k in ("date", "total", "done", "remaining", "minutes",
                                      "done_minutes", "kp_count", "progress", "generated_at", "by_subject")},
        "plans": {
            sub: {k: p[k] for k in ("date", "subject", "total", "done", "remaining",
                                    "minutes", "done_minutes", "kp_count", "progress", "generated_at")}
            for sub, p in plans.items()
        },
        "recent_questions": recent,
        "error_types": [{"type": r["error_type"], "count": r["n"]} for r in type_rows],
        "retention_curve": curve,
        "retention_curve_basis": curve_basis,
        "weak_points": [
            {"id": m["kp_id"], "name": kg.name(m["kp_id"]),
             "mastery": round(float(m["p_mastery"]), 3),
             "stability": round(float(m["stability"]), 1),
             "question_count": int(q_count.get(m["kp_id"], 0))}
            for m in sorted(weak, key=lambda x: float(x["p_mastery"]))[:6]
        ],
        "recent_traces": _recent_traces(conn, kg, sorted(weak, key=lambda x: float(x["p_mastery"]))),
    }


def _recent_traces(conn, kg: KnowledgeGraph, weak: list[dict] | None = None) -> list[dict]:
    rows = list(conn.execute(
        "SELECT question_id,target_kp,root_cause,confidence FROM traces "
        "WHERE user_id=? ORDER BY id DESC LIMIT 3", (USER_ID,)))
    out = []
    for r in rows:
        if r["target_kp"]:
            out.append({"question_id": r["question_id"], "target_kp": r["target_kp"],
                        "target_name": kg.name(r["target_kp"]),
                        "root_cause": r["root_cause"], "root_name": kg.name(r["root_cause"]),
                        "confidence": round(float(r["confidence"]), 3)})
    # 新库尚无历史溯源时，实时计算最薄弱知识点的溯源链用于首页展示。
    # 优先展示「根因在上游」的案例，更能说明溯源价值。
    if not out and weak:
        fallback = []
        for m in weak:
            if len(out) >= 3:
                break
            try:
                t = infer(conn, kg, [m["kp_id"]], error_type="程序性错误", save=False)
            except Exception:
                continue
            if "error" in t:
                continue
            item = {"question_id": None, "target_kp": t["target_kp"],
                    "target_name": t["target_name"], "root_cause": t["root_cause"],
                    "root_name": t["root_name"], "confidence": round(t["confidence"], 3)}
            fallback.append(item)
            if t["root_cause"] != t["target_kp"]:
                out.append(item)
        if not out:
            out = fallback[:3]
    return out


def build_graph(conn, kg: KnowledgeGraph) -> dict:
    m_map = mastery_map(conn)
    q_count = {r["kp_primary"]: r["n"] for r in conn.execute(
        "SELECT kp_primary, COUNT(*) AS n FROM questions GROUP BY kp_primary")}
    nodes = []
    for nid, node in kg.nodes.items():
        m = m_map.get(nid, {})
        p = float(m.get("p_mastery", 0.5))
        nodes.append({
            "id": nid, "name": node["name"], "subject": node["subject"],
            "stage": node["stage"], "chapter": node["chapter"],
            "mastery": round(p, 3),
            "stability": round(float(m.get("stability", 1.0)), 1),
            "weak": p < 0.6,
            "question_count": int(q_count.get(nid, 0)),
            "prereq_count": len(kg.direct_prereqs(nid)),
            "descendant_count": len(kg.descendants(nid, 2)),
        })
    edges = []
    for src, children in kg.children.items():
        for dst, w in children:
            edges.append({"source": src, "target": dst, "weight": w,
                          "cross": kg.node(src)["subject"] != kg.node(dst)["subject"]})
    return {"nodes": nodes, "edges": edges, "stats": kg.stats()}


def build_question_detail(conn, kg: KnowledgeGraph, index: HybridIndex, qid: str,
                          save_trace: bool = False) -> dict | None:
    q = get_question(conn, qid)
    if not q:
        return None
    tags = q.get("kp_tags") or []
    if q["kp_primary"] not in tags:
        tags.insert(0, q["kp_primary"])
    q["kp_names"] = [kg.name(k) for k in tags]
    for k in tags:
        node = kg.node(k)
        q.setdefault("kp_details", []).append({
            "id": k, "name": node["name"], "subject": node["subject"],
            "chapter": node["chapter"]})
    t = infer(conn, kg, tags, error_type=q["error_type"], question_id=qid,
              save=save_trace)
    q["trace"] = t
    q["reviews"] = [dict(r) for r in conn.execute(
        "SELECT ts,grade,correct,interval_days FROM reviews WHERE kp_id=? "
        "ORDER BY datetime(ts) DESC LIMIT 6", (q["kp_primary"],))]
    q["similar"] = index.similar_kp_questions(q["kp_primary"], 4)
    return q


def _next_qid(conn) -> str:
    row = conn.execute("SELECT id FROM questions ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        return "Q001"
    m = re.search(r"(\d+)", row["id"])
    n = int(m.group(1)) + 1 if m else 1
    return f"Q{n:03d}"


def _save_image(data_url: str) -> str | None:
    if not data_url:
        return None
    raw = data_url.split(",", 1)[-1] if data_url.startswith("data:") else data_url
    try:
        data = base64.b64decode(raw)
    except Exception:
        return None
    if len(data) > 12 * 1024 * 1024:
        return None
    ext = "png"
    if data[:3] == b"\xff\xd8\xff":
        ext = "jpg"
    name = f"{uuid.uuid4().hex[:12]}.{ext}"
    (UPLOAD_DIR / name).write_bytes(data)
    return f"/uploads/{name}"


def _decode_data_url(data_url: str) -> bytes | None:
    if not data_url:
        return None
    raw = data_url.split(",", 1)[-1] if data_url.startswith("data:") else data_url
    try:
        return base64.b64decode(raw)
    except Exception:
        return None


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "CuotiTrace/1.0"

    def log_message(self, fmt, *args):  # 精简日志
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    def _origin_ok(self) -> bool:
        """拒绝来自外部网页的跨站写请求；本机脚本/同源页面不受影响。"""
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        allow = {o.strip() for o in os.environ.get(
            "MAIN_ALLOWED_ORIGINS", "").split(",") if o.strip()}
        if origin in allow:
            return True
        try:
            host = urlparse(origin).hostname or ""
        except Exception:
            return False
        return host in ("127.0.0.1", "localhost", "::1")

    def _auth_ok(self) -> bool:
        user = os.environ.get("MAIN_AUTH_USER", "")
        password = os.environ.get("MAIN_AUTH_PASSWORD", "")
        if not user and not password:
            return True
        raw = self.headers.get("Authorization", "")
        if not raw.startswith("Basic "):
            return False
        try:
            got = base64.b64decode(raw[6:]).decode("utf-8")
        except Exception:
            return False
        return got == f"{user}:{password}"

    def _require_auth(self) -> bool:
        if self._auth_ok():
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="cuoti-trace"')
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        body = "需要登录".encode("utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return False

    # -------- 响应工具
    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def json(self, data, code: int = 200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send(code, body, "application/json; charset=utf-8")

    def text(self, body: str, code: int = 200, ctype: str = "text/plain; charset=utf-8",
             extra: dict | None = None):
        self._send(code, body.encode("utf-8"), ctype, extra)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}

    # -------- 路由
    def do_GET(self):
        if not self._require_auth():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if path.startswith("/api/"):
                return self.handle_api_get(path, qs)
            if path.startswith("/uploads/"):
                return self.serve_file(UPLOAD_DIR / Path(path).name)
            if path.startswith("/demo/"):
                return self.serve_file(DEMO_DIR / Path(path).name)
            return self.serve_static(path)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.json({"error": str(e)}, 500)

    def do_POST(self):
        if not self._require_auth():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        if not self._origin_ok():
            return self.json({"error": "origin not allowed"}, 403)
        try:
            if path.startswith("/api/"):
                return self.handle_api_post(path, self.read_json())
            self.json({"error": "not found"}, 404)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.json({"error": str(e)}, 500)

    # -------- 静态
    def serve_static(self, path: str):
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (WEB_DIR / rel).resolve()
        if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
            return self.text("404 Not Found", 404)
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    def serve_file(self, target: Path):
        if not target.is_file():
            return self.text("404", 404)
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        self._send(200, target.read_bytes(), ctype)

    # -------- API GET
    def handle_api_get(self, path: str, qs: dict):
        conn = get_conn()
        try:
            kg, index = get_ctx(conn)
            if path == "/api/state":
                return self.json(build_state(conn, kg, index))
            if path == "/api/settings/preferences":
                return self.json({"preferences": get_preferences(conn)})
            if path == "/api/kg":
                return self.json(build_graph(conn, kg))
            if path == "/api/kg/trace":
                kp = (qs.get("kp") or [""])[0]
                if not kg.has(kp):
                    return self.json({"error": "unknown kp"}, 404)
                t = infer(conn, kg, [kp], error_type=(qs.get("type") or ["程序性错误"])[0])
                t["readiness"] = readiness(conn, kg, kp)
                t["neighborhood"] = index.graph_neighborhood(kp, 2)
                t["questions"] = index.similar_kp_questions(kp, 6)
                node = kg.node(kp)
                t["node"] = {"id": kp, "name": node["name"], "subject": node["subject"],
                             "chapter": node["chapter"], "stage": node["stage"]}
                return self.json(t)
            if path == "/api/questions":
                limit = int((qs.get("limit") or ["100"])[0])
                subject = (qs.get("subject") or [None])[0]
                kp = (qs.get("kp") or [None])[0]
                q = (qs.get("q") or [""])[0].strip()
                if q:
                    items = index.search_questions(q, top_k=min(limit, 50))
                    return self.json({"items": items, "total": len(items)})
                items = list_questions(conn, limit=limit, subject=subject, kp=kp)
                for it in items:
                    it["kp_name"] = kg.name(it["kp_primary"])
                return self.json({"items": items, "total": len(items)})
            if path.startswith("/api/questions/"):
                qid = path.rsplit("/", 1)[-1]
                detail = build_question_detail(conn, kg, index, qid)
                if not detail:
                    return self.json({"error": "question not found"}, 404)
                return self.json(detail)
            if path == "/api/review/today":
                subject = (qs.get("subject") or [""])[0].strip()
                if subject:
                    plan = get_plan(conn, kg, subject=subject, max_questions=get_preferences(conn)["plan_per_subject"])
                    due = due_items(conn, kg, subject=subject)
                    return self.json({**due, "plan": plan, "plans": {subject: plan}, "subjects": _subject_names(kg)})
                plans = _plans_by_subject(conn, kg)
                return self.json({**due_items(conn, kg), "plan": _merge_plans(plans), "plans": plans, "subjects": _subject_names(kg)})
            if path == "/api/review/plan":
                refresh = (qs.get("refresh") or ["0"])[0] in ("1", "true", "yes")
                subject = (qs.get("subject") or [""])[0].strip()
                if subject:
                    return self.json(get_plan(conn, kg, subject=subject, refresh=refresh,
                                              max_questions=get_preferences(conn)["plan_per_subject"]))
                plans = _plans_by_subject(conn, kg, refresh=refresh)
                return self.json(_merge_plans(plans))
            if path == "/api/reports":
                limit = max(1, min(50, int((qs.get("limit") or ["20"])[0])))
                rows = conn.execute(
                    "SELECT week,payload,created_at FROM reports WHERE user_id=? "
                    "ORDER BY created_at DESC LIMIT ?", (USER_ID, limit)).fetchall()
                items = []
                for row in rows:
                    try:
                        payload = json.loads(row["payload"] or "{}")
                    except Exception:
                        payload = {}
                    items.append({
                        "week": row["week"], "created_at": row["created_at"],
                        "summary": payload.get("summary") or {},
                        "diagnosis": payload.get("diagnosis") or "",
                        "plan_count": len(payload.get("plan") or []),
                    })
                return self.json({"items": items})
            if path == "/api/report/weekly":
                rep = report.weekly(conn, kg)
                try:
                    week_key = str(rep.get("period") or rep.get("week_label") or "")
                    conn.execute("DELETE FROM reports WHERE user_id=? AND week=?",
                                 (USER_ID, week_key))
                    conn.execute(
                        "INSERT INTO reports(user_id,week,payload,created_at) VALUES(?,?,?,?)",
                        (USER_ID, week_key, json.dumps(rep, ensure_ascii=False), now_str()))
                    conn.commit()
                except Exception:
                    pass
                if (qs.get("format") or [""])[0] == "md":
                    md = report.to_markdown(rep)
                    return self.text(md, 200, "text/markdown; charset=utf-8", {
                        "Content-Disposition": 'attachment; filename="weekly-report.md"'})
                return self.json(rep)
            if path == "/api/bench":
                cached = DATA_DIR / "results.json"
                if cached.exists():
                    try:
                        data = json.loads(cached.read_text(encoding="utf-8"))
                        if (data.get("embedding_backend") == index.vector_backend
                                and data.get("bench_version") == bench_mod.BENCH_VERSION):
                            return self.json(data)
                    except Exception:
                        pass
                result = bench_mod.run_bench(conn, kg, index)
                try:
                    bench_mod.save(result)
                except Exception:
                    pass
                return self.json(result)
            if path == "/api/llm/status":
                return self.json(llm.status())
            if path == "/api/health":
                return self.json({"ok": True, "time": now_str()})
            return self.json({"error": "not found"}, 404)
        finally:
            conn.close()

    # -------- API POST
    def handle_api_post(self, path: str, body: dict):
        if path == "/api/capture":
            return self.capture(body)
        if path == "/api/import":
            return self.import_file(body)
        if path == "/api/kg/enrich":
            subject = (body.get("subject") or "").strip()
            if not subject:
                return self.json({"error": "subject required"}, 400)
            conn = get_conn()
            try:
                kg, _ = get_ctx(conn)
                result = webkb.enrich_subject(conn, kg, subject)
                invalidate()
                return self.json({"ok": True, "result": result})
            finally:
                conn.close()
        if path == "/api/questions":
            return self.create_question(body)
        if path.startswith("/api/questions/") and path.endswith("/trace"):
            qid = path.split("/")[3]
            return self.recompute_trace(qid)
        if path == "/api/review/grade":
            return self.review_grade(body)
        if path == "/api/bench":
            conn = get_conn()
            try:
                kg, index = get_ctx(conn)
                result = bench_mod.run_bench(conn, kg, index)
                bench_mod.save(result)
                return self.json(result)
            finally:
                conn.close()
        if path == "/api/settings/llm":
            return self.save_llm_settings(body)
        if path == "/api/settings/preferences":
            return self.save_preferences(body)
        if path == "/api/reset":
            invalidate()
            init_db(reset=True)
            return self.json({"ok": True, "message": "数据已重置为种子数据"})
        return self.json({"error": "not found"}, 404)

    # -------- 具体接口
    def capture(self, body: dict):
        data_url = body.get("image") or ""
        manual = normalize(body.get("text") or "")
        image_bytes = _decode_data_url(data_url) if data_url else None
        image_url = _save_image(data_url) if data_url else None

        # 演示样例：直接读取 data/demo_images 下的图片（内含 OCR 元数据）
        demo_name = body.get("demo") or ""
        if demo_name and not image_bytes:
            candidate = DEMO_DIR / Path(demo_name).name
            if candidate.is_file():
                image_bytes = candidate.read_bytes()
                image_url = f"/demo/{candidate.name}"
        capture = ocr.analyze(image_bytes, manual)
        if image_url:
            capture["image_url"] = image_url

        conn = get_conn()
        try:
            kg, index = get_ctx(conn)
            text = capture.get("text") or manual
            subject_hint = (body.get("subject") or "").strip()
            understanding = None
            kb_auto = None
            if text.strip():
                from .core.understand import understand

                understanding = understand(conn, kg, index, text,
                                           subject_hint=subject_hint,
                                           engine=body.get("engine") or "auto",
                                           formulas=capture.get("formulas") or [])
                # 没有匹配知识点时，自动检索网络知识库，不要求用户手填
                if subject_hint and not (understanding.get("knowledge_points") or []):
                    try:
                        kb_auto = webkb.bootstrap_subject(
                            conn, kg, subject_hint, f"{subject_hint} {text[:120]}")
                        invalidate()
                        kg, index = get_ctx(conn)
                        understanding = understand(conn, kg, index, text,
                                                   subject_hint=subject_hint,
                                                   engine=body.get("engine") or "auto",
                                                   formulas=capture.get("formulas") or [])
                        understanding["kb_auto"] = kb_auto
                        capture["steps"].append({
                            "name": "知识库检索", "status": "ok",
                            "detail": f"自动检索并补充 {len(kb_auto.get('nodes') or [])} 个知识点"})
                    except Exception:
                        kb_auto = None
                capture["steps"].append({
                    "name": "语义理解", "status": "ok",
                    "detail": f"{understanding.get('engine')} · 主知识点 "
                              f"{(understanding.get('knowledge_points') or [{}])[0].get('name', '未命中')}"})
            return self.json({"capture": capture, "understanding": understanding, "kb": kb_auto})
        finally:
            conn.close()

    def import_file(self, body: dict):
        filename = str(body.get("filename") or "import.txt")
        raw = body.get("data") or ""
        try:
            data = _decode_data_url(raw) if raw.startswith("data:") else base64.b64decode(raw)
        except Exception:
            return self.json({"error": "文件数据无法解析"}, 400)
        if not data:
            return self.json({"error": "文件为空"}, 400)
        try:
            text = importer.extract_text(filename, data)
        except Exception as e:
            return self.json({"error": f"文件解析失败：{e}"}, 400)
        items = importer.split_questions(text)
        if not items:
            return self.json({"error": "没有从文件中识别到题目"}, 400)
        subject = (body.get("subject") or "").strip()
        qtype = str(body.get("question_type") or "错题")
        for it in items:
            it["subject"] = subject
            it["question_type"] = qtype
        return self.json({"ok": True, "filename": filename,
                          "count": len(items), "items": items})

    def create_question(self, body: dict):
        stem = normalize(body.get("stem") or "")
        if not stem:
            return self.json({"error": "题干不能为空"}, 400)
        conn = get_conn()
        try:
            kg, index = get_ctx(conn)
            qid = _next_qid(conn)
            subject = (body.get("subject") or "数学").strip()
            subject_was_new = subject not in {n.get("subject") for n in kg.nodes.values()}
            custom_kp = (body.get("custom_kp") or "").strip()
            kp_ids = [k for k in (body.get("kp_ids") or []) if kg.has(k)]
            kb = None
            custom_found = conn.execute(
                "SELECT id FROM knowledge_points WHERE name=? AND subject=?",
                (custom_kp, subject)).fetchone() if custom_kp else None
            if custom_kp and not custom_found and body.get("build_kb", True):
                try:
                    kb = webkb.bootstrap_subject(conn, kg, subject, f"{custom_kp} {stem[:80]}")
                    invalidate()
                    kg, index = get_ctx(conn)
                except Exception:
                    kb = None

            # 新科目/新知识点：由用户录入直接扩图，而不是只允许预设科目
            if custom_kp:
                found = conn.execute(
                    "SELECT id FROM knowledge_points WHERE name=? AND subject=?",
                    (custom_kp, subject)).fetchone()
                if found:
                    kp_id = found["id"]
                else:
                    kp_id = "custom_" + hashlib.sha1(
                        f"{subject}|{custom_kp}".encode("utf-8")).hexdigest()[:10]
                    emb = vectorize(f"{custom_kp} {subject}")
                    conn.execute(
                        "INSERT INTO knowledge_points(id,name,subject,stage,chapter,aliases,description,embedding)"
                        " VALUES(?,?,?,?,?,?,?,?)",
                        (kp_id, custom_kp, subject, "自定义", "自定义",
                         custom_kp, f"用户录入的知识点：{custom_kp}", pack(emb)))
                    conn.commit()
                    invalidate()
                    kg, index = get_ctx(conn)
                if kp_id not in kp_ids:
                    kp_ids.insert(0, kp_id)

            if not kp_ids:
                kp_ids = [c["id"] for c in index.search_kps(stem, 3, subject=subject)]
            if not kp_ids:
                return self.json({"error": "未能关联知识点，请选择或填写知识点"}, 400)
            primary = kp_ids[0]
            plain, formulas = split_stem(stem)
            if body.get("formulas"):
                formulas = body["formulas"]
            answer = str(body.get("answer") or "").strip()
            if not answer:
                from .core.question_gen import answer_question
                answer = answer_question(conn, kg, primary, stem)
            analysis = body.get("analysis") or ""
            steps = body.get("solution_steps") or []
            if steps:
                analysis = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(steps))
            emb = vectorize(stem)
            qtype = str(body.get("question_type") or "错题").strip()
            if qtype not in ("错题", "普通题", "例题"):
                qtype = "错题"
            conn.execute(
                "INSERT INTO questions(id,subject,stem,plain,formulas,answer,analysis,image_path,"
                "ocr_engine,ocr_confidence,kp_primary,kp_tags,error_type,error_cause,difficulty,"
                "source,question_type,engine,created_at,embedding) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (qid, subject, stem, plain, json.dumps(formulas, ensure_ascii=False),
                 answer, analysis, body.get("image_path") or "",
                 body.get("ocr_engine") or "manual", float(body.get("ocr_confidence") or 1.0),
                 primary, json.dumps(kp_ids, ensure_ascii=False),
                 body.get("error_type") or "程序性错误",
                 body.get("error_cause") or "", float(body.get("difficulty") or 0.5),
                 "user", qtype, body.get("engine") or "offline-rule", now_str(), pack(emb)))
            conn.commit()
            kb_enrich = None
            try:
                node_count = conn.execute(
                    "SELECT COUNT(*) FROM knowledge_points WHERE subject=?",
                    (subject,)).fetchone()[0]
                q_count = conn.execute(
                    "SELECT COUNT(*) FROM questions WHERE subject=? AND source!='seed'",
                    (subject,)).fetchone()[0]
            except Exception:
                node_count, q_count = 99, 99
            if body.get("enrich_kb", True) and node_count <= 12 and q_count <= 5:
                try:
                    kb_enrich = webkb.enrich_subject(conn, kg, subject)
                    invalidate()
                    kg, index = get_ctx(conn)
                except Exception as e:
                    print(f"[kb enrich] {subject}: {e}")
                    kb_enrich = None
            invalidate()
            kg, index = get_ctx(conn)
            t = infer(conn, kg, kp_ids, error_type=body.get("error_type") or "程序性错误",
                      question_id=qid, save=True)
            updates = apply_error_evidence(conn, kg, t) if qtype == "错题" else {}
            detail = build_question_detail(conn, kg, index, qid)
            return self.json({"ok": True, "question": detail, "trace": t,
                              "mastery_updates": updates, "kb": kb, "kb_enrich": kb_enrich})
        finally:
            conn.close()

    def recompute_trace(self, qid: str):
        conn = get_conn()
        try:
            kg, index = get_ctx(conn)
            detail = build_question_detail(conn, kg, index, qid, save_trace=True)
            if not detail:
                return self.json({"error": "question not found"}, 404)
            return self.json({"ok": True, "trace": detail["trace"]})
        finally:
            conn.close()

    def review_grade(self, body: dict):
        kp_id = body.get("kp_id") or ""
        grade = int(body.get("grade") or 3)
        conn = get_conn()
        try:
            kg, _ = get_ctx(conn)
            if not kg.has(kp_id):
                return self.json({"error": "unknown kp"}, 404)
            result = grade_review(conn, kg, kp_id, grade, body.get("question_id"))
            return self.json({"ok": True, "result": result,
                              "readiness": readiness(conn, kg, kp_id)})
        finally:
            conn.close()

    def save_preferences(self, body: dict):
        conn = get_conn()
        try:
            prefs = save_preferences(conn, body)
            conn.execute("DELETE FROM plans")
            conn.commit()
            return self.json({"ok": True, "preferences": prefs})
        finally:
            conn.close()

    def save_llm_settings(self, body: dict):
        api_key = (body.get("api_key") or "").strip()
        base_url = (body.get("base_url") or "https://api.deepseek.com/v1").strip()
        model = (body.get("model") or "deepseek-chat").strip()
        if not api_key:
            return self.json({"error": "API Key 不能为空"}, 400)
        os.environ["LLM_API_KEY"] = api_key
        os.environ["LLM_BASE_URL"] = base_url
        os.environ["LLM_MODEL"] = model
        stored = False
        try:
            from .core.secret_store import set_llm_key
            stored = set_llm_key(api_key)
        except Exception:
            stored = False
        env_path = BASE_DIR / ".env"
        lines = []
        if env_path.exists():
            lines = [ln for ln in env_path.read_text(encoding="utf-8").splitlines()
                     if not ln.startswith(("LLM_API_KEY=", "LLM_BASE_URL=", "LLM_MODEL="))]
        # 只把非敏感的 base_url/model 写回 .env；Key 优先进入系统凭据库。
        lines += [f"LLM_BASE_URL={base_url}", f"LLM_MODEL={model}"]
        env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return self.json({"ok": True, "key_stored": stored, "llm": llm.status()})


def main(host: str = "127.0.0.1", port: int | None = None):
    load_env()
    init_db()
    host = os.environ.get("HOST", host)
    port = port or int(os.environ.get("PORT", "8787"))
    ai_host = os.environ.get("AI_HOST", "0.0.0.0")
    ai_port = int(os.environ.get("AI_PORT", "8788"))
    ai_api.start_background(ai_host, ai_port)
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"错题溯源原型已启动： http://{host}:{port}")
    if host in ("0.0.0.0", "::"):
        import socket
        try:
            lan = socket.gethostbyname(socket.gethostname())
            print(f"局域网访问： http://{lan}:{port}")
        except Exception:
            pass
    print(f"数据目录： {DATA_DIR}")
    print("Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()












