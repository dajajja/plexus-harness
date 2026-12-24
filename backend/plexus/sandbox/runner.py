# -*- coding: utf-8 -*-
"""
runner.py —— 沙箱执行器（SandboxRunner）

对齐 DeepSeek Harness 的沙箱模型：**只管控文件系统写入**，网络与进程可见性不在
沙箱管辖范围内。三档模式（见 modes.py）：

  read-only          : 读允许，写一律拒绝
  workspace-write    : 只允许在工作区（及额外授权目录）内写
  danger-full-access : 绕过隔离，直接 spawn 原始 argv

三档由平台后端在 spawn 之前落地（见 backends.py）：
  Linux  → bwrap（兜底 Landlock）  macOS → Seatbelt  Windows → ACL 受限令牌

在平台后端之上，再叠三层进程级约束（后端不可用时这几层仍全部生效）：

  ① 不经过 shell 解释器：命令先解析成 argv 再 exec，`;`、`&&`、`|`、`$(...)` 这类
     控制符在源头就被拒绝，不再交给 shell 去解释（注入面直接消失）。
     只有 echo / dir 这类 shell 内建命令才走受控 shell 分支，且此时控制符已被校验过。
  ② 危险片段黑名单：挡住明显不可逆的操作，避免在后端降级的平台上造成真实破坏。
  ③ 进程树清理 + 环境变量脱敏：超时杀整组，子进程拿不到凭据。

**不做命令白名单**：DSH 的沙箱不检查命令名，策略属于审批层
（allow/deny/ask），不属于沙箱。这里同样只做 OS 级隔离 + 上述兜底约束，
「这个命令能不能跑」由权限级别与人工审批决定。

模式可用 PLEXUS_SANDBOX_MODE 覆盖默认值（read-only / workspace-write /
danger-full-access），也接受权限级别的直接映射。
"""
from __future__ import annotations

import os
import shlex
import signal
import subprocess
from pathlib import Path
from typing import Iterable, List, Sequence, Tuple

from .backends import (
    ENFORCEMENT_FULL,
    ENFORCEMENT_NONE,
    Confinement,
    select_backend,
)
from .modes import (
    SandboxMode,
    SandboxPolicy,
    build_policy,
    resolve_mode,
    sandbox_mode_from_label,
    sandbox_mode_from_permission,
)


# 危险/不可逆命令片段（命中即拒绝）。挡的是「一次就不可逆」的操作，
# 例如格式化磁盘、关机、删根目录；正常的开发命令不受影响。
DANGEROUS_FRAGMENTS = (
    "rm -rf", "rm -r", "rm -fr", "mkfs", "format ", "fdisk",
    "shutdown", "reboot", "del /s", "rd /s", "rd /q",
    "del /f", "del /q", "rmdir /s", "diskpart", "reg delete",
    "reg add", "sc stop", "sc delete", "taskkill", "net stop",
    ":(){", "curl | sh", "wget | sh", "invoke-expression", "iex(",
    "chmod 777", "> /dev/sda", "dd if=",
)

# shell 内建命令：没有独立可执行文件，只能交给 shell 跑（控制符已提前校验）。
SHELL_BUILTINS = frozenset({"echo", "dir", "type", "cd", "pwd", "cls", "set"})

# Windows cmd 的文件操作是内建命令（`mkdir`、`del` 在 Windows 上没有独立可执行
# 文件，直接 exec 会 WinError 2）。只加文件操作相关的，不加 call/start 这类
# 会扩大解释面的内建。
_NT_SHELL_BUILTINS = frozenset({
    "mkdir", "md", "rmdir", "rd", "del", "erase",
    "copy", "move", "ren", "rename", "mklink", "pushd", "popd",
})


def _shell_builtins() -> frozenset:
    """当前平台的内建命令集合。"""
    if os.name == "nt":
        return SHELL_BUILTINS | _NT_SHELL_BUILTINS
    return SHELL_BUILTINS

# read-only 模式下的写操作程序。平台后端不可用时（Windows 无受限令牌）文件写入
# 拦不住，这里补一层命令级拒绝，让 read-only 在降级平台上仍然有约束力。
WRITE_PROGRAMS = frozenset({
    "mkdir", "touch", "cp", "copy", "mv", "move", "rm", "del", "rmdir",
    "tar", "zip", "unzip", "gzip", "chmod", "chown", "ln", "tee",
    "pip", "npm", "pnpm", "yarn", "cargo", "go", "dotnet", "make",
    "cmake", "gcc", "g++", "clang", "rustc",
})

# 环境变量名里出现这些片段，就不传给子进程（防止凭据外泄）。
_SECRET_ENV_MARKERS = (
    "api_key", "apikey", "token", "secret", "password", "passwd",
    "credential", "private_key", "access_key", "session_key",
)

# 控制操作符：出现在引号外即拒绝（避免依赖 shell 语义）。
_CONTROL_CHARS = frozenset(";|&><`\n\r")


def _has_control_operators(command: str) -> bool:
    """引号外是否出现 shell 控制符。引号内的 `;` 是普通字符（如 python -c "a; b"）。"""
    quote = ""
    i = 0
    n = len(command)
    while i < n:
        ch = command[i]
        if quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch in "\"'":
            quote = ch
            i += 1
            continue
        if ch in _CONTROL_CHARS:
            return True
        if ch == "$" and i + 1 < n and command[i + 1] == "(":
            return True
        i += 1
    return False


def _split_command(command: str) -> List[str]:
    """把命令行拆成 argv。Windows 下 posix=False 才不会被反斜杠路径坑到。"""
    if os.name == "nt":
        parts = shlex.split(command, posix=False)
        # posix=False 会保留外层引号，这里手工剥掉成对的引号
        out: List[str] = []
        for p in parts:
            if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'":
                p = p[1:-1]
            out.append(p)
        return out
    return shlex.split(command, posix=True)


def _program_name(token: str) -> str:
    """取可执行程序名并归一化：去目录、转小写、去 .exe/.cmd 等后缀。"""
    name = Path(token.replace("\\", "/")).name.lower()
    for ext in (".exe", ".cmd", ".bat", ".com", ".ps1", ".py"):
        if name.endswith(ext):
            name = name[: -len(ext)]
            break
    return name


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


class SandboxRunner:
    """受限命令执行器。"""

    def __init__(
        self,
        root: str | Path = "./workspace",
        timeout: float = 10.0,
        max_output: int = 2000,
        encoding: str | None = None,
        scrub_env: bool | None = None,
        mode: SandboxMode | str | None = None,
        writable_roots: Iterable[str | Path] | None = None,
    ) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.max_output = max_output
        # Windows cmd 默认输出 GBK(cp936)；Linux/macOS 用 UTF-8。
        # 允许调用方显式覆盖（例如 PowerShell 7 的 UTF-8 输出）。
        self.encoding = encoding or ("gbk" if os.name == "nt" else "utf-8")

        # 沙箱模式：显式传入 > PLEXUS_SANDBOX_MODE > 默认 workspace-write
        self.mode = resolve_mode(mode)
        self.policy: SandboxPolicy = build_policy(
            self.mode, self.root, writable_roots,
        )
        self._backend = select_backend(self.policy)
        # 建临时区，供 workspace-write 下子进程落临时文件
        if self.policy.temp_root is not None:
            try:
                self.policy.temp_root.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass

        # 默认脱敏；PLEXUS_SANDBOX_PASS_ENV=1 可放开（子进程需要凭据的场景）
        self.scrub_env = (
            not _truthy(os.getenv("PLEXUS_SANDBOX_PASS_ENV"))
            if scrub_env is None else scrub_env
        )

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
    def _check_blacklist(self, command: str) -> None:
        low = command.lower()
        for frag in DANGEROUS_FRAGMENTS:
            if frag in low:
                raise PermissionError(f"危险命令被拒绝: {command[:60]}")

    def _check_mode(self, program: str, argv: Sequence[str]) -> None:
        """read-only 下拒绝写操作；后端能落地写隔离时这层是双保险。"""
        if not self.policy.read_only:
            return
        if program in WRITE_PROGRAMS:
            raise PermissionError(
                f"read-only 模式禁止写操作: {program}"
                "（切换到 workspace-write 才能修改文件）"
            )

    def _validate(self, command: str) -> Tuple[object, bool]:
        """校验命令并返回 (popen 的第一个参数, 是否走 shell)。"""
        cmd = command.strip()
        if not cmd:
            raise PermissionError("空命令")
        if "\x00" in cmd:
            raise PermissionError("命令包含非法字符")
        if _has_control_operators(cmd):
            raise PermissionError(f"命令包含 shell 控制符（; | & > < ` $( 等），已拒绝: {cmd[:60]}")
        self._check_blacklist(cmd)

        argv = _split_command(cmd)
        if not argv:
            raise PermissionError("无法解析命令")
        program = _program_name(argv[0])
        self._check_mode(program, argv)

        # 内建命令没有独立可执行文件，只能交给 shell；控制符已校验过，此处安全
        if program in _shell_builtins():
            return cmd, True
        return argv, False

    # ---- 子进程环境 ----
    def _child_env(self) -> dict:
        env = dict(os.environ)
        if not self.scrub_env:
            return env
        kept = {}
        for key, value in env.items():
            low = key.lower()
            if any(marker in low for marker in _SECRET_ENV_MARKERS):
                continue
            kept[key] = value
        return kept

    # ---- 进程树清理 ----
    @staticmethod
    def _kill_tree(proc: subprocess.Popen) -> None:
        """杀掉整个子进程树，避免孙进程变孤儿继续跑。"""
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True, check=False,
            )
        else:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass

    # ---- 隔离包装 ----
    def _confine(self, target, use_shell: bool) -> Confinement:
        """把待执行目标交给平台后端包装。后端不可用时按进程级约束跑。"""
        if use_shell:
            argv: List[str] = []
            shell_command = str(target)
        else:
            argv = list(target)  # type: ignore[arg-type]
            shell_command = None
        return self._backend.wrap(self.policy, argv, shell_command)

    # ---- 执行 ----
    def run_command(self, command: str) -> Tuple[bool, str]:
        """执行命令，返回 (ok, output)。"""
        target, use_shell = self._validate(command)
        confined = self._confine(target, use_shell)

        env = self._child_env()
        if confined.env_extra:
            env.update({k: str(v) for k, v in confined.env_extra.items()})

        kwargs = dict(
            cwd=str(self.root),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        if confined.argv is None:
            # 后端没包装，沿用 runner 原本的 shell 语义
            popen_target = confined.shell_command
            kwargs["shell"] = True
        else:
            popen_target = confined.argv
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            # 独立会话：超时能整组杀掉，命令也没法抢占终端信号
            kwargs["start_new_session"] = True

        try:
            proc = subprocess.Popen(popen_target, **kwargs)
        except OSError as exc:
            return False, f"[启动失败] {exc}"

        timed_out = False
        try:
            out_b, err_b = proc.communicate(timeout=self.timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            self._kill_tree(proc)
            try:
                out_b, err_b = proc.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                out_b, err_b = b"", b""

        stdout = (out_b or b"").decode(self.encoding, errors="replace")
        stderr = (err_b or b"").decode(self.encoding, errors="replace")
        out = stdout + (("\n" + stderr) if stderr else "")
        out = out.strip()

        if timed_out:
            out = f"[超时] 命令超过 {self.timeout}s 被终止（已清理子进程树）" + (
                f"\n{out}" if out else ""
            )
        if len(out) > self.max_output:
            out = out[: self.max_output] + " …(输出截断)"
        return (not timed_out) and proc.returncode == 0, out

    # ---- 诊断 ----
    def policy_summary(self) -> dict:
        """当前生效的沙箱策略，供健康检查 / 启动横幅展示。"""
        return {
            "root": str(self.root),
            "timeout": self.timeout,
            "mode": self.mode.value,
            "confined": self.policy.confined,
            "backend": self._backend.name,
            "enforcement": self._enforcement(),
            "writable_roots": [str(p) for p in self.policy.writable_roots],
            "temp_root": str(self.policy.temp_root) if self.policy.temp_root else None,
            "shell_interpreted": False,
            "scrub_env": self.scrub_env,
        }

    def _enforcement(self) -> str:
        """隔离强度：full / partial / none。

        danger-full-access 不隔离是设计如此（none）；受限模式下后端若达不到
        完整隔离（如 Windows 缺受限令牌），报告 partial。
        """
        if not self.policy.confined:
            return ENFORCEMENT_NONE
        return getattr(self._backend, "enforcement", ENFORCEMENT_FULL)


__all__ = [
    "SandboxRunner",
    "DANGEROUS_FRAGMENTS",
    "SHELL_BUILTINS",
    "WRITE_PROGRAMS",
    "SandboxMode",
    "SandboxPolicy",
    "build_policy",
    "resolve_mode",
    "sandbox_mode_from_label",
    "sandbox_mode_from_permission",
]