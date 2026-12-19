# -*- coding: utf-8 -*-
"""端到端自测：在临时数据库上启动独立端口，覆盖核心 API。

运行： python scripts/selftest.py
不会修改演示用的 data/app.db。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cuoti.core import db as dbmod  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="cuoti_selftest_"))
dbmod.DB_PATH = TMP / "test.db"
dbmod.init_db(reset=True)

from http.server import ThreadingHTTPServer  # noqa: E402

from cuoti import app as appmod  # noqa: E402

# 自测服务不启用主应用登录；真实运行时 .env 中的 MAIN_AUTH_* 仍生效。
os.environ["MAIN_AUTH_USER"] = ""
os.environ["MAIN_AUTH_PASSWORD"] = ""


class QuietHandler(appmod.Handler):
    def log_message(self, fmt, *args):  # 安静一点
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
PORT = server.server_port
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{PORT}"

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = ""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}" + (f"  ({detail})" if detail else ""))
    else:
        FAIL += 1
        print(f"  [FAIL] {name}" + (f"  -> {detail}" if detail else ""))


def get(path: str):
    with urllib.request.urlopen(BASE + path, timeout=30) as resp:
        return resp.status, resp.read().decode("utf-8")


def get_json(path: str):
    code, body = get(path)
    return code, json.loads(body)


def post_json(path: str, payload: dict):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        BASE + path, data=data, method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def main():
    print(f"selftest on {BASE}  (db={dbmod.DB_PATH})")

    code, st = get_json("/api/state")
    check("GET /api/state", code == 200 and st["stats"]["questions"] == 170,
          f"questions={st['stats']['questions']}")
    check("首页返回每日题目计划", st["plan"]["total"] >= 1 and len(st["due_preview"]) >= 1,
          f"plan={st['plan']['total']}")
    check("state.llm 字段完整", "mode" in st["llm"] and "model" in st["llm"])
    check("state.embedding_backend 字段", bool(st["stats"].get("embedding_backend")),
          st["stats"].get("embedding_backend"))
    check("state 首页溯源回退", len(st["recent_traces"]) >= 1)

    code, kg = get_json("/api/kg")
    check("GET /api/kg", code == 200 and len(kg["nodes"]) == 119 and len(kg["edges"]) == 160,
          f"nodes={len(kg['nodes'])}, edges={len(kg['edges'])}")

    code, tr = get_json("/api/kg/trace?kp=shu_ercizonghe")
    names = [c["name"] for c in tr["chain"]]
    check("溯源链 Q001 案例", code == 200 and tr["start_name"] == "因式分解"
          and tr["root_name"] == "二次函数顶点式与最值" and len(names) == 5,
          " -> ".join(names))

    code, cap = post_json("/api/capture", {"demo": "q1_quadratic.png"})
    u = cap.get("understanding") or {}
    kp0 = (u.get("knowledge_points") or [{}])[0]
    check("POST /api/capture（演示图）", code == 200 and cap["capture"]["text"] != ""
          and kp0.get("id") == "shu_dingshi",
          f"kp={kp0.get('name')} conf={u.get('confidence')}")
    check("图像质检与公式识别", cap["capture"]["quality"]["score"] > 0
          and len(cap["capture"]["formulas"]) >= 1)

    payload = {
        "subject": u.get("subject", "数学"),
        "stem": u.get("stem", ""),
        "formulas": u.get("formulas", []),
        "answer": u.get("answer", ""),
        "error_type": u.get("error_type", "程序性错误"),
        "error_cause": u.get("error_cause", ""),
        "difficulty": u.get("difficulty", 0.5),
        "kp_ids": [k["id"] for k in u["knowledge_points"][:2]],
        "solution_steps": u.get("solution_steps", []),
        "image_path": cap["capture"].get("image_url", ""),
        "ocr_engine": cap["capture"].get("engine", "demo"),
        "ocr_confidence": cap["capture"].get("confidence", 1.0),
        "engine": u.get("engine", "offline-rule"),
    }
    code, saved = post_json("/api/questions", payload)
    q = saved.get("question") or {}
    t = saved.get("trace") or {}
    chain = [c["name"] for c in t.get("chain", [])]
    new_id = q.get("id", "")
    check("POST /api/questions 入库", code == 200 and new_id.startswith("Q") and new_id != "", new_id)
    check("保存后自动生成补漏链", t.get("start_name") == "因式分解"
          and "配方法" in chain, " -> ".join(chain))
    check("掌握度证据回写", len(saved.get("mastery_updates") or {}) >= 1,
          str(len(saved.get("mastery_updates") or {})))

    code, detail = get_json(f"/api/questions/{new_id}")
    check("GET /api/questions/{id}", code == 200 and detail["id"] == new_id
          and detail["trace"]["root_cause"] != "")

    code, search = get_json("/api/questions?q=UDP&limit=10")
    check("GET /api/questions?q= 语义/词面检索", code == 200 and search["total"] >= 1,
          f"hits={search['total']}")

    # 外部 Origin 的写请求必须被拒绝（默认 Basic Auth 未开启，仅测试 CSRF 防护）
    req = urllib.request.Request(
        BASE + "/api/questions", data=b"{}", method="POST",
        headers={"Content-Type": "application/json", "Origin": "http://evil.example"})
    try:
        urllib.request.urlopen(req, timeout=30)
        blocked = False
    except urllib.error.HTTPError as e:
        blocked = e.code == 403
    check("外部 Origin 写请求拒绝", blocked)

    code, rv = get_json("/api/review/today")
    check("GET /api/review/today", code == 200 and len(rv["items"]) > 0,
          f"items={len(rv['items'])}")
    plan = rv.get("plan") or {}
    check("每日计划包含具体题目", code == 200 and plan.get("total", 0) >= 1
          and all(t.get("question_id") for t in plan.get("tasks", [])),
          f"tasks={plan.get('total')}")

    task = plan["tasks"][0]
    before = plan.get("done", 0)
    code, gr = post_json("/api/review/grade", {"kp_id": task["kp_id"],
                                               "question_id": task["question_id"], "grade": 3})
    r = gr.get("result") or {}
    check("POST /api/review/grade", code == 200 and r.get("interval_days", 0) > 0,
          f"{r.get('name')} interval={r.get('interval_days')}d")
    code, plan2 = get_json("/api/review/plan")
    done_task = next((t for t in plan2["tasks"] if t["question_id"] == task["question_id"]), None)
    check("完成状态回写每日计划", code == 200 and plan2["done"] == before + 1
          and done_task and done_task["done"],
          f"done={plan2['done']}/{plan2['total']}")

    code, rep = get_json("/api/report/weekly")
    check("GET /api/report/weekly", code == 200 and rep["summary"]["total_questions"] >= 39
          and len(rep["plan"]) > 0,
          f"new={rep['summary']['new_questions']} plan={len(rep['plan'])}")
    code, md = get("/api/report/weekly?format=md")
    check("报告 Markdown 导出", code == 200 and "# 错题溯源" in md and "溯源链" in md)
    code, hist = get_json("/api/reports")
    check("GET /api/reports 历史接口", code == 200 and len(hist.get("items") or []) >= 1,
          f"history={len(hist.get('items') or [])}")

    code, bench = get_json("/api/bench")
    check("GET /api/bench", code == 200 and bench["trace"]["top3"] > 0.9,
          f"top1={bench['trace']['top1']}, top3={bench['trace']['top3']}")
    check("bench 后端与缓存版本", bool(bench.get("embedding_backend"))
          and bench.get("bench_version") is not None,
          f"{bench.get('embedding_backend')} v{bench.get('bench_version')}")

    code, health = get_json("/api/health")
    check("GET /api/health", code == 200 and health["ok"])

    print(f"\n结果：{PASS} 通过，{FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        code = main()
    finally:
        server.shutdown()
        server.server_close()
    sys.exit(code)





