# -*- coding: utf-8 -*-
"""沙箱层：三档模式 + 平台隔离后端 + 受限命令执行。

对外入口（与 DSH 的词汇对齐）：
  SandboxMode / SandboxPolicy   —— 三档模式与策略
  SandboxRunner                 —— 受限执行器（自动选择平台后端）
  probe_backends                —— 诊断当前机器可用的隔离后端
"""

from .backends import probe_backends
from .modes import (
    SandboxMode,
    SandboxPolicy,
    build_policy,
    resolve_mode,
    sandbox_mode_from_label,
    sandbox_mode_from_permission,
)
from .runner import DANGEROUS_FRAGMENTS, SandboxRunner

__all__ = [
    "SandboxRunner",
    "DANGEROUS_FRAGMENTS",
    "SandboxMode",
    "SandboxPolicy",
    "build_policy",
    "resolve_mode",
    "sandbox_mode_from_label",
    "sandbox_mode_from_permission",
    "probe_backends",
]