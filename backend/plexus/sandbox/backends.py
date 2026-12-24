# -*- coding: utf-8 -*-
"""
backends.py —— 平台隔离后端（对齐 DeepSeek Harness 的三平台后端）

DSH 的做法：在 spawn 之前把原始 argv 包在平台级 confinement 后面。

  - Linux  ：bwrap 可用就用它，否则退到 Landlock launcher
  - macOS  ：Seatbelt（sandbox-exec）
  - Windows：ACL restricted-token runner（DSH 在 ACL 有缺口时报告「部分强制执行」）

这里遵循同样的分工：沙箱只管文件系统写入，网络与进程可见性不在管辖范围内。
因此 Landlock 只 handle 写类权限，bwrap 只做 `--ro-bind / /` + 工作区可写，
Seatbelt profile 是 `(allow default) (deny file-write*)` + 放回可写根。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from .modes import SandboxMode, SandboxPolicy


# 强制执行程度：full = 平台后端完整隔离；partial = 有缺口但仍尽力约束；none = 不隔离
ENFORCEMENT_FULL = "full"
ENFORCEMENT_PARTIAL = "partial"
ENFORCEMENT_NONE = "none"


@dataclass
class Confinement:
    """一次命令的包装结果。

    两种形态互斥：
      - argv 非 None   : 直接 Popen(argv, shell=False)（后端已把隔离壳拼好）
      - argv 为 None   : 用 Popen(shell_command, shell=True)（后端没包装，
                        沿用 runner 原本的 shell 语义）
    """

    argv: list[str] | None
    shell_command: str | None = None
    enforcement: str = ENFORCEMENT_NONE
    backend: str = "none"
    reason: str = ""
    env_extra: dict = field(default_factory=dict)


class ConfinementBackend:
    """平台后端接口。"""

    name = "none"
    # 该后端在受限模式下能达到的隔离强度（full / partial）。
    # danger-full-access 不会走到这里，由 runner 直接报告 none。
    enforcement = ENFORCEMENT_FULL

    def available(self) -> bool:
        return False

    def wrap(self, policy: SandboxPolicy, argv: Sequence[str],
             shell_command: str | None = None) -> Confinement:
        raise NotImplementedError


class NoConfinementBackend(ConfinementBackend):
    """danger-full-access：直接 spawn 原始 argv，不调用任何隔离（与 DSH 一致）。"""

    name = "none"
    enforcement = ENFORCEMENT_NONE

    def available(self) -> bool:
        return True

    def wrap(self, policy, argv, shell_command=None) -> Confinement:
        # 原样透传：shell 命令交给 shell=True，否则直接 exec argv
        if shell_command is not None:
            return Confinement(
                argv=None,
                shell_command=shell_command,
                enforcement=ENFORCEMENT_NONE,
                backend=self.name,
                reason="danger-full-access 绕过隔离",
            )
        return Confinement(
            argv=list(argv),
            enforcement=ENFORCEMENT_NONE,
            backend=self.name,
            reason="danger-full-access 绕过隔离",
        )


# --------------------------------------------------------------------------- #
# Linux：bwrap
# --------------------------------------------------------------------------- #

class BwrapBackend(ConfinementBackend):
    """bubblewrap：`--ro-bind / /` 让整机只读，再把可写根 bind 回来。"""

    name = "bwrap"

    def __init__(self, executable: str | None = None) -> None:
        self.executable = executable or shutil.which("bwrap") or ""
        self._probed: bool | None = None

    def available(self) -> bool:
        if not self.executable:
            return False
        if self._probed is None:
            # 有的内核没开 user namespace，bwrap 会直接失败，所以先探一次
            try:
                proc = subprocess.run(
                    [self.executable, "--ro-bind", "/", "/", "--", "true"],
                    capture_output=True, timeout=5,
                )
                self._probed = proc.returncode == 0
            except (OSError, subprocess.SubprocessError):
                self._probed = False
        return bool(self._probed)

    def wrap(self, policy: SandboxPolicy, argv, shell_command=None) -> Confinement:
        cmd = [self.executable, "--die-with-parent", "--ro-bind", "/", "/"]
        for root in policy.writable_roots:
            cmd += ["--bind", str(root), str(root)]
        cmd += [
            "--proc", "/proc",
            "--dev", "/dev",
            "--chdir", str(policy.workspace_root),
            "--",
        ]
        if shell_command is not None:
            cmd += ["/bin/sh", "-c", shell_command]
        else:
            cmd += list(argv)
        return Confinement(
            argv=cmd,
            enforcement=ENFORCEMENT_FULL,
            backend=self.name,
            reason=f"bwrap 只读根 + {len(policy.writable_roots)} 个可写根",
        )


# --------------------------------------------------------------------------- #
# Linux：Landlock
# --------------------------------------------------------------------------- #

# Landlock 只 handle「写」类权限：读、执行不受影响，python 仍能加载依赖库。
_LANDLOCK_WRITE_RIGHTS = (
    (1 << 1)   # WRITE_FILE
    | (1 << 4)  # REMOVE_DIR
    | (1 << 5)  # REMOVE_FILE
    | (1 << 6)  # MAKE_CHAR
    | (1 << 7)  # MAKE_DIR
    | (1 << 8)  # MAKE_REG
    | (1 << 9)  # MAKE_SOCK
    | (1 << 10)  # MAKE_FIFO
    | (1 << 11)  # MAKE_BLOCK
    | (1 << 13)  # REFER
    | (1 << 14)  # TRUNCATE
)

_LANDLOCK_LAUNCHER = '''
import ctypes, json, os, sys

SYS_CREATE_RULESET = 444
SYS_ADD_RULE = 445
SYS_RESTRICT_SELF = 446
CREATE_RULESET_VERSION = 1 << 0
RULE_PATH_BENEATH = 1


class RulesetAttr(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64)]


class PathBeneathAttr(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def _syscall(num, *args):
    libc = ctypes.CDLL(None, use_errno=True)
    fn = getattr(libc, "syscall")
    fn.restype = ctypes.c_long
    res = fn(ctypes.c_long(num), *args)
    if res < 0:
        raise OSError(ctypes.get_errno(), "landlock syscall %d failed" % num)
    return res


def apply(handled, roots):
    attr = RulesetAttr(handled_access_fs=handled)
    ruleset_fd = _syscall(SYS_CREATE_RULESET, ctypes.byref(attr),
                          ctypes.c_size_t(ctypes.sizeof(attr)), ctypes.c_uint32(0))
    for root in roots:
        try:
            fd = os.open(root, os.O_PATH | os.O_CLOEXEC)
        except OSError:
            continue
        rule = PathBeneathAttr(allowed_access=handled, parent_fd=fd)
        _syscall(SYS_ADD_RULE, ctypes.c_int(ruleset_fd), ctypes.c_int(RULE_PATH_BENEATH),
                 ctypes.byref(rule), ctypes.c_uint32(0))
        os.close(fd)
    _syscall(SYS_RESTRICT_SELF, ctypes.c_int(ruleset_fd), ctypes.c_uint32(0))
    os.close(ruleset_fd)


def main():
    payload = json.loads(os.environ["PLEXUS_LANDLOCK_PAYLOAD"])
    apply(int(payload["handled"]), payload["roots"])
    os.environ.pop("PLEXUS_LANDLOCK_PAYLOAD", None)
    target = payload["argv"]
    if payload.get("shell"):
        os.execv("/bin/sh", ["/bin/sh", "-c", payload["shell"]])
    os.execv(target[0], target)


main()
'''


class LandlockBackend(ConfinementBackend):
    """Landlock launcher：只限制写类权限，读/执行不受影响。"""

    name = "landlock"

    def __init__(self, python: str | None = None) -> None:
        self.python = python or sys.executable
        self._probed: bool | None = None

    def available(self) -> bool:
        if not sys.platform.startswith("linux"):
            return False
        if self._probed is None:
            # 用 ABI 探测：传 NULL 拿内核支持的 Landlock ABI 版本，>=1 才可用
            code = (
                "import ctypes\n"
                "libc=ctypes.CDLL(None,use_errno=True)\n"
                "f=libc.syscall\n"
                "f.restype=ctypes.c_long\n"
                "r=f(ctypes.c_long(444),ctypes.c_void_p(0),ctypes.c_size_t(0),ctypes.c_uint32(1))\n"
                "raise SystemExit(0 if r>0 else 1)\n"
            )
            try:
                proc = subprocess.run(
                    [self.python, "-c", code], capture_output=True, timeout=5,
                )
                self._probed = proc.returncode == 0
            except (OSError, subprocess.SubprocessError):
                self._probed = False
        return bool(self._probed)

    def wrap(self, policy: SandboxPolicy, argv, shell_command=None) -> Confinement:
        import json

        payload = {
            "handled": _LANDLOCK_WRITE_RIGHTS,
            "roots": [str(r) for r in policy.writable_roots],
            "argv": list(argv),
            "shell": shell_command,
        }
        return Confinement(
            argv=[self.python, "-c", _LANDLOCK_LAUNCHER],
            enforcement=ENFORCEMENT_FULL,
            backend=self.name,
            reason=(
                "Landlock 只限制写类权限，可写根 "
                f"{len(policy.writable_roots)} 个"
            ),
            env_extra={"PLEXUS_LANDLOCK_PAYLOAD": json.dumps(payload)},
        )


# --------------------------------------------------------------------------- #
# macOS：Seatbelt
# --------------------------------------------------------------------------- #

def _sbpl_profile(writable_roots: Sequence[Path]) -> str:
    """Seatbelt profile：默认放行，只拒绝文件写入，再把可写根放回来。

    这正是 DSH 文档强调的读法——它不是「默认拒绝的沙箱」。
    """
    lines = ["(version 1)", "(allow default)", "(deny file-write*)"]
    if writable_roots:
        parts = " ".join(f'(subpath "{Path(r).as_posix()}")' for r in writable_roots)
        lines.append(f"(allow file-write* {parts})")
    return "\n".join(lines)


class SeatbeltBackend(ConfinementBackend):
    """macOS sandbox-exec。"""

    name = "seatbelt"

    def __init__(self, executable: str | None = None) -> None:
        self.executable = executable or shutil.which("sandbox-exec") or ""

    def available(self) -> bool:
        return sys.platform == "darwin" and bool(self.executable)

    def wrap(self, policy: SandboxPolicy, argv, shell_command=None) -> Confinement:
        profile = _sbpl_profile(policy.writable_roots)
        cmd = [self.executable, "-p", profile, "--"]
        if shell_command is not None:
            cmd += ["/bin/sh", "-c", shell_command]
        else:
            cmd += list(argv)
        return Confinement(
            argv=cmd,
            enforcement=ENFORCEMENT_FULL,
            backend=self.name,
            reason=f"Seatbelt deny file-write* + {len(policy.writable_roots)} 个可写根",
        )


# --------------------------------------------------------------------------- #
# Windows：ACL restricted-token
# --------------------------------------------------------------------------- #

class WindowsAclBackend(ConfinementBackend):
    """Windows ACL restricted-token runner。

    DSH 的原生 runner 用受限令牌 + ACL 授权来限制写入。纯 Python 进程要
    CreateProcessAsUser 需要 SE_ASSIGNPRIMARYTOKEN 等特权（只有提权/服务身份
    才有），因此在普通进程里无法构造受限令牌子进程。按 DSH 的同一口径，
    这种情况报告「部分强制执行」：进程级约束（白名单、无 shell 解释、
    凭据脱敏、cwd 限定）照常生效，文件写入隔离降级。
    """

    name = "windows-acl"
    enforcement = ENFORCEMENT_PARTIAL

    def available(self) -> bool:
        return os.name == "nt"

    def wrap(self, policy: SandboxPolicy, argv, shell_command=None) -> Confinement:
        writable = ", ".join(str(r) for r in policy.writable_roots) or "(无)"
        if policy.read_only:
            reason = (
                "read-only 未授予任何可写根；受限令牌不可用，"
                "写入隔离依赖进程级约束（部分强制执行）"
            )
        else:
            reason = (
                f"受限令牌不可用，可写根仅声明 {writable}；"
                "写入隔离依赖进程级约束（部分强制执行）"
            )
        if shell_command is not None:
            return Confinement(
                argv=None,
                shell_command=shell_command,
                enforcement=ENFORCEMENT_PARTIAL,
                backend=self.name,
                reason=reason,
            )
        return Confinement(
            argv=list(argv),
            enforcement=ENFORCEMENT_PARTIAL,
            backend=self.name,
            reason=reason,
        )


# --------------------------------------------------------------------------- #
# 选择后端
# --------------------------------------------------------------------------- #

_CANDIDATES = (BwrapBackend, LandlockBackend, SeatbeltBackend, WindowsAclBackend)

# 后端可用性探测要起子进程（bwrap 试跑 / Landlock ABI 探测），缓存住避免每次建
# runner 都重复探测。
_AVAILABILITY: dict[str, bool] = {}


def _is_available(backend: ConfinementBackend) -> bool:
    if backend.name not in _AVAILABILITY:
        try:
            _AVAILABILITY[backend.name] = backend.available()
        except Exception:  # noqa: BLE001
            _AVAILABILITY[backend.name] = False
    return _AVAILABILITY[backend.name]


def select_backend(policy: SandboxPolicy) -> ConfinementBackend:
    """按平台挑一个可用后端；都不行时返回不隔离后端（仍能跑，但报告降级）。"""
    if not policy.confined:
        return NoConfinementBackend()
    for factory in _CANDIDATES:
        backend = factory()
        if _is_available(backend):
            return backend
    return NoConfinementBackend()


def probe_backends() -> dict:
    """诊断用：当前机器上各后端是否可用。"""
    out = {}
    for factory in _CANDIDATES:
        backend = factory()
        out[backend.name] = _is_available(backend)
    return out


def reset_probe_cache() -> None:
    """测试用：清掉探测缓存，让下次重新探测。"""
    _AVAILABILITY.clear()


__all__ = [
    "Confinement",
    "ConfinementBackend",
    "NoConfinementBackend",
    "BwrapBackend",
    "LandlockBackend",
    "SeatbeltBackend",
    "WindowsAclBackend",
    "select_backend",
    "probe_backends",
    "reset_probe_cache",
    "ENFORCEMENT_FULL",
    "ENFORCEMENT_PARTIAL",
    "ENFORCEMENT_NONE",
]