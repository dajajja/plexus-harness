# -*- coding: utf-8 -*-
"""
instructions.py —— AGENTS.md 指令链加载

对齐 DeepSeek Harness 的指令链设计：
  - user-global: $PLEXUS_HOME/AGENTS.md（用户级全局指令）
  - project root: <project_root>/AGENTS.md
  - 逐级到 cwd：从 project root 向上扫描到 cwd 之间的每一级
  - .local.md 变体：<project_root>/AGENTS.local.md（不进版本库）

预算控制：
  - 总指令链不超过 64KiB
  - 超出时从最外层（user-global）开始截断，优先保留项目级指令

去重：
  - 完全相同的文件内容只注入一次
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import List

MAX_INSTRUCTIONS_BYTES = 64 * 1024


@dataclass(frozen=True)
class InstructionSource:
    path: str
    text: str


def _read_if_exists(path: Path) -> str | None:
    try:
        if path.is_file():
            # utf-8-sig：自动剥离 Windows 编辑器可能写入的 BOM，避免 BOM 字符混进提示词
            return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        pass
    return None


def _user_global_dir() -> Path:
    home = os.getenv("PLEXUS_HOME")
    if home:
        return Path(home)
    return Path.home() / ".plexus"


def _find_project_root(start: Path) -> Path:
    """从 start 向上找，直到遇到含 AGENTS.md 的目录，或到盘符根。"""
    current = start.resolve()
    for _ in range(50):
        if (current / "AGENTS.md").is_file():
            return current
        if current.parent == current:
            break
        current = current.parent
    return start.resolve()


def load_instruction_chain(cwd: str | None = None) -> List[InstructionSource]:
    """
    按 DSH 顺序加载指令链：
      1. $PLEXUS_HOME/AGENTS.md（user-global）
      2. <project_root>/AGENTS.md
      3. <project_root>/AGENTS.local.md
      4. 从 project_root 逐级向下到 cwd 的每一级 AGENTS.md

    返回按渲染顺序排列的 InstructionSource 列表（已去重、已按预算截断）。
    """
    cwd_path = Path(cwd).resolve() if cwd else Path.cwd()
    project_root = _find_project_root(cwd_path)

    sources: List[InstructionSource] = []
    seen_texts: set[str] = set()

    def _add(path: Path) -> None:
        text = _read_if_exists(path)
        if text is None:
            return
        text_stripped = text.strip()
        if not text_stripped or text_stripped in seen_texts:
            return
        seen_texts.add(text_stripped)
        sources.append(InstructionSource(path=str(path), text=text_stripped))

    # 1. user-global
    _add(_user_global_dir() / "AGENTS.md")

    # 2. project root AGENTS.md
    _add(project_root / "AGENTS.md")

    # 3. project root AGENTS.local.md
    _add(project_root / "AGENTS.local.md")

    # 4. 从 project_root 逐级向下到 cwd
    try:
        rel = cwd_path.relative_to(project_root)
        parts = rel.parts
    except ValueError:
        parts = ()

    current = project_root
    for part in parts:
        current = current / part
        _add(current / "AGENTS.md")

    # 按预算截断：从最外层（user-global）开始砍，优先保留项目级
    total = sum(len(s.text.encode("utf-8")) for s in sources)
    if total > MAX_INSTRUCTIONS_BYTES:
        trimmed: List[InstructionSource] = []
        running = 0
        for s in reversed(sources):
            size = len(s.text.encode("utf-8"))
            if running + size <= MAX_INSTRUCTIONS_BYTES:
                trimmed.append(s)
                running += size
        sources = list(reversed(trimmed))

    return sources


def render_instructions_section(cwd: str | None = None) -> str:
    """
    渲染成 PromptSection 可注入的文本块。
    没有任何指令文件时返回空字符串。
    """
    sources = load_instruction_chain(cwd)
    if not sources:
        return ""

    blocks: list[str] = []
    for s in sources:
        blocks.append(f"<!-- {s.path} -->\n{s.text}")

    header = "# 项目指令（AGENTS.md 链）\n以下指令由项目目录中的 AGENTS.md 文件提供，优先级高于通用规则。"
    return header + "\n\n" + "\n\n".join(blocks)


__all__ = [
    "InstructionSource",
    "load_instruction_chain",
    "render_instructions_section",
    "MAX_INSTRUCTIONS_BYTES",
]