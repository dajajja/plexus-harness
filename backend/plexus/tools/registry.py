# -*- coding: utf-8 -*-
"""
registry.py —— 动态工具注册表（ToolRegistry）

内置工具是按会话工作目录现造的（文件工具要绑定 cwd），不适合常驻注册；
但 MCP 工具、插件工具是运行时动态出现/消失的，必须有一个统一的登记处：
  - 按来源（source）批量注册 / 注销，MCP server 断开时整组摘除；
  - 记录每个工具所需的权限级别，交给 PermissionManager 统一判定；
  - 提供状态快照，供 /api/mcp/tools 与前端展示。

依赖方向：本模块只依赖 langchain_core，不依赖 security / runtime，避免循环引用。
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from langchain_core.tools import BaseTool


class ToolRegistry:
    """运行时可增删的工具登记表。"""

    def __init__(self) -> None:
        self._tools: Dict[str, BaseTool] = {}
        self._meta: Dict[str, Dict[str, Any]] = {}

    # ---- 注册 / 注销 ----
    def register(
        self,
        tool: BaseTool,
        *,
        source: str = "builtin",
        permission: str = "full_access",
        replace: bool = True,
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        name = tool.name
        if name in self._tools and not replace:
            raise ValueError(f"工具已注册: {name}")
        self._tools[name] = tool
        info: Dict[str, Any] = {
            "source": source,
            "permission": permission,
            "description": (tool.description or "").strip().splitlines()[0][:160]
            if tool.description
            else "",
        }
        if meta:
            info.update(meta)
        self._meta[name] = info

    def unregister(self, name: str) -> bool:
        self._meta.pop(name, None)
        return self._tools.pop(name, None) is not None

    def unregister_source(self, source: str) -> int:
        """摘除某个来源的全部工具（MCP server 断开时用），返回移除数量。"""
        names = [n for n, m in self._meta.items() if m.get("source") == source]
        for n in names:
            self.unregister(n)
        return len(names)

    # ---- 查询 ----
    def get(self, name: str) -> Optional[BaseTool]:
        return self._tools.get(name)

    def list(self, source: Optional[str] = None) -> List[BaseTool]:
        if source is None:
            return list(self._tools.values())
        return [
            t for n, t in self._tools.items()
            if self._meta.get(n, {}).get("source") == source
        ]

    def names(self) -> List[str]:
        return sorted(self._tools)

    def permission_map(self) -> Dict[str, str]:
        """工具名 -> 所需权限级别（字符串，由 Runtime 转成 PermissionLevel）。"""
        return {n: str(m.get("permission") or "full_access") for n, m in self._meta.items()}

    def snapshot(self) -> List[Dict[str, Any]]:
        return [
            {"name": n, **self._meta.get(n, {})}
            for n in sorted(self._tools)
        ]

    def clear(self) -> None:
        self._tools.clear()
        self._meta.clear()

    def __len__(self) -> int:
        return len(self._tools)

    def __contains__(self, name: object) -> bool:
        return name in self._tools


__all__ = ["ToolRegistry"]
