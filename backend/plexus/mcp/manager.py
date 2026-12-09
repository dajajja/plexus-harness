# -*- coding: utf-8 -*-
"""
manager.py —— MCP server 生命周期与工具登记

职责：
  - 读取 / 保存 mcp_servers.json；
  - 按配置建立、断开、重连常驻连接；
  - 把已连接 server 的工具同步进 ToolRegistry（断开时整组摘除）；
  - 提供状态快照给 API / 前端。

启动失败不阻塞主程序：单个 server 连不上只标记 error，其余继续。
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from langchain_core.tools import BaseTool

from ..tools.registry import ToolRegistry
from .bridge import build_langchain_tools
from .client import MCPConnection
from .config import (
    MCPServerConfig,
    default_config_path,
    load_config,
    save_config,
)

SOURCE_PREFIX = "mcp:"


class MCPManager:
    """多 MCP server 的连接池。"""

    def __init__(
        self,
        *,
        config_path: str | Path | None = None,
        registry: Optional[ToolRegistry] = None,
        on_change: Optional[Callable[[], None]] = None,
    ) -> None:
        self.config_path = Path(config_path) if config_path else default_config_path()
        # 注意：ToolRegistry 定义了 __len__，空表是 falsy，
        # 不能用 `registry or ToolRegistry()`，否则会丢掉外部传入的注册表。
        self.registry = registry if registry is not None else ToolRegistry()
        self.on_change = on_change
        self._configs: Dict[str, MCPServerConfig] = load_config(self.config_path)
        self._conns: Dict[str, MCPConnection] = {}
        self._lock: Optional[asyncio.Lock] = None

    # ---- 生命周期 ----
    async def start(self) -> None:
        self._lock = asyncio.Lock()
        for name in list(self._configs):
            cfg = self._configs[name]
            if cfg.enabled:
                await self.connect(name)

    async def stop(self) -> None:
        for name in list(self._conns):
            await self.disconnect(name)

    async def reload(self) -> None:
        """重读配置文件并重建全部连接（设置页保存后调用）。"""
        await self.stop()
        self._configs = load_config(self.config_path)
        await self.start()

    # ---- 连接管理 ----
    async def connect(self, name: str) -> Dict[str, Any]:
        cfg = self._configs.get(name)
        if cfg is None:
            raise KeyError(f"未配置的 MCP server: {name}")
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            old = self._conns.pop(name, None)
            if old:
                await old.stop()
            conn = MCPConnection(cfg)
            self._conns[name] = conn
            try:
                await conn.start()
            except Exception:  # noqa: BLE001 - 状态已记录在 conn.error
                pass
            self._sync_registry(name)
            return conn.snapshot()

    async def disconnect(self, name: str) -> Dict[str, Any]:
        conn = self._conns.pop(name, None)
        if conn:
            await conn.stop()
        self.registry.unregister_source(f"{SOURCE_PREFIX}{name}")
        return {"name": name, "status": "stopped", "error": ""}

    # ---- 配置 CRUD ----
    async def upsert(self, name: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """新增或更新一个 server；enabled=true 时立即连接。"""
        cfg = MCPServerConfig.from_dict(name, data)
        self._configs[name] = cfg
        save_config(self.config_path, self._configs)
        if cfg.enabled:
            return await self.connect(name)
        await self.disconnect(name)
        return self.snapshot_one(name)

    async def remove(self, name: str) -> bool:
        existed = name in self._configs or name in self._conns
        await self.disconnect(name)
        self._configs.pop(name, None)
        if existed:
            save_config(self.config_path, self._configs)
        return existed

    def get_config(self, name: str) -> Optional[MCPServerConfig]:
        return self._configs.get(name)

    # ---- 工具 ----
    def _sync_registry(self, name: str) -> None:
        source = f"{SOURCE_PREFIX}{name}"
        self.registry.unregister_source(source)
        conn = self._conns.get(name)
        if conn is not None and conn.status == "ready":
            permission = conn.config.permission
            for tool in build_langchain_tools(conn):
                self.registry.register(
                    tool,
                    source=source,
                    permission=permission,
                    meta={"server": name, "transport": conn.config.transport},
                )
        if self.on_change:
            self.on_change()

    def tools(self) -> List[BaseTool]:
        return self.registry.list()

    def permission_map(self) -> Dict[str, str]:
        return self.registry.permission_map()

    # ---- 状态 ----
    def snapshot_one(self, name: str) -> Dict[str, Any]:
        cfg = self._configs.get(name)
        if cfg is None:
            raise KeyError(f"未配置的 MCP server: {name}")
        conn = self._conns.get(name)
        if conn is None:
            return {
                "name": name,
                "transport": cfg.transport,
                "enabled": cfg.enabled,
                "permission": cfg.permission,
                "command": cfg.command,
                "args": list(cfg.args),
                "env": dict(cfg.env),
                "cwd": cfg.cwd,
                "url": cfg.url,
                "headers": dict(cfg.headers),
                "timeout": cfg.timeout,
                "status": "stopped" if not cfg.enabled else "idle",
                "error": "",
                "tools": [],
            }
        data = conn.snapshot()
        data.update({
            "command": cfg.command,
            "args": list(cfg.args),
            "env": dict(cfg.env),
            "cwd": cfg.cwd,
            "url": cfg.url,
            "headers": dict(cfg.headers),
            "timeout": cfg.timeout,
        })
        return data

    def snapshot(self) -> List[Dict[str, Any]]:
        return [self.snapshot_one(name) for name in sorted(self._configs)]

    def summary(self) -> Dict[str, Any]:
        servers = self.snapshot()
        return {
            "config_file": str(self.config_path),
            "servers": servers,
            "connected": sum(1 for s in servers if s["status"] == "ready"),
            "tool_count": len(self.registry),
        }


__all__ = ["MCPManager", "SOURCE_PREFIX"]
