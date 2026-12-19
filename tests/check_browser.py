"""用临时数据库启动两个真实监听端口并运行端到端检查。先关闭日常服务。"""

import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

root = Path(__file__).resolve().parents[1]
python = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
for host, port in [("127.0.0.1", 8787), ("0.0.0.0", 8788)]:
    with socket.socket() as s:
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, port))
with tempfile.TemporaryDirectory() as tmp:
    env = dict(os.environ, TRACE_DB=str(Path(tmp) / "test.db"), TRACE_BROWSER="0")
    process = subprocess.Popen([str(python), "app.py"], cwd=root, env=env)
    try:
        for i in range(60):
            assert process.poll() is None
            try:
                with urlopen("http://127.0.0.1:8787/api/subjects", timeout=1) as r:
                    assert "数学" in r.read().decode()
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("启动超时")
        for url in ("/api/items", "/api/reset", "/docs", "/"):
            try:
                urlopen("http://127.0.0.1:8788" + url)
            except HTTPError as err:
                assert err.code == 404
            else:
                raise AssertionError("端口隔离失败")
        from runpy import run_path

        os.chdir(root)
        run_path(str(root / "tests/browser.py"), init_globals={"test_pid": process.pid})
    finally:
        process.terminate()
        process.wait(timeout=10)
