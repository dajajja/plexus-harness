# -*- coding: utf-8 -*-
"""P4 能力包：插件化技能注册表 + 能力门默认关。"""

from .registry import SkillRegistry
from .skill import Skill

__all__ = ["Skill", "SkillRegistry"]
