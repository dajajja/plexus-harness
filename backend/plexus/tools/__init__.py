# -*- coding: utf-8 -*-
"""P3 工具契约层：内置工具集 + 动态注册表 + 结果归一化/截断。"""

from .builtin import add, builtin_tools, make_file_tools, multiply, web_fetch
from .policy import (
    ALLOW,
    ASK,
    DENY,
    PreExecuteChain,
    PreExecuteContext,
    PreToolDecision,
    approval_listener,
    default_pre_execute_chain,
    deny_listener,
)
from .registry import ToolRegistry
from .result import MAX_RESULT_CHARS, ToolResult, truncate

__all__ = [
    "ToolResult",
    "truncate",
    "MAX_RESULT_CHARS",
    "ToolRegistry",
    "add",
    "multiply",
    "make_file_tools",
    "web_fetch",
    "builtin_tools",
    "ALLOW",
    "DENY",
    "ASK",
    "PreToolDecision",
    "PreExecuteContext",
    "PreExecuteChain",
    "approval_listener",
    "deny_listener",
    "default_pre_execute_chain",
]