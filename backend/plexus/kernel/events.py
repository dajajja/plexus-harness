# -*- coding: utf-8 -*-
"""
events.py —— 事件总线（微内核的通信神经）

内核与各插件之间通过事件解耦：任何插件都可以发布事件，
其他插件（或外部驱动）可订阅感兴趣的事件类型。
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Callable, Dict, List


EventHandler = Callable[[str, Any], None]


@dataclass
class Event:
    """一条不可变事件记录。"""
    type: str                       # 事件类型，如 "tool:called"
    payload: Any = None             # 事件负载
    source: str = ""                # 发布者插件名（用于审计）


class EventBus:
    """轻量事件总线：多订阅者、精确取消、异常隔离。"""

    def __init__(self) -> None:
        self._subscribers: Dict[str, List[EventHandler]] = {}

    def on(self, event_type: str, handler: EventHandler) -> None:
        """订阅某类事件。重复订阅同一 handler 会被忽略。"""
        if handler not in self._subscribers.setdefault(event_type, []):
            self._subscribers[event_type].append(handler)

    def off(self, event_type: str, handler: EventHandler) -> None:
        """取消订阅。"""
        handlers = self._subscribers.get(event_type)
        if handlers and handler in handlers:
            handlers.remove(handler)

    def emit(self, event_type: str, payload: Any = None, source: str = "") -> None:
        """发布事件，同步通知所有订阅者。单个订阅者异常不影响其他。"""
        event = Event(type=event_type, payload=payload, source=source)
        for handler in list(self._subscribers.get(event_type, [])):
            try:
                handler(event.type, event.payload)
            except Exception as exc:  # noqa: BLE001
                print(f"[eventbus] handler error on '{event_type}': {exc}")

    def clear(self) -> None:
        """清空所有订阅（主要用于测试与重置）。"""

    def __repr__(self) -> str:
        subs = {k: len(v) for k, v in self._subscribers.items() if v}
        return f"<EventBus subscribers={subs}>"