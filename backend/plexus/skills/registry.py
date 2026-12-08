# -*- coding: utf-8 -*-
"""
registry.py —— 能力包注册表（SkillRegistry）

统一登记 / 查找 / 启用能力包。
能力门安全默认关：任何能力必须显式 enable() 才可被加载执行。
依赖校验：启用前检查其依赖能力也须已启用。
"""
from __future__ import annotations
from typing import Dict, List, Optional

from .skill import Skill


class SkillRegistry:
    """能力包注册表。"""

    def __init__(self) -> None:
        self._skills: Dict[str, Skill] = {}

    # ---- 注册 / 查找 ----
    def register(self, skill: Skill) -> None:
        if skill.name in self._skills:
            raise ValueError(f"能力已存在: {skill.name}")
        self._skills[skill.name] = skill

    def find(self, name: str) -> Optional[Skill]:
        return self._skills.get(name)

    def list(self) -> List[str]:
        return list(self._skills)

    # ---- 能力门（安全默认关）----
    def enable(self, name: str) -> Skill:
        """显式开启能力，先校验依赖。"""
        skill = self._skills.get(name)
        if skill is None:
            raise KeyError(f"未注册的能力: {name}")
        for dep in skill.deps:                 # 依赖能力必须已开启
            d = self._skills.get(dep)
            if d is None or not d.enabled:
                raise RuntimeError(f"能力 {name} 依赖 {dep}，但该依赖未启用")
        skill.enabled = True
        return skill

    def disable(self, name: str) -> None:
        skill = self._skills.get(name)
        if skill:
            skill.enabled = False

    # ---- 加载 ----
    def load(self, name: str) -> Skill:
        """返回能力包（若未启用则拒绝，体现能力门）。"""
        skill = self._skills.get(name)
        if skill is None:
            raise KeyError(f"未注册的能力: {name}")
        if not skill.enabled:
            raise PermissionError(f"能力 {name} 未启用（能力门默认关闭，请先 enable）")
        return skill
