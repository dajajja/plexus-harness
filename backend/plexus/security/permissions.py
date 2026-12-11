# -*- coding: utf-8 -*-
"""
permissions.py —— 权限分级 + 动作判定

对标前端权限下拉（Read Only / Workspace Write / Full access）：
  READ_ONLY      —— 只读：可检索/读文件/计算，禁止写
  WORKSPACE_WRITE—— 工作区写：允许在沙箱内读写文件
  FULL_ACCESS    —— 完全访问：放行网络、命令等高风险动作

PermissionManager 维护 工具名 -> 所需最低级别 的规则表，
can(tool, level) 判断当前权限级别能否执行该工具。

未登记工具按 FULL_ACCESS 处理（fail-closed）：新增工具必须先在这里登记，
否则只读 / 工作区写权限不会自动放行它。
"""
from __future__ import annotations
from enum import Enum
from typing import Dict, Iterable, List


class PermissionLevel(str, Enum):
    READ_ONLY = "read_only"
    WORKSPACE_WRITE = "workspace_write"
    FULL_ACCESS = "full_access"


# 级别次序（用于比较）：read < write < full
_LEVEL_ORDER = {
    PermissionLevel.READ_ONLY: 0,
    PermissionLevel.WORKSPACE_WRITE: 1,
    PermissionLevel.FULL_ACCESS: 2,
}


class PermissionManager:
    """工具权限判定器。"""

    def __init__(self, default_level: PermissionLevel = PermissionLevel.FULL_ACCESS) -> None:
        self._required: Dict[str, PermissionLevel] = {}
        # 未登记工具的默认级别。默认 FULL_ACCESS 是安全默认：
        # 宁可让新工具在只读模式下不可用，也不要让它悄悄绕过权限。
        self.default_level = default_level

    # ---- 配置 ----
    def require(self, tool_name: str, level: PermissionLevel) -> None:
        """声明某工具需要的最低权限级别。"""
        self._required[tool_name] = level

    def is_registered(self, tool_name: str) -> bool:
        return tool_name in self._required

    @property
    def registered_tools(self) -> List[str]:
        return sorted(self._required)

    # ---- 判定 ----
    def required_level(self, tool_name: str) -> PermissionLevel:
        return self._required.get(tool_name, self.default_level)

    def can(self, tool_name: str, level: PermissionLevel) -> bool:
        """当前 level 能否执行 tool_name。"""
        need = self.required_level(tool_name)
        return _LEVEL_ORDER[need] <= _LEVEL_ORDER[level]

    def describe(self, tool_name: str) -> str:
        return f"{tool_name} 需要 {self.required_level(tool_name).value}"


def preset_permissions() -> PermissionManager:
    """内置工具的预设权限表。"""
    pm = PermissionManager(default_level=PermissionLevel.FULL_ACCESS)
    # 只读：默认即可
    for t in (
        "read_file", "list_dir", "add", "multiply", "web_fetch",
        "recall_context", "load_skill",
    ):
        pm.require(t, PermissionLevel.READ_ONLY)
    # 工作区写：需要写权限
    pm.require("write_file", PermissionLevel.WORKSPACE_WRITE)
    # 完全访问：命令执行等高危
    pm.require("run_shell", PermissionLevel.FULL_ACCESS)
    # 子 Agent 委派：会再起一个完整主循环（含工具调用），只在完全访问下开放
    pm.require("delegate_task", PermissionLevel.FULL_ACCESS)
    return pm


# 前端下拉文案 <-> 枚举。只在这里维护一份，server 不再另建别名表。
_LABELS = {
    PermissionLevel.READ_ONLY: "Read Only",
    PermissionLevel.WORKSPACE_WRITE: "Workspace Write",
    PermissionLevel.FULL_ACCESS: "Full access",
}
_ALIASES = {
    "read only": PermissionLevel.READ_ONLY,
    "read_only": PermissionLevel.READ_ONLY,
    "readonly": PermissionLevel.READ_ONLY,
    "workspace write": PermissionLevel.WORKSPACE_WRITE,
    "workspace_write": PermissionLevel.WORKSPACE_WRITE,
    "workspacewrite": PermissionLevel.WORKSPACE_WRITE,
    "full access": PermissionLevel.FULL_ACCESS,
    "full_access": PermissionLevel.FULL_ACCESS,
    "fullaccess": PermissionLevel.FULL_ACCESS,
}


def permission_level_from_label(
    label: str | None,
    default: PermissionLevel = PermissionLevel.WORKSPACE_WRITE,
) -> PermissionLevel:
    """把前端/环境变量里的权限文案解析成枚举；未知值回落到 default。"""
    key = (label or "").strip().lower()
    return _ALIASES.get(key, default)


def permission_label(level: PermissionLevel) -> str:
    """把权限枚举转回前端使用的标准文案。"""
    return _LABELS[level]


def filter_tools(all_tools: Iterable, level: PermissionLevel,
                 pm: PermissionManager | None = None) -> List:
    """按权限级别过滤工具。未登记工具由 PermissionManager 的默认级别决定。"""
    manager = pm or preset_permissions()
    return [tool for tool in all_tools if manager.can(tool.name, level)]
