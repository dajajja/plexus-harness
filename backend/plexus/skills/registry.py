# -*- coding: utf-8 -*-
"""
registry.py —— 能力包注册表（SkillRegistry）

统一登记 / 查找 / 启用能力包。
能力门安全默认关：任何能力必须显式 enable() 才可被加载执行。
依赖校验：启用前检查其依赖能力也须已启用。

手动开关与自动开关的关系：
  - sync 阶段会按"工具是否齐全"自动 enable/disable；
  - 用户在设置页手动 disable 的技能记进 manual_disabled，sync 不再自动打开；
  - 手动 enable 会清除该记录。
"""
from __future__ import annotations
from typing import Dict, Iterable, List, Optional, Set

from .skill import Skill


class SkillRegistry:
    """能力包注册表。"""

    def __init__(self) -> None:
        self._skills: Dict[str, Skill] = {}
        self._manual_disabled: Set[str] = set()

    # ---- 注册 / 查找 ----
    def register(self, skill: Skill, *, replace: bool = False) -> None:
        if skill.name in self._skills:
            if not replace:
                raise ValueError(f"能力已存在: {skill.name}")
        self._skills[skill.name] = skill

    def find(self, name: str) -> Optional[Skill]:
        return self._skills.get(name)

    def list(self) -> List[str]:
        return list(self._skills)

    def unregister(self, name: str) -> bool:
        self._manual_disabled.discard(name)
        return self._skills.pop(name, None) is not None

    def remove_source(self, source: str) -> int:
        """摘除某个来源的全部技能（目录重载时用），返回移除数量。"""
        names = [n for n, s in self._skills.items() if s.source == source]
        for n in names:
            self.unregister(n)
        return len(names)

    def replace_source(self, source: str, skills: Iterable[Skill]) -> None:
        """整体替换某个来源的技能（目录热重载）。"""
        self.remove_source(source)
        for skill in skills:
            skill.source = source
            self.register(skill, replace=True)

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
        self._manual_disabled.discard(name)
        return skill

    def disable(self, name: str, *, manual: bool = False) -> None:
        skill = self._skills.get(name)
        if skill:
            skill.enabled = False
        if manual:
            self._manual_disabled.add(name)

    def is_manual_disabled(self, name: str) -> bool:
        return name in self._manual_disabled

    # ---- 加载 ----
    def load(self, name: str) -> Skill:
        """返回能力包（若未启用则拒绝，体现能力门）。"""
        skill = self._skills.get(name)
        if skill is None:
            raise KeyError(f"未注册的能力: {name}")
        if not skill.enabled:
            raise PermissionError(f"能力 {name} 未启用（能力门默认关闭，请先 enable）")
        return skill

    # ---- 状态快照 ----
    def snapshot(self) -> List[dict]:
        return [
            {
                "name": s.name,
                "description": s.description,
                "enabled": s.enabled,
                "tools": list(s.tools),
                "deps": list(s.deps),
                "source": s.source,
                "manual_disabled": s.name in self._manual_disabled,
            }
            for s in (self._skills[n] for n in self._skills)
        ]
