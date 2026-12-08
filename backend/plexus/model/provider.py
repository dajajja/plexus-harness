
"""
provider.py —— 模型插件（基于 LangChain BaseChatModel）

职责：
  - 统一多模型接入（OpenAI 兼容 / DeepSeek / Ollama 都能 接）
  - 提供 chat / stream 接口，内部做 ChatMessage <-> LangChain 消息转换
  - 暴露 model_capabilities()，供主循环判断是否支持工具调用
  - 继承 kernel.Plugin，注册进微内核（体现"一切皆插件"）
"""
from __future__ import annotations
import os
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable, List, Optional

from langchain_core.language_models.chat_models import BaseChatModel

from ..kernel import Plugin, PluginContext
from .messages import ChatMessage, lc_to_message


@dataclass
class ChatResult:
    """一次 chat 调用的结果。"""
    message: ChatMessage
    usage: dict = field(default_factory=dict)   # token 用量（供应商可能没有）


def _chunk_text(content: Any) -> str:
    """从流式 chunk 的 content 里取纯文本（兼容 str / 多模态 block 数组）。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for p in content:
            if isinstance(p, str):
                parts.append(p)
            elif isinstance(p, dict):
                if p.get("type") in ("text", "text_delta") and isinstance(p.get("text"), str):
                    parts.append(p["text"])
        return "".join(parts)
    return ""


class ModelProvider(Plugin):
    """模型插件的抽象契约。子类实现 chat()，可选实现 stream()。"""
    name: str = "model_provider"
    supports_tool_calling: bool = True
    context_window: int = 8192

    def model_capabilities(self) -> dict:
        # 注意不要叫 capabilities：Plugin.capabilities 是内核能力门用的列表属性。
        return {
            "supports_tool_calling": self.supports_tool_calling,
            "context_window": self.context_window,
        }

    async def chat(self, messages: List[ChatMessage],
                   tools: Optional[List[Any]] = None, **kw: Any) -> ChatResult:
        raise NotImplementedError


class LangChainModel(ModelProvider):
    """基于任意 LangChain BaseChatModel 的通用模型插件。"""
    name: str = "langchain_model"

    def __init__(self, llm: BaseChatModel) -> None:
        self.llm = llm
        # 流式 token 的接收端：由 server 在每次 /api/run 时注入。
        # 为 None 时 chat() 走原来的非流式 ainvoke。
        self.token_sink: Optional[Callable[[str], Awaitable[None]]] = None
        # 部分 Fake/自定义模型不暴露该属性，用 getattr 容错（默认支持工具调用）
        self.supports_tool_calling = bool(getattr(llm, "supports_tool_calling", True))
        if hasattr(llm, "context_window"):
            self.context_window = llm.context_window

    async def start(self, ctx: PluginContext) -> None:
        ctx.log(f"模型插件已启用: {self.llm.__class__.__name__}")

    async def chat(self, messages: List[ChatMessage],
                   tools: Optional[List[Any]] = None, **kw: Any) -> ChatResult:
        # 主循环默认走流式：首 token 立刻推给前端，而不是等整段生成完。
        # PLEXUS_STREAM=0 可退回非流式（排查供应商流式兼容问题时用）。
        if (
            self.token_sink is not None
            and os.getenv("PLEXUS_STREAM", "1") != "0"
            and hasattr(self.llm, "astream")
        ):
            try:
                return await self.stream_chat(messages, tools=tools, **kw)
            except NotImplementedError:
                # 该 BaseChatModel 不支持 astream：退回非流式
                pass
        lc_msgs = [m.to_lc() for m in messages]          # 1) 内部消息 -> LangChain
        llm = self.llm.bind_tools(tools) if tools else self.llm  # 2) 绑定工具 schema
        resp = await llm.ainvoke(lc_msgs)                # 3) 调用
        return ChatResult(message=lc_to_message(resp),    # 4) 转回内部消息
                          usage=dict(getattr(resp, "usage_metadata", {}) or {}))

    async def stream_chat(self, messages: List[ChatMessage],
                          tools: Optional[List[Any]] = None, **kw: Any) -> ChatResult:
        """流式调用并聚合：文本增量边推给 token_sink，最终仍返回完整 ChatResult。

        工具调用的分片由 AIMessageChunk.__add__ 聚合（name/args/id 会拼回完整
        tool_calls），因此主循环拿到的仍是和 chat() 一样的消息结构。
        """
        lc_msgs = [m.to_lc() for m in messages]
        llm = self.llm.bind_tools(tools) if tools else self.llm
        agg = None
        usage: dict = {}
        async for chunk in llm.astream(lc_msgs):
            agg = chunk if agg is None else agg + chunk
            um = getattr(chunk, "usage_metadata", None)
            if um:
                usage = dict(um)
            else:
                rm = getattr(chunk, "response_metadata", None) or {}
                token_usage = rm.get("token_usage") if isinstance(rm, dict) else None
                if isinstance(token_usage, dict) and token_usage:
                    usage = dict(token_usage)
            text = _chunk_text(getattr(chunk, "content", ""))
            if text and self.token_sink is not None:
                await self.token_sink(text)
        if agg is None:
            return ChatResult(message=ChatMessage(role="assistant", content=""), usage=usage)
        return ChatResult(message=lc_to_message(agg), usage=usage)

    async def stream(self, messages: List[ChatMessage],
                     tools: Optional[List[Any]] = None, **kw: Any) -> AsyncIterator[str]:
        lc_msgs = [m.to_lc() for m in messages]
        llm = self.llm.bind_tools(tools) if tools else self.llm
        async for chunk in llm.astream(lc_msgs):
            if chunk.content:
                yield chunk.content
