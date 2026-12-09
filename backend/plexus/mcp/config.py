# -*- coding: utf-8 -*-
"""
config.py —— MCP server 配置

配置文件默认 backend/data/mcp_servers.json（已被 .gitignore 忽略），
格式兼容 Claude Desktop 的 mcpServers：

    {
      "mcpServers": {
        "filesystem": {
          "transport": "stdio",
          "command": "npx",
          "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:/work"],
          "env": {},
          "enabled": true,
          "permission": "read_only",
          "timeout": 60
        },
        "remote": {
          "transport": "streamable_http",
          "url": "http://127.0.0.1:3000/mcp",
          "headers": {"Authorization": "Bearer ..."}
        }
      }
    }

permission 决定工具所需的最低权限级别（read_only / workspace_write / full_access）。
默认 full_access：未显式降级前，只读/工作区写模式看不到 MCP 工具（fail-closed）。
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

TRANSPORTS = ("stdio", "sse", "streamable_http")
PERMISSIONS = ("read_only", "workspace_write", "full_access")


def default_config_path() -> Path:
    raw = (os.getenv("PLEXUS_MCP_CONFIG") or "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return Path(__file__).resolve().parents[2] / "data" / "mcp_servers.json"


@dataclass
class MCPServerConfig:
    name: str
    transport: str = "stdio"
    command: str = ""
    args: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)
    cwd: Optional[str] = None
    url: str = ""
    headers: Dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    permission: str = "full_access"
    timeout: float = 60.0

    def __post_init__(self) -> None:
        self.transport = (self.transport or "stdio").strip().lower()
        if self.transport not in TRANSPORTS:
            raise ValueError(f"不支持的 transport: {self.transport}（可选 {TRANSPORTS}）")
        self.permission = (self.permission or "full_access").strip().lower()
        if self.permission not in PERMISSIONS:
            raise ValueError(f"不支持的 permission: {self.permission}（可选 {PERMISSIONS}）")
        self.args = [str(a) for a in (self.args or [])]
        self.env = {str(k): str(v) for k, v in (self.env or {}).items()}
        self.headers = {str(k): str(v) for k, v in (self.headers or {}).items()}
        try:
            self.timeout = float(self.timeout)
        except (TypeError, ValueError):
            self.timeout = 60.0
        if self.transport == "stdio" and not self.command:
            raise ValueError(f"MCP server {self.name}: stdio 模式必须提供 command")
        if self.transport in ("sse", "streamable_http") and not self.url:
            raise ValueError(f"MCP server {self.name}: {self.transport} 模式必须提供 url")

    @classmethod
    def from_dict(cls, name: str, data: Dict[str, Any]) -> "MCPServerConfig":
        return cls(
            name=str(name),
            transport=str(data.get("transport") or "stdio"),
            command=str(data.get("command") or ""),
            args=list(data.get("args") or []),
            env=dict(data.get("env") or {}),
            cwd=(str(data["cwd"]) if data.get("cwd") else None),
            url=str(data.get("url") or ""),
            headers=dict(data.get("headers") or {}),
            enabled=bool(data.get("enabled", True)),
            permission=str(data.get("permission") or "full_access"),
            timeout=float(data.get("timeout") or 60),
        )

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        # 不落盘空字段，保持文件干净
        return {
            k: v for k, v in data.items()
            if v not in (None, "", [], {}) or k in ("name",)
        }


def load_config(path: str | Path | None = None) -> Dict[str, MCPServerConfig]:
    """读取配置；文件不存在或损坏时返回空表（不阻塞启动）。"""
    p = Path(path) if path else default_config_path()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    servers = raw.get("mcpServers", raw) if isinstance(raw, dict) else {}
    out: Dict[str, MCPServerConfig] = {}
    if not isinstance(servers, dict):
        return out
    for name, data in servers.items():
        if not isinstance(data, dict):
            continue
        try:
            out[str(name)] = MCPServerConfig.from_dict(str(name), data)
        except ValueError:
            # 单条配置坏了不影响其他 server
            continue
    return out


def save_config(path: str | Path | None, servers: Dict[str, MCPServerConfig]) -> Path:
    """原子写盘：先写临时文件再 replace，避免半截 JSON。"""
    p = Path(path) if path else default_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {"mcpServers": {name: cfg.to_dict() for name, cfg in servers.items()}}
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)
    return p


__all__ = [
    "MCPServerConfig",
    "TRANSPORTS",
    "PERMISSIONS",
    "default_config_path",
    "load_config",
    "save_config",
]
