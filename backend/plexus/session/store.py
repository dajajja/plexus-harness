# -*- coding: utf-8 -*-
"""
store.py —— 会话存储（文件系统实现）

SessionStore 负责会话的创建、保存、加载、列出、删除。
每个会话一个 .json 文件，持久化到目录里。
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..storage import Storage
from .session import Session


class SessionStore(Storage):
    """基于文件系统的会话存储插件。"""
    name: str = "session_store"

    def __init__(self, root: str | Path = "./sessions") -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, session_id: str) -> Path:
        return self.root / f"{session_id}.json"

    # ---- 会话专属方法 ----

    async def create(self, user_input: str, meta: Dict[str, Any] | None = None) -> Session:
        """新建会话并落盘。"""
        s = Session(input=user_input, meta=meta or {})
        await self.set(s.id, s.to_dict())
        return s

    async def save(self, session: Session) -> None:
        """保存会话（含消息/状态）。"""
        session.touch()
        await self.set(session.id, session.to_dict())

    async def load(self, session_id: str) -> Optional[Session]:
        """按 id 加载会话，不存在返回 None。"""
        d = await self.get(session_id)
        return Session.from_dict(d) if d else None

    # ---- 统一 KV 契约 ----

    async def get(self, key: str) -> Any | None:
        p = self._path(key)
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    async def set(self, key: str, value: Any) -> None:
        p = self._path(key)
        p.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    async def delete(self, key: str) -> None:
        p = self._path(key)
        if p.exists():
            p.unlink()

    async def list(self, prefix: str = "") -> List[str]:
        return [p.stem for p in self.root.glob("*.json") if p.stem.startswith(prefix)]
