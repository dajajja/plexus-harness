# -*- coding: utf-8 -*-
"""100% 复刻后端 run 接口的完整链路诊断"""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
env_path = Path(__file__).resolve().parent.parent / ".env"
for line in env_path.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    os.environ.setdefault(k.strip(), v.strip())

from plexus.api.app import build_llm
from plexus.model.provider import LangChainModel
from plexus.tools.builtin import builtin_tools
from plexus.harness.graph import create_harness, HarnessLoop
from plexus.storage.memory import build_checkpointer


async def main():
    llm = build_llm()
    model = LangChainModel(llm)
    workspace = os.getenv("PLEXUS_WORKSPACE", ".")
    tools = builtin_tools(workspace)
    checkpointer = build_checkpointer()

    graph = create_harness(model, tools, max_steps=200, checkpointer=checkpointer)
    loop = HarnessLoop(graph, max_steps=200)

    print("=" * 60)
    print("复刻后端 run()，执行 HarnessLoop.run()")
    print("=" * 60)

    async for ev in loop.run("读取 C:\\Users\\Laixihong\\Desktop\\csdn博客 目录下的文件", thread_id="test-debug-001"):
        print(f"[{ev.kind}] step={ev.step}")
        if ev.kind == "thinking":
            print(f"  内容: {str(ev.payload.get('text', ''))[:200]}")
        elif ev.kind == "tool_call":
            print(f"  工具: {ev.payload.get('name')}({ev.payload.get('args')})")
        elif ev.kind == "tool_result":
            print(f"  结果: {str(ev.payload.get('content', ''))[:200]}")
        elif ev.kind == "assistant":
            print(f"  回复片段: {ev.payload.get('text', '')[:100]}")
        elif ev.kind == "end":
            print(f"  结束状态: {ev.payload}")


asyncio.run(main())
