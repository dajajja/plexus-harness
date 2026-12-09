# -*- coding: utf-8 -*-
"""P4 能力包：插件化技能注册表 + 目录加载 + 能力门默认关。"""

from .loader import (
    SOURCE_DIR,
    default_skills_dir,
    load_skills_from_dir,
    parse_skill_file,
)
from .registry import SkillRegistry
from .skill import Skill

__all__ = [
    "Skill",
    "SkillRegistry",
    "SOURCE_DIR",
    "default_skills_dir",
    "load_skills_from_dir",
    "parse_skill_file",
]
