# -*- coding: utf-8 -*-
"""manager.py —— 把多个 SkillProvider 的发现结果汇总进 SkillRegistry。

Registry 负责单条技能的注册/合并/去重/优先级，Manager 负责：
  - 按 provider 优先级收集全部技能；
  - 同名技能由高优先级 Provider 覆盖，低优先级只补空字段；
  - 重载时保留手动关闭状态与已启用状态。
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Tuple

from .provider import SkillProvider
from .registry import SkillRegistry
from .skill import Skill


class SkillManager:
    def __init__(
        self,
        registry: SkillRegistry,
        providers: Iterable[SkillProvider],
    ) -> None:
        self.registry = registry
        self.providers = list(providers)
        self.errors: Dict[str, str] = {}

    def reload(self) -> List[Skill]:
        """重新发现所有 Provider，并整体重建注册表。"""
        previous_enabled = {
            name: bool(self.registry.find(name) and self.registry.find(name).enabled)
            for name in self.registry.list()
        }
        found: List[Tuple[int, Skill]] = []
        self.errors.clear()

        # 低优先级先入表，高优先级随后覆盖；这样 Registry 的 upsert 只需要比较数值。
        for provider in sorted(self.providers, key=lambda p: p.priority):
            try:
                skills = provider.discover()
            except Exception as exc:  # noqa: BLE001 - 单个来源坏了不能拖垮启动
                self.errors[provider.id] = f"{type(exc).__name__}: {exc}"
                continue
            for skill in skills:
                skill.source = provider.id
                skill.priority = provider.priority
                found.append((provider.priority, skill))

        self.registry.reset()
        for priority, skill in found:
            self.registry.upsert(skill, priority)

        # 目录重载不应该把用户上一轮已经打开的技能全部关掉。
        for name, was_enabled in previous_enabled.items():
            skill = self.registry.find(name)
            if (
                was_enabled
                and skill is not None
                and not self.registry.is_manual_disabled(name)
            ):
                skill.enabled = True

        return [
            skill
            for skill in (self.registry.find(name) for name in self.registry.list())
            if skill is not None
        ]

    def snapshot(self) -> List[Dict[str, Any]]:
        result: List[Dict[str, Any]] = []
        for provider in self.providers:
            info = provider.snapshot()
            info["error"] = self.errors.get(provider.id)
            result.append(info)
        return result


__all__ = ["SkillManager"]
