# -*- coding: utf-8 -*-
"""
messages.py —— 模型层的消息抽象

内部统一使用自研的 ChatMessage（与供应商无关），
发送给 LLM 时通过 to_lc() 转成 LangChain 的消息对象；
收到回复用 lc_to_message() 转回 ChatMessage。

这样模型层"内部自研、出口经 LangChain"，便于多供应商切换。
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, List, Optional

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)


@dataclass
class ChatMessage:
    """一条内部消息。

    - role          : system / user / assistant / tool
    - content       : 文本内容；user 消息可为多模态数组 [{type:text},{type:image_url}]
    - tool_calls    : assistant 请求调用的工具列表 [{name,args,id}]
    - tool_call_id  : tool 消息回填时对应的调用 id
    """
    role: str
    content: Any = ""
    tool_calls: List[dict] = field(default_factory=list)
    tool_call_id: Optional[str] = None

    # ---- 转成 LangChain 消息（发往 LLM 前）----
    def to_lc(self) -> Any:
        if self.role == "system":
            return SystemMessage(content=self.content if isinstance(self.content, str) else str(self.content))
        if self.role == "user":
            # 多模态数组原样传，OpenAI 兼容协议认 [{type:text},{type:image_url}]
            return HumanMessage(content=self.content)
        if self.role == "assistant":
            return AIMessage(
                content=self.content if isinstance(self.content, str) else str(self.content),
                tool_calls=self.tool_calls,  # 始终传列表（空列表合法）
            )
        if self.role == "tool":
            return ToolMessage(
                content=self.content if isinstance(self.content, str) else str(self.content),
                tool_call_id=self.tool_call_id or "",
            )
        raise ValueError(f"未知 role: {self.role}")

    def __repr__(self) -> str:  # 便于日志
        preview = self.content if isinstance(self.content, str) else f"[multimodal {len(self.content)} parts]"
        return f"<ChatMessage {self.role}: {preview[:60]}>"


def lc_to_message(lc: Any) -> ChatMessage:
    """把 LangChain 返回的消息转回内部 ChatMessage。"""
    if isinstance(lc, SystemMessage):
        return ChatMessage(role="system", content=str(lc.content))
    if isinstance(lc, HumanMessage):
        # 多模态 content（list）原样保留，别 str() 压扁，否则图片丢失
        content = lc.content if isinstance(lc.content, list) else str(lc.content)
        return ChatMessage(role="user", content=content)
    if isinstance(lc, AIMessage):
        return ChatMessage(
            role="assistant",
            content=str(lc.content or ""),
            tool_calls=[dict(tc) for tc in (lc.tool_calls or [])],
        )
    if isinstance(lc, ToolMessage):
        return ChatMessage(
            role="tool",
            content=str(lc.content),
            tool_call_id=lc.tool_call_id,
        )
    # 兜底：其他类型按原内容转换
    return ChatMessage(role="assistant", content=str(getattr(lc, "content", lc)))
