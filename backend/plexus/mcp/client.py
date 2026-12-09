# -*- coding: utf-8 -*-
"""
client.py —— 单个 MCP server 的常驻连接

为什么不是"每次调用都 with 一遍"：
  stdio server 每次拉起进程要几百毫秒到几秒（npx 更久），工具循环里会被放大。
为什么不是"把 ClientSession 存成字段、随便哪个协程都能调"：
  MCP SDK 基于 anyio，session 的 cancel scope 必须在创建它的任务里退出，
  跨任务调用会报 "Attempted to exit cancel scope in a different task"。

做法：一个 server 一个后台任务，任务内用 AsyncExitStack 持有 transport + session；
外部调用只往队列里投 (tool, args, future)，由后台任务在同一个上下文里执行。
这样连接常驻、跨任务安全、断线时也能把等待中的 future 全部失败掉。
"""
from __future__ import annotations

import asyncio
import json
from contextlib import AsyncExitStack
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

from .config import MCPServerConfig


class MCPConnectionError(RuntimeError):
    """连接失败 / 未就绪 / 调用超时。"""


def _format_content(item: Any) -> str:
    """把 MCP 的 content block 转成模型可读文本。"""
    kind = type(item).__name__
    if kind == "TextContent":
        return str(getattr(item, "text", ""))
    if kind == "ImageContent":
        data = getattr(item, "data", "") or ""
        return f"[图片 {getattr(item, 'mimeType', 'image')}，{len(data)} 字符 base64]"
    if kind == "AudioContent":
        data = getattr(item, "data", "") or ""
        return f"[音频 {getattr(item, 'mimeType', 'audio')}，{len(data)} 字符 base64]"
    if kind == "EmbeddedResource":
        resource = getattr(item, "resource", None)
        text = getattr(resource, "text", None)
        if text:
            return str(text)
        uri = getattr(resource, "uri", "")
        return f"[资源 {uri}]"
    if kind == "ResourceLink":
        return f"[资源链接 {getattr(item, 'uri', '')}]"
    return str(item)


def format_call_result(result: Any) -> str:
    """CallToolResult -> 文本（结构化结果附在末尾）。"""
    parts: List[str] = []
    for item in (getattr(result, "content", None) or []):
        text = _format_content(item)
        if text:
            parts.append(text)
    structured = getattr(result, "structuredContent", None)
    # content 已有可读文本时不再重复输出结构化副本（FastMCP 两者都有）
    if structured and not parts:
        try:
            parts.append(json.dumps(structured, ensure_ascii=False, indent=2))
        except (TypeError, ValueError):
            parts.append(str(structured))
    text = "\n".join(parts).strip()
    if getattr(result, "isError", False):
        return f"[MCP 工具报错] {text or '(无输出)'}"
    return text or "(MCP 工具没有返回内容)"


class MCPConnection:
    """一个 MCP server 的连接与调用代理。"""

    def __init__(self, config: MCPServerConfig) -> None:
        self.config = config
        self.status: str = "idle"          # idle / starting / ready / error / stopped
        self.error: str = ""
        self.tools: List[Any] = []         # mcp.types.Tool
        self._task: Optional[asyncio.Task] = None
        self._ready: Optional[asyncio.Event] = None
        self._queue: Optional[asyncio.Queue] = None

    @property
    def name(self) -> str:
        return self.config.name

    # ---- 生命周期 ----
    async def start(self, timeout: float = 30.0) -> None:
        if self.status == "ready":
            return
        if self._task and not self._task.done():
            return
        self.status = "starting"
        self.error = ""
        self._ready = asyncio.Event()
        self._queue = asyncio.Queue()
        self._task = asyncio.create_task(self._run(), name=f"mcp-{self.name}")
        try:
            await asyncio.wait_for(self._ready.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            self.status = "error"
            self.error = f"连接超时（{timeout:.0f}s）"
            await self.stop()
            raise MCPConnectionError(f"MCP server {self.name} 连接超时")
        if self.status != "ready":
            raise MCPConnectionError(
                f"MCP server {self.name} 连接失败: {self.error or '未知错误'}"
            )

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self.status = "stopped"
        self.tools = []

    # ---- 后台任务 ----
    async def _run(self) -> None:
        assert self._ready is not None and self._queue is not None
        try:
            async with AsyncExitStack() as stack:
                read, write = await self._open_transport(stack)
                from mcp.client.session import ClientSession

                session = await stack.enter_async_context(ClientSession(
                    read, write,
                    read_timeout_seconds=timedelta(seconds=max(30.0, self.config.timeout)),
                ))
                await session.initialize()
                listed = await session.list_tools()
                self.tools = list(getattr(listed, "tools", None) or [])
                self.status = "ready"
                self._ready.set()

                while True:
                    item = await self._queue.get()
                    if item is None:
                        break
                    tool_name, arguments, fut = item
                    if fut.done():
                        continue
                    try:
                        result = await session.call_tool(tool_name, arguments)
                        fut.set_result(format_call_result(result))
                    except Exception as exc:  # noqa: BLE001 - 单次调用失败回传给模型
                        fut.set_exception(exc)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - 启动失败要记录下来，不能吞
            self.error = f"{type(exc).__name__}: {exc}"
            self.status = "error"
            self._ready.set()
        finally:
            if self.status != "error":
                self.status = "stopped"
            self._fail_pending()

    async def _open_transport(self, stack: AsyncExitStack) -> Tuple[Any, Any]:
        cfg = self.config
        if cfg.transport == "stdio":
            from mcp.client.stdio import StdioServerParameters, stdio_client

            params = StdioServerParameters(
                command=cfg.command,
                args=cfg.args,
                env=cfg.env or None,
                cwd=cfg.cwd,
            )
            return await stack.enter_async_context(stdio_client(params))
        if cfg.transport == "sse":
            from mcp.client.sse import sse_client

            return await stack.enter_async_context(
                sse_client(cfg.url, headers=cfg.headers or None)
            )
        if cfg.transport == "streamable_http":
            from mcp.client.streamable_http import streamablehttp_client

            result = await stack.enter_async_context(
                streamablehttp_client(cfg.url, headers=cfg.headers or None)
            )
            # 返回 (read, write, get_session_id)
            return result[0], result[1]
        raise MCPConnectionError(f"不支持的 transport: {cfg.transport}")

    def _fail_pending(self) -> None:
        if not self._queue:
            return
        while not self._queue.empty():
            item = self._queue.get_nowait()
            if not item:
                continue
            fut = item[2]
            if not fut.done():
                fut.set_exception(MCPConnectionError(
                    f"MCP server {self.name} 已断开: {self.error or self.status}"
                ))

    # ---- 调用 ----
    async def call_tool(
        self,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        *,
        timeout: Optional[float] = None,
    ) -> str:
        if self.status != "ready" or not self._queue:
            raise MCPConnectionError(
                f"MCP server {self.name} 未连接（{self.status}: {self.error or '-'}）"
            )
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        await self._queue.put((tool_name, arguments or {}, fut))
        wait = self.config.timeout if timeout is None else timeout
        try:
            return await asyncio.wait_for(fut, timeout=wait)
        except asyncio.TimeoutError:
            raise MCPConnectionError(
                f"MCP 工具 {tool_name} 调用超时（{wait:.0f}s）"
            ) from None

    # ---- 状态 ----
    def snapshot(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "transport": self.config.transport,
            "enabled": self.config.enabled,
            "permission": self.config.permission,
            "status": self.status,
            "error": self.error,
            "tools": [
                {
                    "name": t.name,
                    "description": (t.description or "").strip(),
                    "input_schema": t.inputSchema,
                }
                for t in self.tools
            ],
        }


__all__ = ["MCPConnection", "MCPConnectionError", "format_call_result"]
