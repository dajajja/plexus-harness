# -*- coding: utf-8 -*-
"""
manager.py —— 上下文管理器（ContextManager）

两个职责：
  1. 窗口管理：给定 token 预算，保留 system + 最近的对话，超窗的历史裁剪掉；
  2. 长对话外置：被裁掉的旧消息可滚动到 Storage 持久化，上下文只留引用/摘要，
     需要时按 key 召回（实现"无限记忆"）。

核心原则：优先保留 system 指令和最近消息，牺牲最早的历史。
"""
from __future__ import annotations
from typing import Any, List, Optional, Tuple

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from ..model.messages import ChatMessage, lc_to_message
from ..storage import Storage
from .tokenizer import estimate_messages_tokens, estimate_tokens


class ContextManager:
    """上下文窗口裁剪 + 外置召回。"""

    def __init__(self, max_tokens: int = 8000,
                 storage: Optional[Storage] = None) -> None:
        self.max_tokens = max_tokens
        self.storage = storage          # 外置落点（可为 None，则只裁剪不持久化）

    # ---- 窗口裁剪 ----
    def prepare_lc(self, messages: List[Any],
                   max_tokens: Optional[int] = None) -> List[Any]:
        """按 token 预算裁剪 LangChain 消息（主循环用）。

        与 prepare() 的区别：
          - 输入/输出都是 LangChain 消息，保留 tool_calls / tool_call_id；
          - **保护工具配对**：带 tool_calls 的 AIMessage 与其 ToolMessage 视为一个整体，
            要么一起保留，要么一起裁掉，绝不留下孤立 ToolMessage（OpenAI 协议会 400）。
          - 从最新往最旧按「整块」累积，超出预算就停止（牺牲最早的历史）。
        """
        kept, _ = self.split_lc(messages, max_tokens=max_tokens)
        return kept

    def split_lc(self, messages: List[Any],
                 max_tokens: Optional[int] = None) -> Tuple[List[Any], List[Any]]:
        """按 token 预算裁剪，并返回 (保留, 被裁掉) 两部分。

        被裁掉的部分按时间顺序返回，供调用方外置归档；工具配对规则与
        prepare_lc 完全一致。
        """
        budget = max_tokens or self.max_tokens
        if estimate_messages_tokens(messages) <= budget:
            return list(messages), []

        system_msgs = [m for m in messages if isinstance(m, SystemMessage)]
        rest = [m for m in messages if not isinstance(m, SystemMessage)]

        # 先把消息切成「块」：AI(tool_calls) + 紧随其后的 ToolMessage 是一块；
        # 其余消息各自一块。从后往前切，保证工具配对不被拆开。
        units: List[List[Any]] = []
        i = len(rest) - 1
        while i >= 0:
            msg = rest[i]
            if isinstance(msg, ToolMessage):
                # 往前找触发这次工具调用的 AIMessage
                j = i - 1
                while j >= 0 and not (
                    isinstance(rest[j], AIMessage) and getattr(rest[j], "tool_calls", None)
                ):
                    j -= 1
                if j >= 0:
                    units.append(rest[j:i + 1])
                    i = j - 1
                else:
                    # 孤立 ToolMessage：直接丢弃（无法配对的工具结果没有意义）
                    i -= 1
                continue
            units.append([msg])
            i -= 1

        kept_units_rev: List[List[Any]] = []
        cur = estimate_messages_tokens(system_msgs)
        for unit in units:                       # units 是「从新到旧」
            cost = estimate_messages_tokens(unit)
            if cur + cost <= budget:
                kept_units_rev.append(unit)
                cur += cost
            else:
                break

        kept_units = list(reversed(kept_units_rev))
        # units[cut:] 是更早的、整块被裁掉的历史；kept_units.pop(0) 丢掉的是
        # 为了“窗口以 Human 开头”而额外裁掉的较旧块。两者合并成时间顺序。
        dropped_units = list(reversed(units[len(kept_units_rev):]))
        # 窗口开头尽量落在 HumanMessage 上，避免一上来就是 AI/Tool 消息。
        # 注意按「整块」丢，不能只丢一条，否则会把 AI(tool_calls) 和 ToolMessage 拆散。
        while kept_units and not isinstance(kept_units[0][0], HumanMessage):
            dropped_units.append(kept_units.pop(0))
        kept = [m for unit in kept_units for m in unit]
        dropped = [m for unit in dropped_units for m in unit]
        return system_msgs + kept, dropped

    def prepare(self, messages: List[ChatMessage],
                max_tokens: Optional[int] = None) -> Tuple[List[ChatMessage], List[ChatMessage]]:
        """把消息裁成符合预算的两段。

        返回 (kept, external)：
          kept    —— 保留给模型的窗口内消息（system 前缀 + 最近）
          external—— 被裁出的历史消息（供外置/召回）
        """
        budget = max_tokens or self.max_tokens
        if estimate_tokens("".join(m.content for m in messages)) <= budget:
            return list(messages), []     # 未超窗，全部保留

        system_msgs = [m for m in messages if m.role == "system"]
        rest = [m for m in messages if m.role != "system"]

        kept: List[ChatMessage] = []
        external: List[ChatMessage] = []
        cur = sum(estimate_tokens(m.content) for m in system_msgs)

        # 从最新往最旧累积，直到预算耗尽
        for m in reversed(rest):
            t = estimate_tokens(m.content)
            if cur + t <= budget:
                kept.append(m)
                cur += t
            else:
                external.append(m)
        kept.reverse()                     # 恢复时间顺序
        return system_msgs + kept, external

    # ---- 长对话外置 / 召回 ----
    async def externalize(self, messages: List[ChatMessage], key: str) -> str:
        """把消息外置到 Storage，返回一个占位引用文本。"""
        if self.storage is None:
            return f"[已裁去 {len(messages)} 条历史消息，未配置外部存储]"
        payload = [
            {
                "role": m.role,
                "content": m.content,
                "tool_calls": m.tool_calls,
                "tool_call_id": m.tool_call_id,
            }
            for m in messages
        ]
        await self.storage.set(f"ctx:{key}", payload)
        return f"[历史已归档到 ctx:{key}，共 {len(messages)} 条]"

    async def externalize_lc(self, messages: List[Any], key: str) -> str:
        """把 LangChain 消息外置到 Storage（主循环用）。"""
        return await self.externalize([lc_to_message(m) for m in messages], key)

    async def recall(self, key: str) -> List[ChatMessage]:
        """按 key 从外部存储召回历史消息。"""
        if self.storage is None:
            return []
        payload = await self.storage.get(f"ctx:{key}") or []
        return [
            ChatMessage(
                role=p.get("role", "user"),
                content=p.get("content", ""),
                tool_calls=list(p.get("tool_calls") or []),
                tool_call_id=p.get("tool_call_id"),
            )
            for p in payload
        ]

    async def recall_lc(self, key: str) -> List[Any]:
        """按 key 召回历史并转回 LangChain 消息（主循环用）。"""
        return [m.to_lc() for m in await self.recall(key)]


def make_recall_tool(storage: Storage, session_id: str):
    """构造按 key 召回归档历史的只读工具。

    key 必须带当前 session 前缀，避免跨会话读取别的上下文。
    """
    from langchain_core.tools import tool

    @tool
    async def recall_context(key: str) -> str:
        """Recall older conversation messages that were archived due to the context budget.
        Use the key shown in a [上下文归档] system note. Only the current session's keys are allowed.
        """
        expected_prefix = f"{session_id}:"
        if not key.startswith(expected_prefix):
            return f"拒绝访问：只能召回当前会话（前缀 {expected_prefix}）的归档"
        payload = await storage.get(f"ctx:{key}")
        if not payload:
            return f"没有找到归档：{key}"
        lines = []
        for item in payload:
            role = str(item.get("role") or "unknown")
            content = item.get("content", "")
            if not isinstance(content, str):
                content = str(content)
            lines.append(f"[{role}] {content}")
        text = "\n\n".join(lines)
        if len(text) > 6000:
            text = text[:6000] + "\n\n[归档内容过长，已截断]"
        return text

    return recall_context
