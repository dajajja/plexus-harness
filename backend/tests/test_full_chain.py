# -*- coding: utf-8 -*-
"""完整复刻后端调用链路，定位 tool_calls 丢失在哪里"""
import asyncio
import os
import sys
from pathlib import Path

# 加载 .env
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
env_path = Path(__file__).resolve().parent.parent / ".env"
for line in env_path.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, value = line.split("=", 1)
    os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

from plexus.model.adapters import ollama
from plexus.model.provider import LangChainModel
from plexus.model.messages import ChatMessage, lc_to_message
from plexus.tools.builtin import builtin_tools
from langchain_core.messages import HumanMessage, SystemMessage

async def main():
    # 1) 复刻 build_llm()
    model_name = os.getenv("PLEXUS_MODEL", "qwen2.5:7b")
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    print(f"[1] Ollama model = {model_name}, base_url = {base_url}")

    llm = ollama(model=model_name, base_url=base_url)
    model = LangChainModel(llm)

    # 2) 复刻 builtin_tools
    workspace = os.getenv("PLEXUS_WORKSPACE", ".")
    tools = builtin_tools(workspace)
    print(f"[2] tools = {[t.name for t in tools]}")
    print(f"    tools is empty? {not tools}")

    # 3) 复刻 graph.agent_node 的消息构建
    from plexus.harness.prompt import SYSTEM_PROMPT
    lc_msgs = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content="读取 C:\\Users\\Laixihong\\Desktop\\csdn博客 目录下的文件"),
    ]
    chat_msgs = [lc_to_message(m) for m in lc_msgs]

    print(f"[3] chat_msgs count = {len(chat_msgs)}")

    # 4) 调用 LangChainModel.chat() —— 后端实际走的方法
    print("[4] 调用 model.chat(chat_msgs, tools=tools) ...")
    resp = await model.chat(chat_msgs, tools=tools)

    print(f"[5] ChatResult.message.content = {resp.message.content[:200]}")
    print(f"[6] ChatResult.message.tool_calls = {resp.message.tool_calls}")

    # 7) 转回 lc 看最终 AIMessage
    lc_msg = resp.message.to_lc()
    print(f"[7] lc_msg type = {type(lc_msg).__name__}")
    print(f"    lc_msg.tool_calls = {lc_msg.tool_calls}")

    # 8) 模拟 route() 的判断
    has_calls = bool(getattr(lc_msg, "tool_calls", None))
    print(f"[8] route() 判断: has tool_calls? {has_calls}")
    print(f"    → 会走 {'tools' if has_calls else 'final'}")

asyncio.run(main())