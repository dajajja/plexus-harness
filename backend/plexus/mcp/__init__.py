# -*- coding: utf-8 -*-
"""MCP 接入层：配置、常驻连接、LangChain 工具桥接与多 server 管理。"""

from .bridge import build_langchain_tools, mcp_tool_name
from .client import MCPConnection, MCPConnectionError, format_call_result
from .config import (
    MCPServerConfig,
    PERMISSIONS,
    TRANSPORTS,
    default_config_path,
    load_config,
    save_config,
)
from .manager import MCPManager, SOURCE_PREFIX

__all__ = [
    "MCPManager",
    "MCPServerConfig",
    "MCPConnection",
    "MCPConnectionError",
    "SOURCE_PREFIX",
    "TRANSPORTS",
    "PERMISSIONS",
    "default_config_path",
    "load_config",
    "save_config",
    "build_langchain_tools",
    "mcp_tool_name",
    "format_call_result",
]
