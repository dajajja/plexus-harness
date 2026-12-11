# -*- coding: utf-8 -*-
"""provider.py —— 技能提供方（SkillProvider）

对应 DeepSeek Harness 三层拆分中的第一层：只负责"从哪些来源发现技能"，
不负责启用、权限或提示词注入。

内置来源：
  - BuiltinSkillProvider：代码里定义的内置技能
  - DirectorySkillProvider：backend/skills 下的 SKILL.md / *.md
  - HttpSkillProvider：可选的远程 JSON 清单（PLEXUS_SKILLS_URL）

Provider 只返回 Skill 数据，技能正文不会被当作代码执行。
"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, Iterable, List

from .loader import default_skills_dir, load_skills_from_dir
from .skill import Skill


def _as_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(v).strip() for v in value if str(v).strip()]
    return []


def _clone(skill: Skill) -> Skill:
    """复制技能，避免 Provider 与 Registry 共享可变状态。"""
    return replace(skill, tools=list(skill.tools), deps=list(skill.deps))


class SkillProvider(ABC):
    """技能发现接口。"""

    id: str = "provider"
    priority: int = 0

    @abstractmethod
    def discover(self) -> List[Skill]:
        """返回当前可发现的全部技能（不判断启用状态）。"""

    def snapshot(self) -> Dict[str, Any]:
        return {"id": self.id, "priority": self.priority}


class BuiltinSkillProvider(SkillProvider):
    """代码内置技能。"""

    def __init__(
        self,
        skills: Iterable[Skill],
        *,
        id: str = "builtin",
        priority: int = 10,
    ) -> None:
        self.id = id
        self.priority = priority
        self._skills = [_clone(s) for s in skills]

    def discover(self) -> List[Skill]:
        return [_clone(s) for s in self._skills]


class DirectorySkillProvider(SkillProvider):
    """从本地目录发现技能（SKILL.md / 平铺 md）。"""

    def __init__(
        self,
        root: str | Path | None = None,
        *,
        id: str = "dir",
        priority: int = 50,
    ) -> None:
        self.id = id
        self.priority = priority
        self.root = Path(root) if root else default_skills_dir()

    def discover(self) -> List[Skill]:
        skills = load_skills_from_dir(self.root)
        for skill in skills:
            skill.source = self.id
            skill.priority = self.priority
        return skills

    def snapshot(self) -> Dict[str, Any]:
        return {**super().snapshot(), "path": str(self.root)}


class HttpSkillProvider(SkillProvider):
    """从 HTTP JSON 清单发现远程技能。

    清单格式：
        {"skills": [{"name": "...", "description": "...",
                     "instructions": "...", "tools": [...],
                     "deps": [...], "enabled": false}]}
    也接受顶层数组。远程内容只作为提示词文本，不会被执行。
    """

    def __init__(
        self,
        url: str,
        *,
        id: str = "remote",
        priority: int = 30,
        timeout: float = 5.0,
    ) -> None:
        self.id = id
        self.priority = priority
        self.url = url
        self.timeout = timeout

    def discover(self) -> List[Skill]:
        if not self.url.lower().startswith(("http://", "https://")):
            raise ValueError("PLEXUS_SKILLS_URL 必须是 http(s) 地址")
        import httpx

        resp = httpx.get(self.url, timeout=self.timeout, follow_redirects=True)
        resp.raise_for_status()
        data = resp.json()
        raw = data.get("skills", []) if isinstance(data, dict) else data
        if not isinstance(raw, list):
            raise ValueError('远程技能清单格式错误：需要数组或 {"skills": [...]}')
        skills: List[Skill] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            skills.append(Skill(
                name=name,
                description=str(item.get("description") or name).strip(),
                instructions=str(item.get("instructions") or "").strip(),
                tools=_as_list(item.get("tools")),
                deps=_as_list(item.get("deps")),
                enabled=bool(item.get("enabled", False)),
                source=self.id,
                priority=self.priority,
            ))
        return skills

    def snapshot(self) -> Dict[str, Any]:
        return {**super().snapshot(), "url": self.url}


def default_providers(
    builtin: Iterable[Skill],
    *,
    skills_dir: str | Path | None = None,
) -> List[SkillProvider]:
    """默认 Provider 组合：内置 + 目录，配置了 URL 时再加远程。"""
    providers: List[SkillProvider] = [
        BuiltinSkillProvider(builtin, priority=10),
        DirectorySkillProvider(skills_dir, priority=50),
    ]
    remote = (os.getenv("PLEXUS_SKILLS_URL") or "").strip()
    if remote:
        providers.append(HttpSkillProvider(remote, priority=30))
    return providers


__all__ = [
    "SkillProvider",
    "BuiltinSkillProvider",
    "DirectorySkillProvider",
    "HttpSkillProvider",
    "default_providers",
]
