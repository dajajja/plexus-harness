# -*- coding: utf-8 -*-
"""
loader.py —— 从目录加载技能包（SKILL.md）

目录约定（PLEXUS_SKILLS_DIR，默认 backend/skills）：

    skills/
    ├── git_workflow/
    │   └── SKILL.md
    └── review.md

SKILL.md 用 YAML frontmatter 描述元数据，正文即注入系统提示词的指令：

    ---
    name: git_workflow
    description: Git 提交与分支操作规范
    tools: [run_shell]
    deps: []
    enabled: false
    ---
    提交前先跑 `git status` ...

安全约束：
  - 只读取目录内的 .md 文件，不执行技能里的任何代码；
  - tools 只是"依赖哪些工具"，技能本身不能凭空获得权限；
  - enabled 只是初始状态，仍然受能力门与手动开关约束。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from .skill import Skill

SOURCE_DIR = "dir"
_FM_DELIM = "---"


def default_skills_dir() -> Path:
    """技能目录：PLEXUS_SKILLS_DIR 优先，否则 backend/skills。"""
    raw = (os.getenv("PLEXUS_SKILLS_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return Path(__file__).resolve().parents[2] / "skills"


def _parse_frontmatter(text: str) -> tuple[Dict[str, Any], str]:
    """拆出 YAML frontmatter 与正文。没有 frontmatter 时返回 ({}, 全文)。"""
    stripped = text.lstrip("\ufeff")
    if not stripped.startswith(_FM_DELIM):
        return {}, stripped.strip()
    lines = stripped.splitlines()
    # 第一行是 ---，找下一条 ---
    end = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == _FM_DELIM:
            end = idx
            break
    if end is None:
        return {}, stripped.strip()
    raw_meta = "\n".join(lines[1:end])
    body = "\n".join(lines[end + 1:]).strip()
    try:
        import yaml  # PyYAML 随 langchain 一起安装
        meta = yaml.safe_load(raw_meta) or {}
    except Exception:  # noqa: BLE001 - frontmatter 坏了不应该拖垮整个目录
        meta = {}
    return (meta if isinstance(meta, dict) else {}), body


def _as_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(v).strip() for v in value if str(v).strip()]
    return []


def parse_skill_file(path: Path, *, default_name: str | None = None) -> Optional[Skill]:
    """解析一个 SKILL.md / *.md；内容为空或没有指令时返回 None。"""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    meta, body = _parse_frontmatter(text)
    name = str(meta.get("name") or default_name or path.stem).strip()
    if not name:
        return None
    description = str(meta.get("description") or "").strip()
    instructions = body.strip()
    if not instructions and not description:
        return None
    return Skill(
        name=name,
        description=description or name,
        instructions=instructions,
        tools=_as_list(meta.get("tools")),
        deps=_as_list(meta.get("deps")),
        enabled=bool(meta.get("enabled", False)),
        source=SOURCE_DIR,
    )


def load_skills_from_dir(root: str | Path | None = None) -> List[Skill]:
    """扫描技能目录，返回全部可用技能（按名字去重，目录形式优先）。"""
    base = Path(root).resolve() if root else default_skills_dir()
    if not base.is_dir():
        return []
    found: Dict[str, Skill] = {}
    # 1) 子目录形式：<name>/SKILL.md
    for child in sorted(base.iterdir()):
        if not child.is_dir() or child.name.startswith((".", "_")):
            continue
        skill_file = child / "SKILL.md"
        if not skill_file.is_file():
            # 兼容小写 skill.md
            skill_file = child / "skill.md"
        if not skill_file.is_file():
            continue
        skill = parse_skill_file(skill_file, default_name=child.name)
        if skill:
            found[skill.name] = skill
    # 2) 平铺形式：<name>.md（与目录同名时目录优先）
    for md in sorted(base.glob("*.md")):
        skill = parse_skill_file(md, default_name=md.stem)
        if skill and skill.name not in found:
            found[skill.name] = skill
    return list(found.values())


__all__ = [
    "SOURCE_DIR",
    "default_skills_dir",
    "load_skills_from_dir",
    "parse_skill_file",
]
