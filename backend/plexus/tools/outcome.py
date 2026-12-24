# -*- coding: utf-8 -*-
"""
outcome.py —— 工具执行的权威结果（对齐 DSH 的 ToolExecutionResult）

DSH 的核心约束是「一次调用、一个权威结果」：无论走到哪条失败路径，
最终都只物化成唯一一个 model-facing 结果。

会收敛到同一结果的路径（DSH 原文列举）：
    invalid arguments / denial / refused approval / pre-aborted work /
    wrapper failure / body failure / post-policy failure / timeout /
    normalization failure

本模块把这个结果建模成 ToolOutcome，避免各条分支各自拼字符串：
  - status   : ok / error / denied / aborted / timeout
  - content  : 最终喂给模型的内容（已经过 post-execute 与 finalizeContent）
  - error    : 失败原因（status != ok 时）
  - meta     : 结构化元数据（工具名、耗时、是否截断、退出码等）

注意：ToolOutcome 是**不可变**的（frozen dataclass）。post-execute 与
finalizeContent 只能通过 replace() 产出新实例，不能就地改写——这样
「权威结果只被发布一次」才成立。
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Dict

OK = "ok"
ERROR = "error"
DENIED = "denied"
ABORTED = "aborted"
TIMEOUT = "timeout"

_STATUSES = (OK, ERROR, DENIED, ABORTED, TIMEOUT)


@dataclass(frozen=True)
class ToolOutcome:
    """一次工具调用的权威结果。"""
    tool: str
    tool_call_id: str = ""
    status: str = OK
    content: str = ""
    error: str = ""
    meta: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status not in _STATUSES:
            raise ValueError(f"未知的结果状态: {self.status!r}（只允许 {_STATUSES}）")

    @property
    def ok(self) -> bool:
        return self.status == OK

    def with_content(self, content: str, **meta: Any) -> "ToolOutcome":
        """替换展示内容（post-execute 允许的动作之一）。"""
        new_meta = {**self.meta, **meta} if meta else dict(self.meta)
        return replace(self, content=content, meta=new_meta)

    def as_error(self, error: str, *, status: str = ERROR) -> "ToolOutcome":
        """把结果转成失败态（保留已产出的内容，便于模型看到部分输出）。"""
        return replace(self, status=status, error=error)

    def to_meta(self) -> Dict[str, Any]:
        """给日志/前端用的扁平元数据。"""
        return {
            "tool": self.tool,
            "status": self.status,
            "ok": self.ok,
            "error": self.error,
            "chars": len(self.content or ""),
            **self.meta,
        }


def ok(tool: str, content: str, *, tool_call_id: str = "",
       **meta: Any) -> ToolOutcome:
    return ToolOutcome(tool=tool, tool_call_id=tool_call_id,
                       status=OK, content=str(content), meta=meta)


def denied(tool: str, reason: str, *, tool_call_id: str = "") -> ToolOutcome:
    return ToolOutcome(tool=tool, tool_call_id=tool_call_id,
                       status=DENIED, error=reason,
                       content=f"工具调用被拒绝：{tool} 未执行（{reason}）")


def aborted(tool: str, reason: str, *, tool_call_id: str = "") -> ToolOutcome:
    return ToolOutcome(tool=tool, tool_call_id=tool_call_id,
                       status=ABORTED, error=reason,
                       content=f"{reason}：{tool} 未执行")


def failed(tool: str, error: str, *, tool_call_id: str = "",
           content: str = "", **meta: Any) -> ToolOutcome:
    return ToolOutcome(tool=tool, tool_call_id=tool_call_id,
                       status=ERROR, error=error,
                       content=content or f"工具执行出错: {error}",
                       meta=meta)


def timed_out(tool: str, error: str, *, tool_call_id: str = "",
              **meta: Any) -> ToolOutcome:
    return ToolOutcome(tool=tool, tool_call_id=tool_call_id,
                       status=TIMEOUT, error=error,
                       content=f"工具执行超时：{tool} {error}",
                       meta=meta)


__all__ = [
    "OK",
    "ERROR",
    "DENIED",
    "ABORTED",
    "TIMEOUT",
    "ToolOutcome",
    "ok",
    "denied",
    "aborted",
    "failed",
    "timed_out",
]