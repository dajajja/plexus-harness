# -*- coding: utf-8 -*-
"""
runner.py —— 沙箱执行器（SandboxRunner）

受限执行 shell 命令：
  - 只允许在沙箱根目录（root）内工作
  - 危险命令黑名单直接拒绝（rm -rf / 格式化 / 关系统等）
  - 强制超时（防止死循环/失控）
  - 输出截断（防撑爆上下文）

真正的生产级沙箱应叠加 OS 级隔离（容器/子进程权限最小化），
这里给出框架级防护，体现"安全默认关、越界即拒"。
"""
from __future__ import annotations
import os
import subprocess
from pathlib import Path
from typing import Tuple


# 危险/不可逆命令片段（命中即拒绝）
DANGEROUS_FRAGMENTS = (
    "rm -rf", "rm -r", "mkfs", "format ", "fdisk",
    "shutdown", "reboot", "del /s", "rd /s", "rd /q",
    "del /f", "del /q", "rmdir /s", "diskpart", "reg delete",
    "reg add", "sc stop", "sc delete", "taskkill", "net stop",
    ":(){", "curl | sh", "wget | sh", "invoke-expression", "iex(",
)


class SandboxRunner:
    """受限命令执行器。"""

    def __init__(self, root: str | Path = "./workspace",
                 timeout: float = 10.0, max_output: int = 2000,
                 encoding: str | None = None) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.max_output = max_output
        # Windows cmd 默认输出 GBK(cp936)；Linux/macOS 用 UTF-8。
        # 允许调用方显式覆盖（例如 PowerShell 7 的 UTF-8 输出）。
        self.encoding = encoding or ("gbk" if os.name == "nt" else "utf-8")

    # ---- 路径安全 ----
    def assert_inside(self, path: str | Path) -> Path:
        """把路径约束到沙箱内，越界抛异常。"""
        full = (self.root / path).resolve()
        try:
            full.relative_to(self.root)
        except ValueError:
            raise PermissionError(f"路径越界，禁止访问: {path}")
        return full

    # ---- 命令安全 ----
    def _check_command(self, command: str) -> None:
        low = command.lower()
        for frag in DANGEROUS_FRAGMENTS:
            if frag in low:
                raise PermissionError(f"危险命令被拒绝: {command[:60]}")

    # ---- 执行 ----
    def run_command(self, command: str) -> Tuple[bool, str]:
        """执行命令，返回 (ok, output)。"""
        self._check_command(command)               # 危险词拒绝
        try:
            proc = subprocess.run(
                command, cwd=self.root, shell=True,
                capture_output=True, text=True, timeout=self.timeout,
                encoding=self.encoding, errors="replace",
            )
        except subprocess.TimeoutExpired:
            return False, f"[超时] 命令超过 {self.timeout}s 被终止"
        except OSError as exc:
            return False, f"[启动失败] {exc}"
        out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        out = out.strip()
        if len(out) > self.max_output:
            out = out[:self.max_output] + " …(输出截断)"
        return proc.returncode == 0, out
