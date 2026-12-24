# -*- coding: utf-8 -*-
"""
modes.py —— 沙箱模式与执行策略（对齐 DeepSeek Harness 的 SandboxMode）

DSH 的沙箱只管一件事：**文件系统效果**。它用三档模式表达这件事：

  - read-only          ：读允许，写一律拒绝
  - workspace-write    ：允许在工作区（及额外授权目录、临时区）内写
  - danger-full-access ：绕过隔离，直接 spawn 原始 argv

网络访问与进程可见性不在沙箱的管辖范围内（与 DSH 的 vocabulary 保持一致）。

权限下拉三档一一对应到沙箱三档，见 sandbox_mode_from_permission()。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Iterable, Sequence, Tuple


class SandboxMode(str, Enum):
    READ_ONLY = "read-only"
    WORKSPACE_WRITE = "workspace-write"
    DANGER_FULL_ACCESS = "danger-full-access"


# 标签别名：兼容连字符 / 下划线两种写法
_MODE_ALIASES = {
    "read-only": SandboxMode.READ_ONLY,
    "read_only": SandboxMode.READ_ONLY,
    "readonly": SandboxMode.READ_ONLY,
    "ro": SandboxMode.READ_ONLY,
    "workspace-write": SandboxMode.WORKSPACE_WRITE,
    "workspace_write": SandboxMode.WORKSPACE_WRITE,
    "workspacewrite": SandboxMode.WORKSPACE_WRITE,
    "ww": SandboxMode.WORKSPACE_WRITE,
    "danger-full-access": SandboxMode.DANGER_FULL_ACCESS,
    "danger_full_access": SandboxMode.DANGER_FULL_ACCESS,
    "full-access": SandboxMode.DANGER_FULL_ACCESS,
    "full_access": SandboxMode.DANGER_FULL_ACCESS,
    "fa": SandboxMode.DANGER_FULL_ACCESS,
}

# 权限级别（PermissionLevel 的 .value）→ 沙箱模式
_MODE_BY_PERMISSION_VALUE = {
    "read_only": SandboxMode.READ_ONLY,
    "workspace_write": SandboxMode.WORKSPACE_WRITE,
    "full_access": SandboxMode.DANGER_FULL_ACCESS,
}


def sandbox_mode_from_label(raw: str | None) -> SandboxMode | None:
    """把字符串标签解析成 SandboxMode；无法识别返回 None。"""
    if not raw:
        return None
    return _MODE_ALIASES.get(str(raw).strip().lower())


def sandbox_mode_from_permission(level) -> SandboxMode:
    """权限级别 → 沙箱模式。未识别的级别按 workspace-write 处理（安全默认）。"""
    raw = getattr(level, "value", level)
    return _MODE_BY_PERMISSION_VALUE.get(str(raw), SandboxMode.WORKSPACE_WRITE)


def sandbox_mode_from_env(default: SandboxMode = SandboxMode.WORKSPACE_WRITE) -> SandboxMode:
    """PLEXUS_SANDBOX_MODE 覆盖默认模式；未配置时用传入的默认值。"""
    return sandbox_mode_from_label(os.getenv("PLEXUS_SANDBOX_MODE")) or default


def resolve_mode(mode: SandboxMode | str | None) -> SandboxMode:
    """归一化调用方传入的模式：None 时读环境变量，字符串走别名表。"""
    if isinstance(mode, SandboxMode):
        return mode
    if isinstance(mode, str):
        parsed = sandbox_mode_from_label(mode)
        if parsed is not None:
            return parsed
    return sandbox_mode_from_env()


@dataclass(frozen=True)
class SandboxPolicy:
    """一次执行生效的沙箱策略（对应 DSH 的 SandboxExecutionPolicy）。

    - mode          ：三档模式之一
    - workspace_root：工作区根目录（也是子进程 cwd）
    - writable_roots：模式承诺的可写根（read-only 为空，workspace-write 至少含工作区）
    - temp_root     ：后端承诺的临时区（workspace-write 下可写）
    """

    mode: SandboxMode
    workspace_root: Path
    writable_roots: Tuple[Path, ...] = ()
    temp_root: Path | None = None

    @property
    def confined(self) -> bool:
        """是否需要平台后端做隔离（danger-full-access 直接绕过）。"""
        return self.mode is not SandboxMode.DANGER_FULL_ACCESS

    @property
    def read_only(self) -> bool:
        return self.mode is SandboxMode.READ_ONLY

    def as_dict(self) -> dict:
        return {
            "mode": self.mode.value,
            "workspace_root": str(self.workspace_root),
            "writable_roots": [str(p) for p in self.writable_roots],
            "temp_root": str(self.temp_root) if self.temp_root else None,
            "confined": self.confined,
        }


def build_policy(
    mode: SandboxMode | str | None,
    root: str | Path,
    extra_writable: Iterable[str | Path] | None = None,
) -> SandboxPolicy:
    """按模式构造策略。

    read-only 不授予任何可写根（后端只额外放行 /dev/null 这类设备）；
    workspace-write 授予工作区 + 额外授权目录；danger-full-access 同样列根，
    但它不会走到后端，列出来只是为了让策略自描述。
    """
    resolved = resolve_mode(mode)
    base = Path(root).resolve()

    writable: list[Path] = []
    if resolved is not SandboxMode.READ_ONLY:
        writable.append(base)
        for raw in (extra_writable or ()):
            if not raw:
                continue
            p = Path(raw).expanduser().resolve()
            if p not in writable:
                writable.append(p)

    temp = base / ".plexus-tmp" if resolved is SandboxMode.WORKSPACE_WRITE else None
    return SandboxPolicy(
        mode=resolved,
        workspace_root=base,
        writable_roots=tuple(writable),
        temp_root=temp,
    )


__all__ = [
    "SandboxMode",
    "SandboxPolicy",
    "build_policy",
    "resolve_mode",
    "sandbox_mode_from_env",
    "sandbox_mode_from_label",
    "sandbox_mode_from_permission",
]