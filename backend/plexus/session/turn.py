# -*- coding: utf-8 -*-
"""
turn.py —— turn 显式建模（对齐 DSH 的 turn 概念）

DSH 里 turn 是一等公民：一次用户输入触发的完整推理-工具循环，有明确状态
（running / completed / error / interrupted），可查询、可恢复。

本模块不新增存储，而是把 turn 当成**事件日志的投影**（event-sourced 的派生视图）：
  - turn 从一条 user 事件开始，到 end（正常收尾）或 error（出错）为止；
  - 上一个 turn 还没等到 end 就来了新 user 事件，说明它被用户打断 -> interrupted；
  - 日志读完仍没有 end，说明进程崩在半途 -> 保持 running（配合 log_store 的
    crash-repair 收尾后，下次 load 会变成 completed/interrupted）。

这样 turn 的真相永远只有一份（日志本身），投影坏了随时可以从日志重建。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# turn 的四种状态
RUNNING = "running"          # 进行中（还没等到收尾事件）
COMPLETED = "completed"      # 正常收尾（end）
ERROR = "error"              # 出错收尾（error）
INTERRUPTED = "interrupted"  # 被下一条 user 事件打断


@dataclass
class Turn:
    """一个 turn 的投影视图。"""
    index: int                        # 会话内第几个 turn（从 0 开始）
    start_seq: int                    # 起始事件 seq
    user_text: str = ""               # 触发本 turn 的用户输入
    status: str = RUNNING
    steps: int = 0                    # 覆盖到的最大 step
    tool_calls: int = 0               # 工具调用次数
    usage: Dict[str, Any] = field(default_factory=dict)
    started_at: Optional[int] = None  # 起始事件时间（毫秒）
    ended_at: Optional[int] = None    # 收尾事件时间（毫秒）
    end_seq: Optional[int] = None     # 收尾事件 seq（未收尾为 None）

    def to_dict(self) -> Dict[str, Any]:
        return {
            "index": self.index,
            "startSeq": self.start_seq,
            "endSeq": self.end_seq,
            "user": self.user_text,
            "status": self.status,
            "steps": self.steps,
            "toolCalls": self.tool_calls,
            "usage": self.usage,
            "startedAt": self.started_at,
            "endedAt": self.ended_at,
            "durationMs": (self.ended_at - self.started_at)
            if (self.started_at is not None and self.ended_at is not None) else None,
        }


def project_turns(events: List[Dict[str, Any]]) -> List[Turn]:
    """从事件日志投影出 turn 列表（纯函数，不做 I/O）。

    规则：
      - user 事件开启新 turn；上一个还在 running 的 turn 标记为 interrupted；
      - tool_call 累加 tool_calls；
      - end 事件收尾为 completed 并吸收 usage；error 事件收尾为 error；
      - 末尾仍未收尾的 turn 保持 running（交给 crash-repair 兜底）。
    """
    turns: List[Turn] = []
    current: Optional[Turn] = None

    for event in events:
        kind = event.get("kind")
        step = event.get("step")
        seq = event.get("seq", 0)
        stamp = event.get("time")

        if kind == "user":
            # 上一个 turn 若还在跑，说明被用户打断了
            if current is not None and current.status == RUNNING:
                current.status = INTERRUPTED
                current.end_seq = seq
                current.ended_at = stamp
            current = Turn(
                index=len(turns),
                start_seq=seq,
                user_text=str(event.get("text") or ""),
                started_at=stamp,
            )
            turns.append(current)
            continue

        if current is None:
            # 日志不是从 user 开始的（例如合成 turn）：补一个以当前事件为起点
            current = Turn(index=len(turns), start_seq=seq, started_at=stamp)
            turns.append(current)

        if isinstance(step, int) and step > current.steps:
            current.steps = step
        if kind == "tool_call":
            current.tool_calls += 1
        elif kind == "end":
            current.status = COMPLETED
            current.end_seq = seq
            current.ended_at = stamp
            usage = event.get("usage")
            if isinstance(usage, dict):
                current.usage = usage
        elif kind == "error":
            current.status = ERROR
            current.end_seq = seq
            current.ended_at = stamp

    return turns


__all__ = ["Turn", "project_turns", "RUNNING", "COMPLETED", "ERROR", "INTERRUPTED"]