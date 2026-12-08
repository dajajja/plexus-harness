# -*- coding: utf-8 -*-
"""
logger.py —— 结构化 Agent 事件日志

记录 Agent 生命周期事件（thinking / tool_call / tool_result / end），
可导出为 JSON 行或写文件，是前端"运行过程面板"的数据源。
"""
from __future__ import annotations
from collections import deque
import json
import threading
import time
from pathlib import Path
from typing import Any, Dict, List


class AgentLogger:
    """结构化事件日志。"""

    def __init__(self, file: str | Path | None = None, *,
                 max_events: int = 5000) -> None:
        # 内存只保留最近 N 条（状态查询/排障用）；文件仍然追加全量事件。
        # 长时间运行的服务不会因为事件列表无限增长而吃满内存。
        self.max_events = max(1, int(max_events))
        self._events: deque[Dict[str, Any]] = deque(maxlen=self.max_events)
        self.file = Path(file) if file else None
        # 多会话并发写同一个日志文件：追加 + 锁，避免行内容交错
        self._lock = threading.Lock()
        if self.file is not None:
            self.file.parent.mkdir(parents=True, exist_ok=True)

    def log(self, kind: str, payload: Dict[str, Any] | None = None,
            step: int | None = None) -> None:
        """记录一条事件。"""
        ev = {
            "ts": round(time.time(), 3),
            "kind": kind,
            "payload": payload or {},
            "step": step,
        }
        with self._lock:
            self._events.append(ev)
            if self.file is not None:
                with self.file.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(ev, ensure_ascii=False) + "\n")

    # ---- 便捷方法 ----
    def thinking(self, text: str, step: int | None = None) -> None:
        self.log("thinking", {"text": text}, step)

    def tool_call(self, name: str, args: Dict[str, Any], step: int | None = None) -> None:
        self.log("tool_call", {"name": name, "args": args}, step)

    def tool_result(self, content: str, step: int | None = None) -> None:
        self.log("tool_result", {"content": content}, step)

    def end(self, text: str, step: int | None = None) -> None:
        self.log("end", {"status": "final", "text": text}, step)

    # ---- 导出 ----
    def export(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._events)

    def to_json(self) -> str:
        with self._lock:
            return json.dumps(list(self._events), ensure_ascii=False, indent=2)
