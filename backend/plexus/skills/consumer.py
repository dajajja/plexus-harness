# -*- coding: utf-8 -*-
"""consumer.py —— 技能消费方（SkillConsumer）

对应 DeepSeek Harness 三层拆分中的第三层：
  - 向模型展示"技能目录"（只给 name + description，控制提示词长度）；
  - 提供 load_skill 工具，由 Agent/LLM 选择技能后加载完整指令；
  - 模型拿到指令后再调用普通工具执行工作流。

这样技能正文不会每轮全量塞进系统提示词，只有真正被选中的技能才展开。
"""
from __future__ import annotations

from typing import Any, Dict, List

from langchain_core.tools import BaseTool, tool

from .registry import SkillRegistry


class SkillConsumer:
    def __init__(self, registry: SkillRegistry) -> None:
        self.registry = registry

    def catalog(self) -> List[Dict[str, Any]]:
        """已启用技能的目录（不含正文）。"""
        result: List[Dict[str, Any]] = []
        for name in self.registry.list():
            skill = self.registry.find(name)
            if skill is None or not skill.enabled:
                continue
            result.append({
                "name": skill.name,
                "description": skill.description,
                "tools": list(skill.tools),
                "deps": list(skill.deps),
            })
        return result

    def render_catalog(self) -> List[str]:
        """渲染成系统提示词里的短目录行。"""
        return [
            f"- {item['name']}: {item['description']}"
            for item in self.catalog()
        ]

    def make_load_tool(self) -> BaseTool:
        """构造 load_skill 工具；绑定当前 Registry，加载时仍走能力门。"""
        registry = self.registry

        @tool
        def load_skill(name: str) -> str:
            """Load the full instructions of an enabled skill by name. Call this
            before following a skill from the catalog (加载技能完整指令)."""
            try:
                skill = registry.load(name)
            except KeyError:
                available = ", ".join(
                    item["name"] for item in self.catalog()
                ) or "（无）"
                return f"技能不存在：{name}。当前可用技能：{available}"
            except PermissionError:
                available = ", ".join(
                    item["name"] for item in self.catalog()
                ) or "（无）"
                return f"技能 {name} 未启用，无法加载。当前可用技能：{available}"

            parts = [
                f"技能：{skill.name}",
                f"说明：{skill.description}",
            ]
            if skill.tools:
                parts.append("依赖工具：" + ", ".join(skill.tools))
            if skill.deps:
                parts.append("依赖技能：" + ", ".join(skill.deps))
            parts.append("指令：")
            parts.append(skill.instructions or "（该技能没有额外指令，按说明执行。）")
            parts.append("请按以上指令执行，不要再次加载同一技能。")
            return "\n".join(parts)

        return load_skill


__all__ = ["SkillConsumer"]
