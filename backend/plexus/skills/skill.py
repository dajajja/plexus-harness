# -*- coding: utf-8 -*-
"""
skill.py —— 能力包（Skill）数据模型

一个 Skill = 一段可复用的"能力描述 + 指令 + 工具清单 + 依赖"，
注册进 SkillRegistry 后可按需加载。体现"一切皆插件、能力门默认关"。
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class Skill:
    """一个可插拔的能力包。

    - name        : 能力名（唯一）
    - description : 何时使用的能力描述
    - instructions: 加载后注入上下文的执行指令
    - tools       : 该能力依赖的内置工具名
    - deps        : 依赖的其他能力名
    - enabled     : 能力门，默认 False（安全默认关，需显式 enable）
    - source      : 来源（builtin = 代码内置；dir = 技能目录；remote = 远程清单）
    - priority    : 同名技能的优先级，由 SkillProvider 决定，数值越大越优先
    """
    name: str
    description: str
    instructions: str = ""
    tools: List[str] = field(default_factory=list)
    deps: List[str] = field(default_factory=list)
    enabled: bool = False
    source: str = "builtin"
    priority: int = 0

    def __repr__(self) -> str:
        gate = "ON " if self.enabled else "OFF"
        return f"<Skill {self.name} [{gate}] {self.source}>"
