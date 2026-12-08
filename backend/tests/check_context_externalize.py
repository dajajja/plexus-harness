# -*- coding: utf-8 -*-
"""check_context_externalize.py —— 长对话外置 + 召回自检（不跑真实模型）。"""
from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["PLEXUS_CONTEXT_BUDGET"] = "80"
os.environ["PLEXUS_HITL"] = "0"

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402
from langgraph.checkpoint.memory import MemorySaver  # noqa: E402

from plexus.context import ContextManager, make_recall_tool  # noqa: E402
from plexus.harness.graph import HarnessLoop, create_harness  # noqa: E402
from plexus.model.messages import ChatMessage  # noqa: E402
from plexus.model.provider import ChatResult  # noqa: E402
from plexus.storage import FileStorage  # noqa: E402

FAILED = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global FAILED
    if not ok:
        FAILED += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"   [{extra}]" if extra else ""))


class FakeProvider:
    context_window = 32000

    async def chat(self, messages, tools=None, **kw):
        return ChatResult(message=ChatMessage(role="assistant", content="收到"))


async def run_checks() -> None:
    root = Path(tempfile.mkdtemp(prefix="plexus-ctx-"))
    try:
        print("----- split_lc：裁剪结果与丢弃结果互补 -----")
        cm = ContextManager(max_tokens=60)
        messages = [
            HumanMessage(content="旧问题" * 40),
            AIMessage(content="旧回答" * 40),
            HumanMessage(content="新问题"),
        ]
        kept, dropped = cm.split_lc(messages, max_tokens=60)
        check("确实发生裁剪", bool(dropped), f"kept={len(kept)} dropped={len(dropped)}")
        check("保留部分以 user 开头", kept and isinstance(kept[0], HumanMessage))
        check("保留 + 丢弃条数守恒", len(kept) + len(dropped) == len(messages))
        check("最新问题被保留", any("新问题" in str(m.content) for m in kept))

        print("----- 主循环自动外置 -----")
        store = FileStorage(root)
        graph = create_harness(
            FakeProvider(), [], max_steps=2, checkpointer=MemorySaver(),
            system_prompt="系统提示", session_id="ctx-test",
            context_storage=store,
        )
        loop = HarnessLoop(graph, max_steps=2)
        history = [
            HumanMessage(content="旧历史" * 120),
            AIMessage(content="旧结论" * 120),
        ]
        events = []
        async for ev in loop.run("当前问题", thread_id="ctx-test", history=history):
            events.append(ev)
        stored_keys = await store.list("ctx:ctx-test:")
        check("归档文件已落盘", len(stored_keys) == 1, repr(stored_keys))
        keys = [k.removeprefix("ctx:") for k in stored_keys]
        check("本轮正常收尾", events and events[-1].kind == "end")

        print("----- 按 key 召回 -----")
        if keys:
            tool = make_recall_tool(store, "ctx-test")
            recalled = str(await tool.ainvoke({"key": keys[0]}))
            check("召回内容包含旧历史", "旧历史" in recalled, recalled[:80])
            denied = str(await tool.ainvoke({"key": "other-session:abc"}))
            check("跨会话 key 被拒绝", "拒绝访问" in denied, denied[:80])

        print()
        print("ALL PASS" if FAILED == 0 else f"{FAILED} FAILED")
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(run_checks())
    raise SystemExit(1 if FAILED else 0)
