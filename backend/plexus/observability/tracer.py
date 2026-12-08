# -*- coding: utf-8 -*-
"""
tracer.py —— 运行追踪（Tracer）

用 Span 记录一次任务运行的分段耗时与事件序列，
最后 export() 导出结构化 JSON，供日志面板/审计使用。
对标 Harness 的 observability：一次任务的每一步都可回溯。
"""
from __future__ import annotations
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class Span:
    """一个追踪段（如一次 agent 推理、一次工具调用）。"""
    name: str
    start: float = field(default_factory=time.time)
    end: float = 0.0
    meta: Dict[str, Any] = field(default_factory=dict)

    @property
    def duration_ms(self) -> float:
        return (self.end - self.start) * 1000 if self.end else 0.0

    def close(self) -> None:
        self.end = time.time()


class Tracer:
    """按树/顺序记录 Span 与事件。"""

    def __init__(self, trace_id: str | None = None) -> None:
        self.trace_id = trace_id or uuid.uuid4().hex[:12]
        self._spans: List[Span] = []
        self._events: List[Dict[str, Any]] = []

    # ---- Span ----
    def start_span(self, name: str, **meta: Any) -> Span:
        s = Span(name=name, meta=meta)
        self._spans.append(s)
        return s

    def end_span(self, span: Span) -> None:
        span.close()

    async def span_async(self, name: str, coro: Any, **meta: Any) -> Any:
        """以 async 上下文方式记录一段耗时。"""
        s = self.start_span(name, **meta)
        try:
            return await coro
        finally:
            s.close()

    # ---- 事件 ----
    def add_event(self, kind: str, payload: Dict[str, Any] | None = None) -> None:
        self._events.append({"kind": kind, "payload": payload or {}, "at": time.time()})

    # ---- 导出 ----
    def export(self) -> Dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "spans": [
                {"name": s.name, "duration_ms": round(s.duration_ms, 2), "meta": s.meta}
                for s in self._spans
            ],
            "events": [
                {"kind": e["kind"], "payload": e["payload"]} for e in self._events
            ],
            # total 取所有 span 的最早开始 ~ 最晚结束，而不是「最后一个 span 的 end
            # 减第一个 span 的 start」：span 可以并行/乱序结束，且根 span 之外的
            # 子 span 先结束时，旧算法会把总时长算短甚至算成 0。
            "total_ms": round(self.total_ms, 2),
        }

    @property
    def total_ms(self) -> float:
        if not self._spans:
            return 0.0
        start = min(s.start for s in self._spans)
        ends = [s.end for s in self._spans if s.end]
        end = max(ends) if ends else max(s.start for s in self._spans)
        return max(0.0, (end - start) * 1000)
