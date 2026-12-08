# -*- coding: utf-8 -*-
"""P5 沙箱层：受限命令执行 + 越界/危险拦截。"""

from .runner import DANGEROUS_FRAGMENTS, SandboxRunner

__all__ = ["SandboxRunner", "DANGEROUS_FRAGMENTS"]
