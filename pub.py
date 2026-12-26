#!/usr/bin/env python3
"""social-publisher 多平台统一免安装启动入口（等同于全局命令 social-pub）。"""

from __future__ import annotations

import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from social_publisher.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
