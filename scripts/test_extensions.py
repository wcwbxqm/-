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

    check("旧语义缓存已清理", not (ROOT / "data" / "semantic_cache.npz").exists())
    public = ROOT / "docs" / "公开题库自查.json"
    try:
        head = public.read_bytes()[:2]
        json.loads(public.read_text(encoding="utf-8"))
        check("公开题库自查 JSON 为 UTF-8", head not in (b"\xff\xfe", b"\xfe\xff"))
    except Exception:
        check("公开题库自查 JSON 为 UTF-8", False)

    zips = sorted((ROOT / "dist").glob("*.zip"),
                  key=lambda p: p.stat().st_mtime_ns, reverse=True)
    if zips:
        z = zipfile.ZipFile(zips[0])
        names = set(z.namelist())
        prefix = "cuoti-trace/"

        def has(rel):
            return rel in names or prefix + rel in names

        check("发布包排除敏感/大文件", not has(".env")
              and not any(n.startswith(("data/synthetic/", "data/models/"))
                          or n.startswith((prefix + "data/synthetic/", prefix + "data/models/"))
                          for n in names))
        check("发布包包含校准与最新评测", has("data/trace_calibration.json")
              and has("data/results.json"))
        if has("data/results.json"):
            raw = z.read(prefix + "data/results.json") if prefix + "data/results.json" in names \
                else z.read("data/results.json")
            res = json.loads(raw.decode("utf-8"))
            check("发布包评测版本", res.get("bench_version") == 2
                  and res.get("trace", {}).get("samples") == 5000,
                  f"version={res.get('bench_version')} samples={res.get('trace', {}).get('samples')}")
    else:
        check("发布包", False, "dist/*.zip 不存在，请先运行 package_release.py")

    # 主应用 Basic Auth 与 AI token 检查（使用远程更新后的统一 access 层）
    from cuoti import access
    names = ["MAIN_AUTH_USER", "MAIN_AUTH_PASSWORD", "AI_API_TOKEN",
             "CUOTI_USERS", "CUOTI_LOCAL_TOKEN", "CUOTI_AI_TOKENS"]
    old = {name: os.environ.get(name) for name in names}
    try:
        for name in names:
            os.environ.pop(name, None)
        os.environ["MAIN_AUTH_USER"] = "u"
        os.environ["MAIN_AUTH_PASSWORD"] = "0123456789abcdef"
        access.configure()
        good = SimpleNamespace(headers={"Authorization": "Basic " + base64.b64encode(b"u:0123456789abcdef").decode()})
        bad = SimpleNamespace(headers={})
        check("主应用 Basic Auth", access.identify(good) == "owner" and not access.identify(bad))
        os.environ["AI_API_TOKEN"] = "fedcba9876543210"
        access.configure()
        good = SimpleNamespace(headers={"X-API-Key": "fedcba9876543210"})
        bad = SimpleNamespace(headers={})
        check("AI API token", access.identify(good, lan=True) == "owner"
              and not access.identify(bad, lan=True))
    finally:
        for name, value in old.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    print(f"\n扩展检查：{PASS} 通过，{FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
