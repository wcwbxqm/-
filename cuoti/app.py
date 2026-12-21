# -*- coding: utf-8 -*-
"""HTTP 服务：本机API + 静态前端。"""

from __future__ import annotations

import base64
import json
import mimetypes
import re
import sys
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import access, ai_api
from . import bench as bench_mod
from .core import diagnostics, family_llm, importer, llm, ocr, personal, quality, report, rubric_llm, webkb
from .core import study, study_api, courses
from .core.config import DATA_DIR, DEMO_DIR, WEB_DIR
from .core.counterexamples import Invalid, from_question
from .core.db import (
    USER_ID,
    days_between,
    get_conn,
    get_preferences,
    get_question,
    init_db,
    list_questions,
    mastery_map,
    now_str,
    retrievability,
    save_preferences,
)
from .core.embed import pack, vectorize
from .core.kg import KnowledgeGraph
from .core.plan import get_plan, task_for_record
from .core.retrieve import HybridIndex
from .core.scheduler import due_items, grade_review, readiness
from .core.text import normalize, split_stem
from .core.trace import apply_error_evidence, infer, simulate, simulation_options

_ctx = {}


def get_ctx(conn):
    uid = access.profile.get()
    if uid not in _ctx:
        kg = KnowledgeGraph.load(conn)
        _ctx[uid] = (kg, HybridIndex(conn, kg))
    return _ctx[uid]


def invalidate():
    _ctx.pop(access.profile.get(), None)


def _subject_names(kg: KnowledgeGraph) -> list[str]:
    subjects = {n.get("subject") for n in kg.nodes.values() if n.get("subject")}
    preferred = ["数学", "物理", "数据结构", "计算机组成原理", "操作系统", "计算机网络"]
    order = {name: i for i, name in enumerate(preferred)}
    return sorted(subjects, key=lambda name: (order.get(name, len(preferred)), name))


def _plans_by_subject(conn, kg: KnowledgeGraph, refresh: bool = False) -> dict:
    per = get_preferences(conn)["plan_per_subject"]
    return {
        sub: get_plan(conn, kg, subject=sub, refresh=refresh, max_questions=per) for sub in _subject_names(kg)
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
        "SELECT COUNT(*) AS q, SUM(source='seed') AS samples, AVG(difficulty) AS d FROM questions"
    ).fetchone()
    par = personal.parameters(conn)
    gate = par["gate"]
    observed = study.assessed(conn)
    known = [m for k, m in m_map.items() if k in observed and kg.has(k)]
    weak = [m for m in known if float(m["p_mastery"]) < gate]
    week = conn.execute(
        "SELECT COUNT(*) AS n, SUM(correct) AS ok FROM reviews WHERE user_id=? "
        "AND ts >= datetime('now','localtime','start of day','-6 days')",
        (USER_ID,),
    ).fetchone()
    plans = _plans_by_subject(conn, kg)
    exams = {s: p for s, p in plans.items() if p.get("exam")}
    course_counts = courses.counts(conn)
    personal_plans = {r["subject"]: plans[r["subject"]] for r in course_counts if r["subject"] in plans}
    plan = _merge_plans(exams or personal_plans or plans)
    recent = [dict(r) for r in conn.execute(
        "SELECT id,subject,stem,kp_primary,created_at FROM questions WHERE source='user' "
        "ORDER BY created_at DESC,rowid DESC LIMIT 5")]
    for q in recent:
        q["kp_name"] = kg.name(q["kp_primary"])

    type_rows = conn.execute(
        "SELECT error_type, COUNT(*) AS n FROM questions WHERE source='user' AND question_type='错题' GROUP BY error_type ORDER BY n DESC"
    ).fetchall()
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
            total_r += retrievability(elapsed + day, s_val * par["scale"])
        curve.append({"day": day, "retention": round(total_r / len(curve_rows), 4)})

    today = datetime.now().strftime("%Y-%m-%d")
    streak, d = 0, datetime.now().date()
    dates = {r[0] for r in conn.execute("SELECT DISTINCT date(ts) FROM reviews WHERE user_id=?", (USER_ID,))}
    while d.strftime("%Y-%m-%d") in dates:
        streak += 1
        d = d.fromordinal(d.toordinal() - 1)

    q_count = {
        r["kp"]: r["n"]
        for r in conn.execute("""
            SELECT COALESCE(n.kp,q.kp_primary) AS kp, COUNT(DISTINCT q.id) AS n
            FROM questions q LEFT JOIN study_notes n ON n.qid=q.id
            WHERE n.qid IS NOT NULL OR (q.source='user' AND q.question_type='错题')
            GROUP BY COALESCE(n.kp,q.kp_primary)""")
    }

    return {
        "user": {"id": access.profile.get(), "name": access.profile.get(), "grade": "大学"},
        "llm": llm.status(),
        "parameters": par,
        "seed_mode": (conn.execute("SELECT v FROM settings WHERE k='seed_mode'").fetchone() or ["legacy"])[0],
        "today": today,
        "stats": {
            "embedding_backend": index.vector_backend,
            "questions": int(stats_row["q"] or 0),
            "sample_questions": int(stats_row["samples"] or 0),
            "kps": len(kg.nodes),
            "edges": sum(len(v) for v in kg.children.values()),
            "avg_mastery": round(sum(m["p_mastery"] for m in known) / len(known), 3) if known else None,
            "weak_count": len(weak),
            "due_today": int(plan["remaining"]),
            "week_reviews": week_n,
            "week_accuracy": round(float(week["ok"] or 0) / week_n, 3) if week_n else 0.0,
            "streak": streak,
            "avg_difficulty": round(float(stats_row["d"] or 0.5), 3),
        },
        "due_preview": [task for task in plan["tasks"] if not task["done"]][:4],
        "exams": [p["exam"] for p in exams.values()],
        "courses": course_counts,
        "study_counts": [dict(r) for r in conn.execute(
            "SELECT q.subject,count(DISTINCT q.id) AS total FROM questions q "
            "LEFT JOIN study_notes n ON n.qid=q.id WHERE n.qid IS NOT NULL "
            "OR (q.source='user' AND q.question_type='错题') GROUP BY q.subject ORDER BY total DESC")],
        "subjects": _subject_names(kg),
        "preferences": get_preferences(conn),
        "plan": {
            k: plan[k]
            for k in (
                "date",
                "total",
                "done",
                "remaining",
                "minutes",
                "done_minutes",
                "kp_count",
                "progress",
                "generated_at",
                "by_subject",
            )
        },
        "plans": {
            sub: {
                k: p[k]
                for k in (
                    "date",
                    "subject",
                    "total",
                    "done",
                    "remaining",
                    "minutes",
                    "done_minutes",
                    "kp_count",
                    "progress",
                    "generated_at",
                )
            }
            for sub, p in plans.items()
        },
        "diagnostics": diagnostics.queue(conn),
        "recent_questions": recent,
        "error_types": [{"type": r["error_type"], "count": r["n"]} for r in type_rows],
        "retention_curve": curve,
        "retention_curve_basis": curve_basis,
        "weak_points": [
            {
                "id": m["kp_id"],
                "subject": kg.node(m["kp_id"])["subject"],
                "name": kg.name(m["kp_id"]),
                "mastery": round(float(m["p_mastery"]), 3),
                "stability": round(float(m["stability"]), 1),
                "question_count": int(q_count.get(m["kp_id"], 0)),
            }
            for m in sorted(weak, key=lambda x: float(x["p_mastery"]))[:6]
        ],
        "recent_traces": _recent_traces(conn, kg, sorted(weak, key=lambda x: float(x["p_mastery"]))),
    }


def _recent_traces(conn, kg: KnowledgeGraph, weak: list[dict] | None = None) -> list[dict]:
    rows = list(
        conn.execute(
            "SELECT question_id,target_kp,root_cause,confidence FROM traces t "
            "JOIN questions q ON q.id=t.question_id "
            "WHERE t.user_id=? AND q.question_type='错题' ORDER BY t.id DESC LIMIT 3",
            (USER_ID,),
        )
    )
    out = []
    for r in rows:
        if r["target_kp"]:
            out.append(
                {
                    "question_id": r["question_id"],
                    "target_kp": r["target_kp"],
                    "target_name": kg.name(r["target_kp"]),
                    "root_cause": r["root_cause"],
                    "root_name": kg.name(r["root_cause"]),
                    "confidence": round(float(r["confidence"]), 3),
                }
            )
    # 仅在已有本人作答依据、但尚无历史溯源时计算候选路径。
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
            item = {
                "question_id": None,
                "target_kp": t["target_kp"],
                "target_name": t["target_name"],
                "root_cause": t["root_cause"],
                "root_name": t["root_name"],
                "confidence": round(t["confidence"], 3),
            }
            fallback.append(item)
            if t["root_cause"] != t["target_kp"]:
                out.append(item)
        if not out:
            out = fallback[:3]
    return out


def build_graph(conn, kg: KnowledgeGraph) -> dict:
    observed = study.assessed(conn)
    gate = get_preferences(conn)["gate"]
    m_map = mastery_map(conn)
    q_count = {
        r["kp_primary"]: r["n"]
        for r in conn.execute("SELECT kp_primary, COUNT(*) AS n FROM questions GROUP BY kp_primary")
    }
    nodes = []
    for nid, node in kg.nodes.items():
        m = m_map.get(nid, {})
        p = float(m.get("p_mastery", 0.5))
        nodes.append(
            {
                "id": nid,
                "name": node["name"],
                "subject": node["subject"],
                "stage": node["stage"],
                "chapter": study.chapter(node),
                "mastery": round(p, 3),
                "stability": round(float(m.get("stability", 1.0)), 1),
                "assessed": nid in observed,
                "weak": nid in observed and p < gate,
                "question_count": int(q_count.get(nid, 0)),
                "prereq_count": len(kg.direct_prereqs(nid)),
                "descendant_count": len(kg.descendants(nid, 2)),
            }
        )
    edges = []
    for src, children in kg.children.items():
        for dst, w in children:
            edges.append(
                {
                    "source": src,
                    "target": dst,
                    "weight": w,
                    "cross": kg.node(src)["subject"] != kg.node(dst)["subject"],
                }
            )
    return {"nodes": nodes, "edges": edges, "stats": kg.stats()}


def build_question_detail(
    conn, kg: KnowledgeGraph, index: HybridIndex, qid: str, save_trace: bool = False
) -> dict | None:
    q = get_question(conn, qid)
    if not q:
        return None
    tags = q.get("kp_tags") or []
    if q["kp_primary"] not in tags:
        tags.insert(0, q["kp_primary"])
    q["kp_names"] = [kg.name(k) for k in tags]
    for k in tags:
        node = kg.node(k)
        q.setdefault("kp_details", []).append(
            {"id": k, "name": node["name"], "subject": node["subject"], "chapter": node["chapter"]}
        )
    t = infer(
        conn, kg, tags, error_type=q["error_type"], question_id=qid,
        save=save_trace and q["question_type"] == "错题",
    )
    q["trace"] = t
    q["notes"] = study.notes(conn, qid)
    q["diagnostic"] = from_question(q)
    if q["diagnostic"]:
        last = conn.execute("SELECT id FROM diagnostic_runs WHERE qid=? ORDER BY rowid DESC LIMIT 1",
                            (qid,)).fetchone()
        q["diagnostic"]["latest"] = last[0] if last else None
    q["simulation_options"] = simulation_options(conn, kg, q["kp_primary"])
    q["reviews"] = [
        dict(r)
        for r in conn.execute(
            "SELECT ts,grade,correct,interval_days FROM reviews WHERE user_id=? AND question_id=? "
            "ORDER BY datetime(ts) DESC LIMIT 6",
            (USER_ID, qid),
        )
    ]
    q["similar"] = index.search_questions(conn, q["stem"], 4, tags, q["subject"], exclude=qid)
    q["answer_status"] = quality.check_answer(q["stem"], q["answer"])
    return q


def _next_qid(conn) -> str:
    last = conn.execute(
        "SELECT MAX(CAST(substr(id,2) AS INTEGER)) FROM questions WHERE id LIKE 'Q%'"
    ).fetchone()[0]
    return f"Q{(last or 0) + 1:03d}"


def _save_image(data):
    from io import BytesIO

    from PIL import Image, ImageOps

    try:
        if not data or len(data) > 12 * 1024**2:
            raise ValueError()
        with Image.open(BytesIO(data)) as im:
            if im.width * im.height > 16000000:
                raise ValueError()
            image = ImageOps.exif_transpose(im).convert("RGB")
            image.info.clear()
            out = BytesIO()
            image.save(out, "PNG")
    except Exception:
        return None, None
    name = uuid.uuid4().hex + ".png"
    folder = access.directory(DATA_DIR) / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(out.getvalue())
    return f"/uploads/{name}", out.getvalue()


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

    def log_message(self, fmt, *args):
        # URL 的查询参数可能含题干。日志仅保留方法、路由与状态码。
        if fmt.startswith('"%s"') and len(args) >= 2:
            sys.stderr.write("%s %s %s\n" % (self.command, urlparse(self.path).path, args[1]))
        elif fmt.startswith("处理失败"):
            sys.stderr.write(fmt % args + "\n")

    # -------- 响应工具
    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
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

    def text(
        self, body: str, code: int = 200, ctype: str = "text/plain; charset=utf-8", extra: dict | None = None
    ):
        self._send(code, body.encode("utf-8"), ctype, extra)

    def route(self):
        try:
            url = urlparse(self.path)
            path = url.path
            post = self.command == "POST"
            if not access.local_origin(self):
                return self.json({"error": "仅允许本机同源访问"}, 403)
            if not post and path == "/api/health":
                return self.json({"ok": True})
            if not post and not path.startswith(("/api/", "/uploads/", "/demo/")):
                return self.serve_static(path)
            if post and path == "/api/login":
                if not access.permit("login", 12):
                    return self.json({"error": "请稍后再登录"}, 429)
                return access.login(self, access.read_body(self, 2048).get("code"))
            uid = access.identify(self)
            if not uid:
                return self.json({"error": "请登录"}, 401)
            access.profile.set(uid)
            if post and path == "/api/logout":
                return access.logout(self)
            body = {}
            if post:
                large = path in {"/api/capture", "/api/import", "/api/study/materials", "/api/study/ocr",
                                 "/api/study/import-course", "/api/study/draft", "/api/study/submit"}
                body = access.read_body(self, 28 * 1024**2 if large else 64000)
                if large and not (0 < len(body.get("subject", "").strip()) <= 40):
                    return self.json({"error": "请先选择科目"}, 400)
            with access.account_lock():
                if path == "/api/study" or path.startswith("/api/study/"):
                    params = body if post else {k: v[0] for k, v in parse_qs(url.query).items()}
                    return self.study_request(path, params)
                if post:
                    return self.handle_api_post(path, body)
                if path.startswith("/uploads/"):
                    return self.serve_file(access.directory(DATA_DIR) / "uploads" / Path(path).name)
                if path.startswith("/demo/"):
                    return self.serve_file(DEMO_DIR / Path(path).name)
                return self.handle_api_get(path, parse_qs(url.query))
        except (ValueError, TypeError, OverflowError, AttributeError, KeyError):
            return self.json({"error": "请检查科目、内容长度与参数范围"}, 400)
        except (ConnectionError, TimeoutError):
            return
        except Exception as exc:
            self.log_message("处理失败 %s", type(exc).__name__)
            return self.json({"error": "请求处理失败，请检查服务与文件格式"}, 500)

    do_GET = do_POST = route

    def study_request(self, path, params):
        conn = get_conn()
        try:
            kg, _ = get_ctx(conn)
            with conn:
                result = study_api.dispatch(conn, kg, self.command, path, params)
            if path == "/api/study/import-course" and result["added"]:
                invalidate()
            return self.json(result)
        except ValueError as exc:
            return self.json({"error": str(exc)[:140] or "请检查输入"}, 400)
        finally:
            conn.close()

    def serve_static(self, path: str):
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (WEB_DIR / rel).resolve()
        if not target.is_relative_to(WEB_DIR.resolve()) or not target.is_file():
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
            if (
                path in {"/api/review/plan", "/api/review/today"}
                and "subject" in qs
                and qs["subject"][0].strip() not in _subject_names(kg)
            ):
                return self.json({"error": "科目不存在"}, 400)
            if path == "/api/rubrics":
                return self.json(rubric_llm.catalog(conn, include_disabled=(qs.get("all") or [""])[0] == "1"))
            if path == "/api/rubrics/management":
                return self.json({"rubrics": rubric_llm.list_rubrics(conn)})
            match = re.fullmatch(r"/api/rubrics/management/([^/]+)/versions", path)
            if match:
                try:
                    return self.json({"versions": rubric_llm.list_versions(conn, match.group(1))})
                except LookupError:
                    return self.json({"error": "找不到文本题型。"}, 404)
            if re.fullmatch(r"/api/rubrics/[0-9a-f]{32}", path):
                try:
                    return self.json(rubric_llm.detail(conn, path.rsplit("/", 1)[1]))
                except LookupError:
                    return self.json({"error": "找不到这次文本评分。"}, 404)
            if path == "/api/diagnostics/families":
                return self.json({"families": family_llm.list_families(conn)})
            match = re.fullmatch(r"/api/diagnostics/families/([^/]+)/versions", path)
            if match:
                try:
                    return self.json({"versions": family_llm.list_versions(conn, match.group(1))})
                except LookupError:
                    return self.json({"error": "找不到数值题型。"}, 404)
            if path == "/api/diagnostics":
                return self.json(diagnostics.catalog(conn))
            if re.fullmatch(r"/api/diagnostics/[0-9a-f]{32}", path):
                try:
                    return self.json(diagnostics.detail(conn, path.rsplit("/", 1)[1]))
                except Invalid as exc:
                    return self.json({"error":str(exc)},400)
                except LookupError:
                    return self.json({"error": "找不到这次验证。"}, 404)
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
                t["questions"] = index.similar_kp_questions(conn, kp, 6)
                node = kg.node(kp)
                t["node"] = {
                    "id": kp,
                    "name": node["name"],
                    "subject": node["subject"],
                    "chapter": node["chapter"],
                    "stage": node["stage"],
                }
                return self.json(t)
            if path == "/api/questions":
                limit = int((qs.get("limit") or ["100"])[0])
                subject = (qs.get("subject") or [None])[0]
                kp = (qs.get("kp") or [None])[0]
                query = (qs.get("q") or [""])[0].strip()
                if re.fullmatch(r"[Qq][0-9]{1,18}", query):
                    question_id = "Q" + query[1:].zfill(3)
                    items = list_questions(conn, subject=subject, kp=kp, question_id=question_id)
                elif query:
                    if len(query) > 500:
                        raise ValueError()
                    scope = [subject] if subject else _subject_names(kg)
                    n = max(1, min(limit, 50))
                    items = [
                        item for sub in scope for item in index.search_questions(conn, query, n, subject=sub)
                    ]
                    items.sort(
                        key=lambda item: (
                            query.casefold() not in item["stem"].casefold(),
                            -item["score"],
                            item["id"],
                        )
                    )
                    items = [x for x in items if not kp or x["kp_primary"] == kp][:n]
                    for item in items:
                        item["kp_tags"] = json.loads(item["kp_tags"] or "[]")
                else:
                    offset = max(0, int((qs.get("offset") or ["0"])[0]))
                    items = list_questions(
                        conn, limit=max(1, min(300, limit)), subject=subject, kp=kp, offset=offset
                    )
                for it in items:
                    it["kp_name"] = kg.name(it["kp_primary"])
                    it["can_diagnose"] = bool(from_question(it))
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
                    plan = get_plan(
                        conn, kg, subject=subject, max_questions=get_preferences(conn)["plan_per_subject"]
                    )
                    due = due_items(conn, kg, subject=subject)
                    return self.json(
                        {**due, "plan": plan, "plans": {subject: plan}, "subjects": _subject_names(kg),
                         "diagnostics": diagnostics.queue(conn, subject)}
                    )
                plans = _plans_by_subject(conn, kg)
                return self.json(
                    {
                        **due_items(conn, kg),
                        "diagnostics": diagnostics.queue(conn),
                        "plan": _merge_plans(plans),
                        "plans": plans,
                        "subjects": _subject_names(kg),
                    }
                )
            if path == "/api/review/plan":
                refresh = (qs.get("refresh") or ["0"])[0] in ("1", "true", "yes")
                subject = (qs.get("subject") or [""])[0].strip()
                if subject:
                    return self.json(
                        get_plan(
                            conn,
                            kg,
                            subject=subject,
                            refresh=refresh,
                            max_questions=get_preferences(conn)["plan_per_subject"],
                        )
                    )
                plans = _plans_by_subject(conn, kg, refresh=refresh)
                return self.json(_merge_plans(plans))
            if path == "/api/report/history":
                return self.json(
                    {
                        "reports": [
                            {"week": w, "report": json.loads(r)}
                            for w, r in conn.execute(
                                "SELECT week,payload FROM reports WHERE user_id=? ORDER BY week DESC LIMIT 12",
                                (USER_ID,),
                            )
                        ]
                    }
                )
            if path == "/api/report/weekly":
                rep = report.weekly(conn, kg)
                week = datetime.now().strftime("%G-W%V")
                with conn:
                    conn.execute("DELETE FROM reports WHERE user_id=? AND week=?", (USER_ID, week))
                    conn.execute(
                        "INSERT INTO reports(user_id,week,payload,created_at) VALUES(?,?,?,?)",
                        (USER_ID, week, json.dumps(rep, ensure_ascii=False), now_str()),
                    )
                if (qs.get("format") or [""])[0] == "md":
                    md = report.to_markdown(rep)
                    return self.text(
                        md,
                        200,
                        "text/markdown; charset=utf-8",
                        {"Content-Disposition": 'attachment; filename="weekly-report.md"'},
                    )
                return self.json(rep)
            if path == "/api/bench":
                return self.json(bench_mod.run_bench(conn, kg, index))
            if path == "/api/llm/status":
                return self.json(llm.status())
            return self.json({"error": "not found"}, 404)
        finally:
            conn.close()

    # -------- API POST
    def handle_api_post(self, path: str, body: dict):
        if path == "/api/rubrics/propose":
            conn = get_conn()
            try:
                return self.json(rubric_llm.propose(conn, body))
            except Invalid as exc:
                return self.json({"error": str(exc)}, 400)
            except llm.LLMError as exc:
                return self.json({"error": f"模型调用失败：{exc}"}, 400)
            finally:
                conn.close()
        if path == "/api/rubrics":
            conn = get_conn()
            try:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    result = rubric_llm.confirm(conn, body)
                return self.json(result)
            except Invalid as exc:
                return self.json({"error": str(exc)}, 400)
            finally:
                conn.close()
        if path == "/api/rubrics/start":
            conn = get_conn()
            try:
                return self.json(rubric_llm.start(conn, body))
            except Invalid as exc:
                return self.json({"error": str(exc)}, 400)
            except llm.LLMError as exc:
                return self.json({"error": f"模型调用失败：{exc}"}, 400)
            finally:
                conn.close()
        if re.fullmatch(r"/api/rubrics/[0-9a-f]{32}", path):
            conn = get_conn()
            try:
                return self.json(rubric_llm.answer(conn, path.rsplit("/", 1)[1], body))
            except Invalid as exc:
                return self.json({"error": str(exc)}, 400)
            except rubric_llm.Stale:
                return self.json({"error": "这次评分已结束或进度已更新，请刷新。"}, 409)
            except LookupError:
                return self.json({"error": "找不到这次文本评分。"}, 404)
            except llm.LLMError as exc:
                return self.json({"error": f"模型调用失败：{exc}"}, 400)
            finally:
                conn.close()
        if path == "/api/diagnostics/families/update":
            conn = get_conn()
            try:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    result = family_llm.update_family(conn, body)
                return self.json(result)
            except Invalid as exc:
                return self.json({"error": str(exc)}, 400)
            except LookupError:
                return self.json({"error": "找不到要更新的扩展题型。"}, 404)
            finally:
                conn.close()
        if path == "/api/rubrics/update":
            conn = get_conn()
            try:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    result = rubric_llm.update_rubric(conn, body)
                return self.json(result)
            except Invalid as exc:
                return self.json({"error": str(exc)}, 400)
            except LookupError:
                return self.json({"error": "找不到要更新的文本题型。"}, 404)
            finally:
                conn.close()
        if path in ("/api/diagnostics/families/rollback", "/api/rubrics/rollback"):
            conn = get_conn()
            try:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    if path.startswith("/api/rubrics"):
                        result = rubric_llm.rollback(conn, body)
                    else:
                        result = family_llm.rollback(conn, body)
                return self.json(result)
            except Invalid as exc:
                return self.json({"error": str(exc)}, 400)
            except LookupError:
                return self.json({"error": "找不到要恢复的历史版本。"}, 404)
            finally:
                conn.close()
        if path in ("/api/diagnostics/families/enabled", "/api/rubrics/enabled"):
            conn = get_conn()
            ident = str(body.get("id") or "").strip()
            try:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    if path.startswith("/api/rubrics"):
                        result = rubric_llm.set_enabled(conn, ident, body.get("enabled"))
                    else:
                        result = family_llm.set_enabled(conn, ident, body.get("enabled"))
                return self.json(result)
            except Invalid as exc:
                return self.json({"error": str(exc)}, 400)
            except LookupError:
                return self.json({"error": "找不到要管理的扩展题型。"}, 404)
            finally:
                conn.close()
        if path == "/api/diagnostics/match":
            conn = get_conn()
            try:
                qid = str(body.get("qid") or "").strip()
                q = get_question(conn, qid) if qid else None
                if not q:
                    return self.json({"error": "找不到题目。"}, 404)
                return self.json(family_llm.match_question(conn, q))
            except Invalid as exc:
                return self.json({"error": str(exc)}, 400)
            except llm.LLMError as exc:
                return self.json({"error": f"模型调用失败：{exc}"}, 400)
            finally:
                conn.close()
        if path == "/api/diagnostics/families/propose":
            conn = get_conn()
            try:
                return self.json(family_llm.propose(conn, body))
            except Invalid as exc:
                return self.json({"error": str(exc)}, 400)
            except llm.LLMError as exc:
                return self.json({"error": f"模型调用失败：{exc}"}, 400)
            finally:
                conn.close()
        if path == "/api/diagnostics/families":
            conn = get_conn()
            try:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    result = family_llm.confirm(conn, body)
                return self.json(result)
            except Invalid as exc:
                return self.json({"error": str(exc)}, 400)
            finally:
                conn.close()
        if re.fullmatch(r"/api/diagnostics(?:/[0-9a-f]{32})?", path):
            conn = get_conn()
            try:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    if path == "/api/diagnostics":
                        result = diagnostics.start(conn, body)
                    else:
                        result = diagnostics.answer(conn, path.rsplit("/", 1)[1], body)
                return self.json(result)
            except Invalid as exc:
                return self.json({"error": str(exc)}, 400)
            except diagnostics.Stale:
                return self.json({"error": "进度已更新或尚未到复测时间，请刷新查看。"}, 409)
            except LookupError:
                return self.json({"error": "找不到这次验证。"}, 404)
            finally:
                conn.close()
        if path == "/api/capture":
            return self.capture(body)
        if path == "/api/import":
            return self.import_file(body)
        if path in ("/api/kg/enrich", "/api/kg/confirm"):
            subject = (body.get("subject") or "").strip()
            if not subject:
                return self.json({"error": "subject required"}, 400)
            conn = get_conn()
            try:
                kg, _ = get_ctx(conn)
                if path.endswith("confirm"):
                    result = webkb.confirm(conn, subject, body["proposal_id"])
                    invalidate()
                else:
                    result = webkb.enrich_subject(conn, kg, subject)
                return self.json({"ok": True, "result": result})
            finally:
                conn.close()
        if path == "/api/questions":
            return self.create_question(body)
        if re.fullmatch(r"/api/questions/[A-Za-z0-9_-]+/simulate", path):
            conn = get_conn()
            try:
                q = get_question(conn, path.split("/")[3])
                if not q:
                    return self.json({"error": "未找到题目"}, 404)
                kg, _ = get_ctx(conn)
                return self.json(simulate(conn, kg, q, body["kp_id"], body["mastery"]))
            finally:
                conn.close()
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
                return self.json(result)
            finally:
                conn.close()
        if path == "/api/settings/preferences":
            return self.save_preferences(body)
        if re.fullmatch(r"/api/questions/[A-Za-z0-9_-]+/answer", path):
            from contextlib import closing

            with closing(get_conn()) as conn, conn:
                qid = path.split("/")[3]
                q = get_question(conn, qid)
                answer = body.get("answer", "").strip()
                if not q or not 0 < len(answer) <= (8000 if q.get("paper_item") else 1800) or quality.check_answer(q["stem"], answer) == "冲突":
                    return self.json({"error": "答案无效或与验算结果冲突"}, 400)
                conn.execute("UPDATE questions SET answer=? WHERE id=?", (answer, qid))
                conn.execute("DELETE FROM plans")
            return self.json({"ok": True})
        return self.json({"error": "not found"}, 404)

    # -------- 具体接口
    def capture(self, body: dict):
        data_url = body.get("image") or ""
        manual = normalize(body.get("text") or "")
        image_bytes = _decode_data_url(data_url) if data_url else None
        image_url, image_bytes = _save_image(image_bytes) if data_url else (None, None)
        if data_url and not image_bytes and not manual:
            return self.json({"error": "图片无法读取或过大，请换图或粘贴题干"}, 400)
        if len(manual) > 6000:
            raise ValueError()
        demo_name = body.get("demo") or ""
        if demo_name and not image_bytes:
            candidate = DEMO_DIR / Path(demo_name).name
            if candidate.is_file():
                image_bytes = candidate.read_bytes()
                image_url = f"/demo/{candidate.name}"
        capture = ocr.analyze(image_bytes, manual, body.get("formula_only") is True)
        if image_url:
            capture["image_url"] = image_url

        conn = get_conn()
        try:
            kg, index = get_ctx(conn)
            text = capture.get("text") or manual
            subject_hint = (body.get("subject") or "").strip()
            understanding = None
            if text.strip():
                from .core.understand import understand

                understanding = understand(
                    conn,
                    kg,
                    index,
                    text,
                    subject_hint=subject_hint,
                    engine=body.get("engine") or "auto",
                    formulas=capture.get("formulas") or [],
                )
                from .core.question_gen import answer_question

                primary = next((x["id"] for x in understanding["knowledge_points"]), None)
                understanding["answer"] = (
                    quality.solve(text)
                    or understanding.get("answer")
                    or (answer_question(conn, kg, primary, text) if primary and kg.has(primary) else "")
                )
                understanding["answer_status"] = quality.check_answer(text, understanding["answer"])
                capture["steps"].append(
                    {
                        "name": "知识点检索",
                        "status": "ok",
                        "detail": f"{understanding.get('engine')} · 主知识点 "
                        f"{(understanding.get('knowledge_points') or [{}])[0].get('name', '未命中')}",
                    }
                )
            conn.commit()  # 只保留临时候选，未改变图谱或复习状态。
            return self.json({"capture": capture, "understanding": understanding})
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
        return self.json({"ok": True, "filename": filename, "count": len(items), "items": items})

    def create_question(self, body: dict):
        stem = normalize(body.get("stem") or "")
        if not stem:
            return self.json({"error": "题干不能为空"}, 400)
        conn = get_conn()
        try:
            kg, index = get_ctx(conn)
            subject = (body.get("subject") or "").strip()
            custom_kp = (body.get("custom_kp") or "").strip()
            if not 0 < len(subject) <= 40 or len(stem) > 6000 or len(custom_kp) > 64:
                raise ValueError()
            conn.execute("BEGIN IMMEDIATE")
            match = quality.exact(conn, subject, stem)
            if match:
                q = build_question_detail(conn, kg, index, match["id"])
                return self.json(
                    {"ok": True, "duplicate": True, "question": q, "trace": q["trace"], "mastery_updates": {}}
                )
            qid = _next_qid(conn)
            kp_ids = list(dict.fromkeys(body.get("kp_ids") or []))
            auto_created = False
            if len(kp_ids) > 6 or any(not isinstance(k, str) for k in kp_ids):
                raise ValueError()
            if any(k.startswith("draft_") for k in kp_ids):
                try:
                    kp_ids = webkb.resolve_drafts(conn, subject, kp_ids)
                except ValueError:
                    return self.json({"error": "候选知识点已失效，请重新识别"}, 400)
                kg = KnowledgeGraph.load(conn)
                auto_created = True
            if any(not kg.has(k) or kg.node(k)["subject"] != subject for k in kp_ids):
                return self.json({"error": "知识点须属于当前科目，最多选择六个"}, 400)
            if custom_kp:
                kid = webkb.insert_node(conn, subject, custom_kp)
                kg = KnowledgeGraph.load(conn)
                kp_ids = list(dict.fromkeys([kid, *kp_ids]))[:6]
            if not kp_ids:
                kp_ids = [c["id"] for c in index.search_kps(stem, 1, subject=subject)]
            if not kp_ids:
                auto = webkb.auto_supplement(conn, kg, subject, stem)
                if auto:
                    kp_ids = [c["id"] for c in auto]
                    kg = KnowledgeGraph.load(conn)
                    auto_created = True
            if not kp_ids:
                return self.json({"error": "未能关联知识点，自动补充失败，请稍后重试"}, 400)
            primary = kp_ids[0]
            plain, formulas = split_stem(stem)
            if body.get("formulas"):
                formulas = body["formulas"]
            answer = str(body.get("answer") or "").strip()
            if not answer:
                from .core.question_gen import answer_question

                answer = answer_question(conn, kg, primary, stem)
            if len(answer) > 1800 or quality.check_answer(stem, answer) == "冲突":
                return self.json({"error": "答案与验算结果冲突，请核对"}, 400)
            if (
                not isinstance(formulas, list)
                or len(formulas) > 100
                or any(not isinstance(f, str) for f in formulas)
            ):
                raise ValueError()
            image = body.get("image_path") or ""
            if image and not re.fullmatch(r"/(?:uploads|demo)/[\w.-]+\.(?:png|jpg|jpeg)", image):
                raise ValueError()
            if not 0.0 <= float(body.get("difficulty", 0.5)) <= 1:
                raise ValueError()
            analysis = body.get("analysis") or ""
            steps = body.get("solution_steps") or []
            if steps:
                analysis = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(steps))
            emb = vectorize(stem)
            qtype = str(body.get("question_type") or "错题").strip()
            if qtype not in ("错题", "普通题", "例题"):
                raise ValueError()
            ocr_score = body.get("ocr_confidence")
            if ocr_score is not None and not 0 <= float(ocr_score) <= 1:
                raise ValueError()
            conn.execute(
                "INSERT INTO questions(id,subject,stem,plain,formulas,answer,analysis,image_path,"
                "ocr_engine,ocr_confidence,kp_primary,kp_tags,error_type,error_cause,difficulty,"
                "source,question_type,engine,created_at,embedding) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    qid,
                    subject,
                    stem,
                    plain,
                    json.dumps(formulas, ensure_ascii=False),
                    answer,
                    analysis,
                    body.get("image_path") or "",
                    body.get("ocr_engine") or "manual",
                    body.get("ocr_confidence"),
                    primary,
                    json.dumps(kp_ids, ensure_ascii=False),
                    (body.get("error_type") or "程序性错误") if qtype == "错题" else "",
                    (body.get("error_cause") or "") if qtype == "错题" else "",
                    float(body.get("difficulty", 0.5)),
                    "user",
                    qtype,
                    body.get("engine") or "offline-rule",
                    now_str(),
                    pack(emb),
                ),
            )
            quality.index_question(conn, qid, subject, stem)
            conn.execute("DELETE FROM plans")
            t = infer(
                conn,
                kg,
                kp_ids,
                error_type=(body.get("error_type") or "程序性错误") if qtype == "错题" else "",
                question_id=qid,
                save=qtype == "错题",
            )
            # 可用反例核验的题目只使用已确认的考点，不再连带扣减推测的先修点。
            updates = {}
            if qtype == "错题":
                supported = from_question({"id": qid, "subject": subject, "stem": stem})
                updates = apply_error_evidence(conn, kg, t, direct_only=bool(supported))
            for kid, change in updates.items():
                change["name"] = kg.name(kid)
            conn.commit()
            if custom_kp or auto_created:
                invalidate()
                kg, index = get_ctx(conn)
            detail = build_question_detail(conn, kg, index, qid)
            return self.json({"ok": True, "question": detail, "trace": t, "mastery_updates": updates})
        finally:
            conn.close()

    def recompute_trace(self, qid: str):
        conn = get_conn()
        try:
            kg, index = get_ctx(conn)
            detail = build_question_detail(conn, kg, index, qid, save_trace=True)
            if not detail:
                return self.json({"error": "question not found"}, 404)
            conn.commit()
            return self.json({"ok": True, "trace": detail["trace"]})
        finally:
            conn.close()

    def review_grade(self, body: dict):
        kp_id = body.get("kp_id") or ""
        grade = int(body.get("grade", 0))
        conn = get_conn()
        try:
            kg, _ = get_ctx(conn)
            if not kg.has(kp_id):
                return self.json({"error": "unknown kp"}, 404)
            if grade not in (1, 2, 3, 4):
                raise ValueError()
            qid = body.get("question_id")
            day = now_str()[:10]
            sub = kg.node(kp_id)["subject"]
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM finished WHERE day=? AND qid=?", (day, qid)).fetchone():
                return self.json({"error": "今天已评分"}, 409)
            row = conn.execute(
                "SELECT payload FROM plans WHERE user_id=? AND date=?", (USER_ID, day + "|" + sub)
            ).fetchone()
            tasks = json.loads(row[0])["tasks"] if row else []
            task = next((t for t in tasks if t["question_id"] == qid and t["kp_id"] == kp_id), None)
            if not task and body.get("personal") is True:
                task = task_for_record(conn, kg, qid, kp_id, sub)
            if not task:
                return self.json({"error": "请刷新今日计划"}, 409)
            conn.execute(
                "INSERT INTO finished VALUES(?,?,?,?)", (day, qid, sub, json.dumps(task, ensure_ascii=False))
            )
            result = grade_review(conn, kg, kp_id, grade, qid)
            if body.get("personal") is True:
                study.clear_plan(conn, sub)
            conn.commit()
            return self.json({"ok": True, "result": result, "readiness": readiness(conn, kg, kp_id)})
        finally:
            conn.close()

    def save_preferences(self, body: dict):
        conn = get_conn()
        try:
            prefs = save_preferences(conn, body)
            return self.json({"ok": True, "preferences": prefs})
        finally:
            conn.close()


def main():
    for uid in access.configure():
        access.profile.set(uid)
        init_db(with_demo=True)
    with access.Server(("127.0.0.1", 8787), Handler) as server:
        lan = ai_api.start_background("0.0.0.0", 8788)
        print("错题溯源 http://127.0.0.1:8787", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if lan:
                lan.shutdown()
                lan.server_close()


if __name__ == "__main__":
    main()
