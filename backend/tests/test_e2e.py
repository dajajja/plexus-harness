# -*- coding: utf-8 -*-
"""端到端测试：agent → tools → 结论 完整链路"""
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

from plexus.model.adapters import ollama
from plexus.model.provider import LangChainModel
from plexus.model.messages import lc_to_message
from plexus.tools.builtin import builtin_tools
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from plexus.harness.prompt import SYSTEM_PROMPT


async def main():
    llm = ollama(model=os.getenv("PLEXUS_MODEL", "qwen2.5:7b"),
                 base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"))
    model = LangChainModel(llm)
    tools = builtin_tools(os.getenv("PLEXUS_WORKSPACE", "."))
    tools_map = {t.name: t for t in tools}

    msgs = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=r"读取 C:\Users\Laixihong\Desktop\csdn博客 目录下的文件"),
    ]

    # Round 1: agent
    chat_msgs = [lc_to_message(m) for m in msgs]
    resp = await model.chat(chat_msgs, tools=tools)
    lc_msg = resp.message.to_lc()
    print("=== Round 1: agent ===")
    print(f"tool_calls = {lc_msg.tool_calls}")
    print(f"content    = {str(lc_msg.content)[:100]}")

    # Round 2: 执行工具
    if lc_msg.tool_calls:
        results = []
        for tc in lc_msg.tool_calls:
            t = tools_map.get(tc["name"])
            if t:
                out = await t.ainvoke(tc["args"])
                results.append(ToolMessage(content=str(out), tool_call_id=tc["id"]))
                print(f"\n=== 执行工具: {tc['name']} ===")
                print(f"args  = {tc['args']}")
                print(f"result: {out[:200]}")
            else:
                print(f"未知工具: {tc['name']}")

        # Round 3: 把工具结果给模型要结论
        msgs2 = msgs + [lc_msg] + results
        chat_msgs2 = [lc_to_message(m) for m in msgs2]
        resp2 = await model.chat(chat_msgs2, tools=None)
        print(f"\n=== Round 3: 最终结论 ===")
        print(resp2.message.content)
    else:
        print("\n❌ agent 没有输出 tool_calls！")


asyncio.run(main())