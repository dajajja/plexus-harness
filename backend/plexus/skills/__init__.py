# -*- coding: utf-8 -*-
"""技能层：Provider 发现 → Registry 注册/去重/优先级 → Consumer 按需加载。"""

from .consumer import SkillConsumer
from .loader import (
    SOURCE_DIR,
    default_skills_dir,
    load_skills_from_dir,
    parse_skill_file,
)
from .manager import SkillManager
from .provider import (
    BuiltinSkillProvider,
    DirectorySkillProvider,
    HttpSkillProvider,
    SkillProvider,
    default_providers,
)
from .registry import SkillRegistry
from .skill import Skill

__all__ = [
    "Skill",
    "SkillRegistry",
    "SkillProvider",
    "BuiltinSkillProvider",
    "DirectorySkillProvider",
    "HttpSkillProvider",
    "SkillManager",
    "SkillConsumer",
    "default_providers",
    "SOURCE_DIR",
    "default_skills_dir",
    "load_skills_from_dir",
    "parse_skill_file",
]
