# -*- coding: utf-8 -*-
"""生成可交付的源码压缩包，自动排除本地密钥与运行态数据。

用法：
    python scripts/package_release.py
输出：
    dist/cuoti-trace-release-YYYYMMDD-HHMMSS.zip
"""
from __future__ import annotations

import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "dist"
EXCLUDE_DIRS = {
    ".git", "__pycache__", ".venv", "dist",
    "data/models", "data/uploads", "data/chrome-profile", "data/synthetic",
}
EXCLUDE_FILES = {
    ".env", "data/app.db", "data/app.db-wal", "data/app.db-shm",
    "data/semantic_cache.npz", "data/synthetic_results.json",
}
EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".log")


def excluded(rel: Path) -> bool:
    posix = rel.as_posix()
    if any(posix == d or posix.startswith(d + "/") for d in EXCLUDE_DIRS):
        return True
    if posix in EXCLUDE_FILES:
        return True
    return rel.name.endswith(EXCLUDE_SUFFIXES)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = OUT_DIR / f"cuoti-trace-release-{stamp}.zip"
    count = 0
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(ROOT)
            if excluded(rel):
                continue
            zf.write(path, rel.as_posix())
            count += 1
    print(f"packaged {count} files -> {target}")
    print("已排除 .env、数据库、上传文件、本地模型/语义缓存与 data/synthetic。")
    print("data/trace_calibration.json（若存在）会保留，以便发布包使用同一温度。")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
