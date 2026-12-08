# -*- coding: utf-8 -*-
"""
result.py —— 工具结果归一化

LangGraph/LLM 需要的不是裸返回值，而是统一的 ToolResult。
这里提供 truncate()：把超大返回截断，防止撑爆上下文窗口。
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolResult:
    """一次工具执行的归一化结果。

    - ok      : 是否成功
    - data    : 主要结果（已截断）
    - error   : 出错时的错误信息
    - truncated: 是否因过长被截断
    """
    ok: bool
    data: Any = None
    error: str = ""
    truncated: bool = False

    def __str__(self) -> str:
        if not self.ok:
            return f"[Error] {self.error}"
        text = str(self.data)
        return text + (" …(截断)" if self.truncated else "")

    def __repr__(self) -> str:
        return f"<ToolResult ok={self.ok} truncated={self.truncated}>"


MAX_RESULT_CHARS = 4000  # 默认截断上限（字符数）


def truncate(data: Any, max_chars: int = MAX_RESULT_CHARS) -> ToolResult:
    """把任意工具返回值包装成 ToolResult，并按长度截断。"""
    text = str(data)
    if len(text) <= max_chars:
        return ToolResult(ok=True, data=data, truncated=False)
    return ToolResult(ok=True, data=text[:max_chars], truncated=True)
