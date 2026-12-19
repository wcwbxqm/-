# -*- coding: utf-8 -*-
"""一键启动：python run.py"""
import sys

from cuoti.app import main

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
