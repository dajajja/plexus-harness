# -*- coding: utf-8 -*-
"""
builtin.py —— 内置工具集（P3）

一组开箱即用的工具，全部用 langchain 的 @tool 定义（自带 pydantic 参数校验）。
按能力分三类：
  - 计算：add / multiply
  - 文件：read_file / write_file / list_dir（限定在沙箱目录内，防路径逃逸）
  - 网络：web_fetch（拉取网页正文，需 httpx）

安全默认关：文件工具只在指定的沙箱目录内工作，越界直接拒绝。
"""
from __future__ import annotations
import os
from pathlib import Path
from typing import Iterable, List

from langchain_core.tools import BaseTool, tool

from ..sandbox.modes import SandboxMode, sandbox_mode_from_permission
from ..sandbox.runner import SandboxRunner
from .result import ToolResult, truncate


# ============ 计算工具 ============

@tool
def add(a: int, b: int) -> str:
    """Add two integers and return their sum."""
    return str(truncate(a + b))


@tool
def multiply(a: int, b: int) -> str:
    """Multiply two integers and return the product."""
    return str(truncate(a * b))


# ============ 文件工具（沙箱目录约束） ============

def _is_within(path: Path, root: Path) -> bool:
    """path 是否在 root 目录内（解析符号链接后判断，避免 .. / 前缀绕过）。"""
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def make_file_tools(root: str | Path,
                    extra_roots: Iterable[str | Path] | None = None) -> List[BaseTool]:
    """生成受限在 root 目录内的文件工具。

    root 是沙箱工作目录；任何工具都无法读取/写入目录之外的文件，
    这体现"安全默认关"——越界直接抛异常，由 harness 捕获回传给模型。
    """
    base = Path(root).resolve()
    # 允许的根目录：会话工作目录 + 额外白名单（上传目录、PLEXUS_ALLOWED_ROOTS）。
    # 默认不再放行任意绝对路径：模型只能访问这些根目录内的文件。
    roots: List[Path] = [base]
    for r in (extra_roots or []):
        if not r:
            continue
        p = Path(r).resolve()
        if p not in roots:
            roots.append(p)
    for raw in (os.getenv("PLEXUS_ALLOWED_ROOTS") or "").split(os.pathsep):
        raw = raw.strip()
        if raw:
            p = Path(raw).expanduser().resolve()
            if p not in roots:
                roots.append(p)

    def _resolve(path: str) -> Path:
        """解析路径：相对路径基于工作目录；绝对路径必须在允许的根目录内。"""
        full = Path(path)
        if not full.is_absolute():
            full = base / path
        full = full.resolve()
        if not any(_is_within(full, r) for r in roots):
            allowed = "、".join(str(r) for r in roots)
            raise PermissionError(f"路径越界，禁止访问: {path}（允许的根目录：{allowed}）")
        return full

    @tool
    def read_file(path: str) -> str:
        """Read a text file from local filesystem. Relative paths are based on workspace root.
        For image files (.png/.jpg/.jpeg/.webp/.gif), returns a marker that the harness
        converts into a multimodal image message so vision-capable models can see the picture.
        """
        p = _resolve(path)
        _IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
        if p.suffix.lower() in _IMG_EXT:
            return f"__IMAGE_FILE__:{p}"
        return str(truncate(p.read_text(encoding="utf-8", errors="replace")))

    @tool
    def write_file(path: str, content: str) -> str:
        """Write content to a local file. Relative paths are based on workspace root."""
        p = _resolve(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"已写入 {path}（{len(content)} 字符）"

    @tool
    def list_dir(path: str = ".") -> str:
        """List entries in a local directory. Returns FULL absolute paths so you can directly use them with read_file/write_file."""
        p = _resolve(path)
        entries = []
        for e in sorted(p.iterdir()):
            suffix = "/" if e.is_dir() else ""
            entries.append(f"{e.resolve()}{suffix}")
        return str(truncate("\n".join(entries)))

    return [read_file, write_file, list_dir]


# ============ 网络工具 ============

@tool
def web_fetch(url: str) -> str:
    """Fetch and return the text content of a web page (first 4000 chars)."""
    import httpx
    try:
        resp = httpx.get(url, timeout=10, follow_redirects=True)
        resp.raise_for_status()
        return str(truncate(resp.text))
    except Exception as exc:  # noqa: BLE001
        return str(ToolResult(ok=False, error=str(exc)))




# ============ Shell 工具（在工作目录内执行命令） ============
def make_shell_tool(root, *, timeout: float | None = None,
                    max_output: int | None = None,
                    mode: SandboxMode | str | None = None,
                    writable_roots: Iterable[str | Path] | None = None):
    """操作本地电脑的核心：在工作目录 cwd 下跑 shell 命令。

    mode 决定沙箱三档（read-only / workspace-write / danger-full-access）；
    不传时由 PLEXUS_SANDBOX_MODE 或默认 workspace-write 决定。
    """
    base = Path(root).resolve()
    runner = SandboxRunner(
        base,
        timeout=float(timeout if timeout is not None
                      else os.getenv("PLEXUS_SHELL_TIMEOUT", "60")),
        max_output=int(max_output if max_output is not None
                       else os.getenv("PLEXUS_SHELL_MAX_OUTPUT", "8000")),
        mode=mode,
        writable_roots=writable_roots,
    )

    @tool
    def run_shell(command: str) -> str:
        """Run a shell command in the workspace directory and return stdout/stderr.
        Use it to list files, run scripts, inspect the environment."""
        try:
            ok, out = runner.run_command(command)
            return str(truncate(out or f"(exit {0 if ok else 1}) no output"))
        except PermissionError as exc:
            # 危险命令黑名单 / 越界：明确告诉模型，别让它反复重试
            return f"命令被拒绝: {exc}"
        except Exception as exc:  # noqa: BLE001
            return f"命令执行失败: {exc}"

    return [run_shell]


def builtin_tools(workspace: str | Path = "./workspace",
                  permission=None) -> List[BaseTool]:
    """完整工具集：计算 + 文件 + shell + 网络。

    permission 可传 PermissionLevel（或 "read_only"/"workspace_write"/"full_access"
    字符串），由它映射出沙箱模式；不传时读环境变量。
    """
    # 上传文件落在 PLEXUS_WORKSPACE/uploads，和会话 cwd 可能不是同一个目录，
    # 所以把它加进文件工具的允许根目录，否则刚上传的文件会读不到。
    extra_roots = [Path(workspace) / "uploads"]
    ws = os.getenv("PLEXUS_WORKSPACE")
    if ws:
        extra_roots.append(Path(ws) / "uploads")
    mode = sandbox_mode_from_permission(permission) if permission is not None else None
    return [
        add, multiply,
        *make_file_tools(workspace, extra_roots=extra_roots),
        *make_shell_tool(workspace, mode=mode, writable_roots=extra_roots),
        web_fetch,
    ]