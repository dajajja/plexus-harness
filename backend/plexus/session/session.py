# -*- coding: utf-8 -*-
"""
session.py —— 会话数据模型

一个会话 = 用户任务 + 完整消息历史 + 状态 + 元数据。
P3 用它持久化到文件，实现"进程杀掉后重载续跑"。
"""
from __future__ import annotations
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class Session:
    """一次会话。

    - id       : 唯一标识（默认 uuid）
    - input    : 用户原始任务
    - messages : 消息历史（LangChain 消息序列化后的 dict 列表）
    - state    : 状态快照（step / references 等）
    - meta     : 元数据（模型名、创建时间等）
    """
    input: str
    messages: List[Dict[str, Any]] = field(default_factory=list)
    state: Dict[str, Any] = field(default_factory=dict)
    meta: Dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def touch(self) -> None:
        """更新"最近访问"时间。"""
        self.updated_at = time.time()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "input": self.input,
            "messages": self.messages,
            "state": self.state,
            "meta": self.meta,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Session":
        return cls(
            id=d.get("id"),
            input=d.get("input", ""),
            messages=d.get("messages", []),
            state=d.get("state", {}),
            meta=d.get("meta", {}),
            created_at=d.get("created_at", time.time()),
            updated_at=d.get("updated_at", time.time()),
        )

    def __repr__(self) -> str:
        return f"<Session {self.id} msgs={len(self.messages)}>"
