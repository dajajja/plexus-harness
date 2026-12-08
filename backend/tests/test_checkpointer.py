# -*- coding: utf-8 -*-
"""验证同一个 checkpointer + thread_id 能不能保留多轮对话历史"""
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
    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

from plexus.model.adapters import ollama
from plexus.model.provider import LangChainModel
from plexus.tools.builtin import builtin_tools
from plexus.harness.graph import create_harness, HarnessLoop
from plexus.storage.memory import build_checkpointer


async def main():
    workspace = os.getenv("PLEXUS_WORKSPACE", ".")
    llm = ollama(
        model=os.getenv("PLEXUS_MODEL", "qwen2.5:7b"),
        base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
    )
    model = LangChainModel(llm)
    tools = builtin_tools(workspace)
    cp = build_checkpointer()
    graph = create_harness(model, tools, checkpointer=cp)
    loop = HarnessLoop(graph)
    tid = "TEST-CHECKPOINTER-MULTI"

    print("===== RUN 1: 读取目录 =====")
    async for ev in loop.run(
        r"读取 C:\Users\Laixihong\Desktop\csdn博客 目录下的文件",
        thread_id=tid,
    ):
        print(f"  [{ev.kind}] step={ev.step} {str(ev.payload)[:140]}")

    print()
    print("===== RUN 2: 查看文件（同 thread_id）=====")
    async for ev in loop.run(
        r"查看 Jev与Laya决策模型对比与原理.md 的内容",
        thread_id=tid,
    ):
        print(f"  [{ev.kind}] step={ev.step} {str(ev.payload)[:140]}")


asyncio.run(main())