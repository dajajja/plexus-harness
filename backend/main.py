# -*- coding: utf-8 -*-
"""Plexus 后端启动入口。

用法（在 backend/ 目录下）：
    python main.py
"""
from __future__ import annotations

import os

from plexus.api.app import app


def main() -> None:
    import uvicorn

    host = os.getenv("PLEXUS_HOST", "127.0.0.1")
    port = int(os.getenv("PLEXUS_PORT", "8001"))
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
