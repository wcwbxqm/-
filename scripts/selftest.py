# -*- coding: utf-8 -*-
"""端到端自测：在临时数据库上启动独立端口，覆盖核心 API。

运行： python scripts/selftest.py
不会修改演示用的 data/app.db。
"""

from __future__ import annotations

import base64
import json
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import os
import secrets

temp = tempfile.TemporaryDirectory(prefix="cuoti_selftest_")
token = secrets.token_urlsafe(18)
os.environ.update(
    CUOTI_DATA_DIR=temp.name,
    CUOTI_USERS="{}",
    CUOTI_LOCAL_TOKEN=token,
    MAIN_AUTH_USER="",
    MAIN_AUTH_PASSWORD="",
    LLM_API_KEY="",
    CUOTI_WEB_SEARCH="0",
    CUOTI_AI_TOKENS="{}",
    AI_API_TOKEN="",
    CUOTI_SEED_HISTORY="0",
)
from cuoti import access
from cuoti.core import db as dbmod

access.configure()
dbmod.init_db(with_demo=True)
from cuoti import app as appmod  # noqa: E402


class QuietHandler(appmod.Handler):
    def log_message(self, fmt, *args):  # 安静一点
        pass


server = access.Server(("127.0.0.1", 0), QuietHandler)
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
    with urllib.request.urlopen(
        urllib.request.Request(BASE + path, headers={"X-API-Key": token}), timeout=30
    ) as resp:
        return resp.status, resp.read().decode("utf-8")


def get_json(path: str):
    code, body = get(path)
    return code, json.loads(body)


def post_json(path: str, payload: dict):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method="POST",
        headers={"X-API-Key": token, "Content-Type": "application/json; charset=utf-8"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def main():
    print(f"selftest on {BASE}  (db={dbmod.DB_PATH})")

    code, st = get_json("/api/state")
    check(
        "GET /api/state",
        code == 200 and st["stats"]["questions"] == 172 and {q["subject"]: q["total"] for q in st["courses"]} == {"分布式计算": 11, "计算机图形学": 11},
        f"questions={st['stats']['questions']}",
    )
    check(
        "首页返回每日题目计划",
        st["plan"]["total"] >= 1 and len(st["due_preview"]) >= 1,
        f"plan={st['plan']['total']}",
    )
    check("state.llm 字段完整", "mode" in st["llm"] and "model" in st["llm"])
    check(
        "分布式计算初始未评分，保留图形学练习示例",
        not st["recent_traces"] and {q["subject"]: q["practiced"] for q in st["courses"]} == {"分布式计算": 0, "计算机图形学": 11},
    )

    code, kg = get_json("/api/kg")
    check(
        "GET /api/kg",
        code == 200 and len(kg["nodes"]) == 105 and len(kg["edges"]) == 97,
        f"nodes={len(kg['nodes'])}, edges={len(kg['edges'])}",
    )

    code, tr = get_json("/api/kg/trace?kp=shu_ercizonghe")
    names = [c["name"] for c in tr["chain"]]
    check(
        "溯源链 Q001 案例",
        code == 200
        and tr["start_name"] == "因式分解"
        and tr["root_name"] == "二次函数顶点式与最值"
        and len(names) == 5,
        " -> ".join(names),
    )

    code, cap = post_json(
        "/api/capture",
        {
            "subject": "数学",
            "image": "data:image/png;base64,"
            + base64.b64encode((ROOT / "data/demo_images/q1_quadratic.png").read_bytes()).decode(),
        },
    )
    u = cap.get("understanding") or {}
    kp0 = (u.get("knowledge_points") or [{}])[0]
    check(
        "POST /api/capture（演示图）",
        code == 200
        and cap["capture"]["engine"] == "rapidocr"
        and cap["capture"]["text"] != ""
        and kp0.get("id") == "shu_dingshi",
        f"kp={kp0.get('name')} conf={u.get('confidence')}",
    )
    check(
        "图像质检与公式识别", cap["capture"]["quality"]["score"] > 0 and len(cap["capture"]["formulas"]) >= 1
    )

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
    check("保存后生成补漏链", t.get("start_name") == "因式分解" and "配方法" in chain, " -> ".join(chain))
    check(
        "统一保存为普通题且不扣掌握度",
        q.get("question_type") == "普通题" and not (saved.get("mastery_updates") or {}),
        f"type={q.get('question_type')}, updates={len(saved.get('mastery_updates') or {})}",
    )

    code, updated = get_json("/api/state")
    check("首页题目记录包含新题", code == 200 and any(
        r["id"] == new_id for r in updated["recent_questions"]
    ))
    check("普通题不写入个人错题", code == 200 and not any(
        r["question_id"] == new_id for r in updated["recent_traces"]
    ))
    code, detail = get_json(f"/api/questions/{new_id}")
    check(
        "GET /api/questions/{id}",
        code == 200 and detail["id"] == new_id and detail["trace"]["root_cause"] != "",
    )

    code, rv = get_json("/api/review/today")
    check("GET /api/review/today", code == 200 and len(rv["items"]) > 0, f"items={len(rv['items'])}")
    plan = rv.get("plan") or {}
    check(
        "每日计划包含具体题目",
        code == 200
        and plan.get("total", 0) >= 1
        and all(t.get("question_id") for t in plan.get("tasks", [])),
        f"tasks={plan.get('total')}",
    )

    task = plan["tasks"][0]
    before = plan.get("done", 0)
    code, gr = post_json(
        "/api/review/grade", {"kp_id": task["kp_id"], "question_id": task["question_id"], "grade": 3}
    )
    r = gr.get("result") or {}
    check(
        "POST /api/review/grade",
        code == 200 and r.get("interval_days", 0) > 0,
        f"{r.get('name')} interval={r.get('interval_days')}d",
    )
    code, plan2 = get_json("/api/review/plan")
    done_task = next((t for t in plan2["tasks"] if t["question_id"] == task["question_id"]), None)
    check(
        "完成状态回写每日计划",
        code == 200 and plan2["done"] == before + 1 and done_task and done_task["done"],
        f"done={plan2['done']}/{plan2['total']}",
    )

    code, rep = get_json("/api/report/weekly")
    check(
        "GET /api/report/weekly",
        code == 200 and rep["summary"]["total_questions"] >= 39 and len(rep["plan"]) > 0,
        f"new={rep['summary']['new_questions']} plan={len(rep['plan'])}",
    )
    code, md = get("/api/report/weekly?format=md")
    check("报告 Markdown 导出", code == 200 and "# 课程备考" in md and "溯源链" in md)

    code, bench = get_json("/api/bench")
    check(
        "GET /api/bench",
        code == 200 and 0 <= bench["trace"]["top3"] <= 1,
        f"top1={bench['trace']['top1']}, top3={bench['trace']['top3']}",
    )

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
        temp.cleanup()
    sys.exit(code)
