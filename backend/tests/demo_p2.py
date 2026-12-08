# -*- coding: utf-8 -*-
"""P2 验证：用 FakeLLM + add 工具跑通 ReAct 闭环（不连真实 API）。"""
import asyncio
from typing import Any, List, Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from pydantic import Field

from plexus.model.provider import LangChainModel
from plexus.harness.graph import HarnessLoop, create_harness


@tool
def add(a: int, b: int) -> int:
    """Add two integers and return the sum."""
    return a + b


class ScriptedLLM(BaseChatModel):
    """按剧本返回消息的 FakeLLM，bind_tools 时直接返回自身（忽略工具）。"""
    script: List[AIMessage] = Field(default_factory=list)
    idx: int = Field(default=0)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    @property
    def supports_tool_calling(self) -> bool:
        return True

    def bind_tools(self, tools: List[Any], **kwargs: Any) -> Any:
        return self  # 验证阶段忽略工具 schema

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        msg = self.script[self.idx]
        self.idx += 1
        return ChatResult(generations=[ChatGeneration(message=msg)])


def make_fake_llm() -> ScriptedLLM:
    """预置剧本：先请求调 add(2,3)，再给出最终答案。"""
    return ScriptedLLM(script=[
        AIMessage(
            content="我需要调用加法工具。",
            tool_calls=[{"name": "add", "args": {"a": 2, "b": 3},
                         "id": "call_1", "type": "tool_call"}],
        ),
        AIMessage(content="2 + 3 的结果是 5。"),
    ])


async def main():
    llm = make_fake_llm()
    model = LangChainModel(llm)
    graph = create_harness(model, tools=[add], max_steps=5)
    loop = HarnessLoop(graph)

    print("=== 开始运行 ===")
    async for ev in loop.run("2 + 3 等于多少？"):
        if ev.kind == "thinking":
            print(f"[思考] {ev.payload['text']}")
        elif ev.kind == "tool_call":
            print(f"[工具调用] {ev.payload['name']}({ev.payload['args']})")
        elif ev.kind == "tool_result":
            print(f"[工具结果] {ev.payload['content']}")
        elif ev.kind == "end":
            print(f"[结束] status={ev.payload['status']} -> {ev.payload['text']}")
    print("=== 完成 ===")


asyncio.run(main())
