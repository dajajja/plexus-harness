# -*- coding: utf-8 -*-
"""
base.py —— 存储统一契约

会话、记忆、任务记录、上下文外置共用同一套 KV 接口。
Storage 继承 kernel.Plugin，可注册进微内核。
所有实现（内存/文件）行为一致，便于切换。
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any, List

from ..kernel import Plugin


class Storage(Plugin, ABC):
    """统一 KV 存储契约。"""
    name: str = "storage"

    @abstractmethod
    async def get(self, key: str) -> Any | None:
        """按 key 取值，不存在返回 None。"""

    @abstractmethod
    async def set(self, key: str, value: Any) -> None:
        """写入 key -> value（JSON 可序列化的任意值）。"""

    @abstractmethod
    async def delete(self, key: str) -> None:
        """删除 key。"""

    @abstractmethod
    async def list(self, prefix: str = "") -> List[str]:
        """列出所有以 prefix 开头的 key。"""
