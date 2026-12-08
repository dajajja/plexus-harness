# -*- coding: utf-8 -*-
"""
events.py —— 主循环对外暴露的流式事件

UI/CLI 层只消费这些事件，不触碰内核与状态图。
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass
class AgentEvent:
    """一条运行事件。kind：thinking / tool_call / tool_result / message / end(status: final|abort)"""
    kind: str
    payload: Dict[str, Any] = field(default_factory=dict)
    step: int = 0

    def __repr__(self) -> str:
        return f"<AgentEvent {self.kind} step={self.step}>"
