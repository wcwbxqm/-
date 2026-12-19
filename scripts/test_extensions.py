# -*- coding: utf-8 -*-
"""检查新增但不在原 selftest 里的能力：语义模型、校准、合成数据、发布包。"""
from __future__ import annotations

import base64
import json
import os
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PASS = 0
FAIL = 0


def check(name: str, condition: bool, detail: str = ""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  [PASS] {name}" + (f" ({detail})" if detail else ""))
    else:
        FAIL += 1
        print(f"  [FAIL] {name} -> {detail}")


def main():
    from cuoti.core.semantic import SemanticEmbedder
    from cuoti.core.config import SEMANTIC_MODEL_DIR

    emb = SemanticEmbedder()
    if Path(SEMANTIC_MODEL_DIR).exists():
        check("语义模型可加载", emb.available and emb.dim > 0, f"{emb.backend}/{emb.dim}")
    else:
        check("语义模型缺失时回退", not emb.available, "未下载模型，使用哈希回退")

    cal = ROOT / "data" / "trace_calibration.json"
    if cal.exists():
        data = json.loads(cal.read_text(encoding="utf-8"))
        check("温度校准文件", 0.01 <= float(data.get("temperature", 0)) <= 1.0,
              f"T={data.get('temperature')} ECE {data.get('ece_before')}->{data.get('ece_after')}")
    else:
        check("温度校准文件", False, "缺失")

    meta = ROOT / "data" / "synthetic" / "meta.json"
    if meta.exists():
        m = json.loads(meta.read_text(encoding="utf-8"))
        check("合成数据规模", m.get("trace_cases", 0) >= 20000
              and m.get("students", 0) >= 1000 and m.get("review_events", 0) >= 100000,
              f"trace={m.get('trace_cases')} students={m.get('students')} events={m.get('review_events')}")
    else:
        check("合成数据规模", False, "data/synthetic/meta.json 缺失")

    zips = sorted((ROOT / "dist").glob("*.zip"))
    if zips:
        z = zipfile.ZipFile(zips[-1])
        names = set(z.namelist())
        check("发布包排除敏感/大文件", ".env" not in names
              and not any(n.startswith("data/synthetic/") for n in names)
              and not any(n.startswith("data/models/") for n in names))
        check("发布包包含校准与最新评测", "data/trace_calibration.json" in names
              and "data/results.json" in names)
        if "data/results.json" in names:
            res = json.loads(z.read("data/results.json").decode("utf-8"))
            check("发布包评测版本", res.get("bench_version") == 2
                  and res.get("trace", {}).get("samples") == 5000,
                  f"version={res.get('bench_version')} samples={res.get('trace', {}).get('samples')}")
    else:
        check("发布包", False, "dist/*.zip 不存在，请先运行 package_release.py")

    # 主应用 Basic Auth 检查（不启动服务器，只测 Handler 认证函数）
    from cuoti.app import Handler
    old_user = os.environ.get("MAIN_AUTH_USER")
    old_pw = os.environ.get("MAIN_AUTH_PASSWORD")
    try:
        os.environ["MAIN_AUTH_USER"] = "u"
        os.environ["MAIN_AUTH_PASSWORD"] = "p"
        good = SimpleNamespace(headers={"Authorization": "Basic " + base64.b64encode(b"u:p").decode()})
        bad = SimpleNamespace(headers={})
        check("主应用 Basic Auth", Handler._auth_ok(good) and not Handler._auth_ok(bad))
    finally:
        os.environ.pop("MAIN_AUTH_USER", None)
        os.environ.pop("MAIN_AUTH_PASSWORD", None)
        if old_user is not None:
            os.environ["MAIN_AUTH_USER"] = old_user
        if old_pw is not None:
            os.environ["MAIN_AUTH_PASSWORD"] = old_pw

    # AI API token 检查
    from cuoti import ai_api
    old_token = os.environ.get("AI_API_TOKEN")
    try:
        os.environ["AI_API_TOKEN"] = "t"
        good = SimpleNamespace(headers={"X-API-Key": "t"})
        bad = SimpleNamespace(headers={})
        check("AI API token", ai_api._token_ok(good) and not ai_api._token_ok(bad))
    finally:
        if old_token is None:
            os.environ.pop("AI_API_TOKEN", None)
        else:
            os.environ["AI_API_TOKEN"] = old_token

    print(f"\n扩展检查：{PASS} 通过，{FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
