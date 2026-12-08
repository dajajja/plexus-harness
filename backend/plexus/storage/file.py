# -*- coding: utf-8 -*-
"""
file.py —— 文件系统存储实现

默认生产实现：每个 key 一个 .json 文件，存到 root 目录。
大对象（工具长结果、上下文外置）也会走这里持久化。

并发：同一进程内，多个 FileStorage 实例指向同一 root 时共享一把锁；
写入用「临时文件 + os.replace」原子替换，避免读到写了一半的 JSON。
跨进程并发不在本实现的保证范围内（服务本身是单进程）。
"""
from __future__ import annotations
import json
import os
import threading
from pathlib import Path
from typing import Any, List

from .base import Storage


_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(root: Path) -> threading.RLock:
    """按 root 共享锁：同进程内多个实例写同一个目录时不会互相覆盖索引。"""
    resolved = str(root.resolve())
    if os.name == "nt":
        resolved = resolved.lower()
    with _LOCKS_GUARD:
        lock = _LOCKS.get(resolved)
        if lock is None:
            lock = threading.RLock()
            _LOCKS[resolved] = lock
        return lock


class FileStorage(Storage):
    """基于文件系统（JSON 文件）的持久化存储。"""
    name: str = "file_storage"

    def __init__(self, root: str | Path = "./data") -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = _lock_for(self.root)
        self._index_path = self.root / "_keys.json"

    def _path(self, key: str) -> Path:
        # 用 key 的哈希/编码做文件名，避免特殊字符问题
        import hashlib
        safe = hashlib.sha1(key.encode("utf-8")).hexdigest()
        return self.root / f"{safe}.json"

    @staticmethod
    def _write_atomic(path: Path, text: str) -> None:
        """先写同目录临时文件再 os.replace，避免并发读到半截 JSON。"""
        tmp = path.with_name(
            f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
        )
        try:
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, path)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass

    def _read_index(self) -> List[str]:
        if not self._index_path.exists():
            return []
        try:
            data = json.loads(self._index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [str(k) for k in data] if isinstance(data, list) else []

    async def get(self, key: str) -> Any | None:
        with self._lock:
            p = self._path(key)
            if not p.exists():
                return None
            raw = json.loads(p.read_text(encoding="utf-8"))
        # 新格式把 key 一起存进文件，索引丢失时可据此重建；
        # 旧格式是裸 value，直接返回，保持向后兼容。
        if (
            isinstance(raw, dict)
            and raw.get("__plexus_key__") == key
            and "value" in raw
        ):
            return raw["value"]
        return raw

    async def set(self, key: str, value: Any) -> None:
        payload = {"__plexus_key__": key, "value": value}
        with self._lock:
            p = self._path(key)
            self._write_atomic(p, json.dumps(payload, ensure_ascii=False))
            # 维护 key 索引，供 list(prefix) 查询
            keys = self._read_index()
            if key not in keys:
                keys.append(key)
                self._write_atomic(
                    self._index_path, json.dumps(keys, ensure_ascii=False)
                )

    async def delete(self, key: str) -> None:
        with self._lock:
            p = self._path(key)
            if p.exists():
                p.unlink()
            keys = self._read_index()
            if key in keys:
                keys = [k for k in keys if k != key]
                self._write_atomic(
                    self._index_path, json.dumps(keys, ensure_ascii=False)
                )

    async def list(self, prefix: str = "") -> List[str]:
        # 为支持 prefix 查询，把 key 的映射索引存一份
        with self._lock:
            keys = self._read_index()
            if not keys:
                # 索引丢失/损坏：扫描新格式文件里的 key 自愈。
                recovered: List[str] = []
                for p in self.root.glob("*.json"):
                    if p.name == self._index_path.name:
                        continue
                    try:
                        raw = json.loads(p.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    key = raw.get("__plexus_key__") if isinstance(raw, dict) else None
                    if isinstance(key, str):
                        recovered.append(key)
                if recovered:
                    self._write_atomic(
                        self._index_path,
                        json.dumps(recovered, ensure_ascii=False),
                    )
                    keys = recovered
            return [k for k in keys if k.startswith(prefix)]
