# -*- coding: utf-8 -*-
"""一键启动：python run.py；局域网访问：python run.py --lan"""
import os
import sys

from cuoti.app import main

if __name__ == "__main__":
    if "--lan" in sys.argv[1:]:
        os.environ.setdefault("CUOTI_WEB_HOST", "0.0.0.0")
        os.environ.setdefault("CUOTI_WEB_ALLOW_HOSTS", "*")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
