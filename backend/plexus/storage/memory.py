# -*- coding: utf-8 -*-
"""
memory.py —— 内存存储实现

最简单、最快，适合测试与单次运行；进程结束数据即失。
"""
from __future__ import annotations
import os
from pathlib import Path
from typing import Any, Dict, List

from .base import Storage


class MemoryStorage(Storage):
    """基于 dict 的内存存储。"""
    name: str = "memory_storage"

    def __init__(self) -> None:
        self._data: Dict[str, Any] = {}

    async def get(self, key: str) -> Any | None:
        return self._data.get(key)

    async def set(self, key: str, value: Any) -> None:
        self._data[key] = value

    async def delete(self, key: str) -> None:
        self._data.pop(key, None)

    async def list(self, prefix: str = "") -> List[str]:
        return [k for k in self._data if k.startswith(prefix)]

    async def clear(self) -> None:
        self._data.clear()


def build_checkpointer():
    """构建 LangGraph checkpointer（默认 SQLite，跨进程保留多轮记忆）。

    PLEXUS_CHECKPOINT=memory 可退回内存模式（测试/临时运行）；
    PLEXUS_CHECKPOINT_DB 指定数据库路径，默认 backend/data/checkpoints.db。
    """
    kind = (os.getenv("PLEXUS_CHECKPOINT") or "sqlite").strip().lower()
    if kind == "memory":
        from langgraph.checkpoint.memory import MemorySaver
        return MemorySaver()

    from ..session.checkpointer import sqlite_saver

    default_path = Path(__file__).resolve().parents[2] / "data" / "checkpoints.db"
    db_path = os.getenv("PLEXUS_CHECKPOINT_DB") or str(default_path)
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    return sqlite_saver(db_path)
