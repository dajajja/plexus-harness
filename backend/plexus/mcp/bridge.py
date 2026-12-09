# -*- coding: utf-8 -*-
"""
bridge.py —— MCP tool -> LangChain BaseTool

模型只认 LangChain 工具，这里把 MCP 的 tool schema 原样转过去：
  - 名字加 `mcp__<server>__` 前缀，避免与内置工具重名；
  - 参数直接复用 MCP 的 inputSchema（JSON Schema），不再手写 pydantic；
  - 调用结果统一转成文本，图片/资源给出占位说明。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from langchain_core.tools import BaseTool, StructuredTool

from .client import MCPConnection

_UNSAFE = re.compile(r"[^A-Za-z0-9_]")
_EMPTY_SCHEMA: Dict[str, Any] = {"type": "object", "properties": {}}


def mcp_tool_name(server: str, tool: str) -> str:
    """稳定的工具全名：mcp__server__tool（非法字符替换为下划线）。"""
    return f"mcp__{_UNSAFE.sub('_', server)}__{_UNSAFE.sub('_', tool)}"


def _build_one(conn: MCPConnection, spec: Any) -> BaseTool:
    raw_name = str(getattr(spec, "name", "") or "")
    description = (getattr(spec, "description", None) or "").strip()
    schema = getattr(spec, "inputSchema", None) or _EMPTY_SCHEMA
    if not isinstance(schema, dict) or schema.get("type") != "object":
        schema = _EMPTY_SCHEMA

    async def _call(**kwargs: Any) -> str:
        return await conn.call_tool(raw_name, kwargs)

    return StructuredTool.from_function(
        coroutine=_call,
        name=mcp_tool_name(conn.name, raw_name),
        description=f"[MCP:{conn.name}] {description or raw_name}",
        args_schema=schema,
        infer_schema=False,
    )


def build_langchain_tools(conn: MCPConnection) -> List[BaseTool]:
    """把一个已连接 server 的工具全部包装成 LangChain 工具。"""
    return [_build_one(conn, spec) for spec in conn.tools]


__all__ = ["build_langchain_tools", "mcp_tool_name"]
