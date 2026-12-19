# -*- coding: utf-8 -*-
"""一键启动：python run.py"""
import sys

from cuoti.core.config import load_env

load_env()
from cuoti.app import main  # noqa: E402

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
