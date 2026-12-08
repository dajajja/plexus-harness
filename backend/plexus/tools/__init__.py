# -*- coding: utf-8 -*-
"""P3 工具契约层：内置工具集 + 结果归一化/截断。"""

from .builtin import add, builtin_tools, make_file_tools, multiply, web_fetch
from .result import MAX_RESULT_CHARS, ToolResult, truncate

__all__ = [
    "ToolResult",
    "truncate",
    "MAX_RESULT_CHARS",
    "add",
    "multiply",
    "make_file_tools",
    "web_fetch",
    "builtin_tools",
]
