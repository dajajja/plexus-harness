# -*- coding: utf-8 -*-
"""P3 工具契约层：内置工具集 + 动态注册表 + 结果归一化/截断。"""

from .builtin import add, builtin_tools, make_file_tools, multiply, web_fetch
from .concurrency import (
    EXCLUSIVE,
    PARALLEL,
    PARALLEL_SAFE_TOOLS,
    PlannedCall,
    execution_mode,
    group,
    plan,
    run_ordered,
)
from .guards import (
    EXEC_TOOLS,
    READ_ONLY_ALLOWED,
    WRITE_TOOLS,
    GuardChain,
    GuardContext,
    default_guards,
    env_guard,
    no_network_guard,
    path_guard,
    readonly_guard,
)
from .outcome import ToolOutcome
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
from .post_execute import (
    FinalizerRegistry,
    PostExecuteChain,
    default_post_execute_chain,
    error_tagging_listener,
    truncating_listener,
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
    "ToolOutcome",
    "PARALLEL",
    "EXCLUSIVE",
    "PARALLEL_SAFE_TOOLS",
    "PlannedCall",
    "execution_mode",
    "plan",
    "group",
    "run_ordered",
    "GuardChain",
    "GuardContext",
    "default_guards",
    "readonly_guard",
    "no_network_guard",
    "path_guard",
    "env_guard",
    "READ_ONLY_ALLOWED",
    "WRITE_TOOLS",
    "EXEC_TOOLS",
    "PostExecuteChain",
    "FinalizerRegistry",
    "default_post_execute_chain",
    "error_tagging_listener",
    "truncating_listener",
]