# -*- coding: utf-8 -*-
"""快速诊断 Ollama tool calling 是否正常工作"""
import asyncio
from langchain_core.tools import tool
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, SystemMessage


@tool
def list_dir(path: str = ".") -> str:
    """List entries in a local directory. Relative paths are based on workspace root."""
    return f"[模拟 list_dir({path}) 执行成功]"


@tool
def read_file(path: str) -> str:
    """Read a text file from local filesystem. Relative paths are based on workspace root."""
    return f"[模拟 read_file({path}) 执行成功]"


async def main():
    tools = [list_dir, read_file]

    llm = ChatOllama(model="qwen2.5:7b", base_url="http://localhost:11434")
    llm_with_tools = llm.bind_tools(tools)

    msgs = [
        SystemMessage(content="你是一个有工具的Agent。读文件和看目录时必须调用工具，不要自己编。"),
        HumanMessage(content="读取 C:\\Users\\Laixihong\\Desktop\\csdn博客 目录下的文件"),
    ]

    print("=" * 60)
    print("测试 1: 直接调用 bind_tools 后的 LLM")
    print("=" * 60)
    resp = await llm_with_tools.ainvoke(msgs)
    print(f"resp.content      = {resp.content[:200]}")
    print(f"resp.tool_calls   = {resp.tool_calls}")
    print(f"resp.additional_kwargs = {resp.additional_kwargs}")

    print()
    print("=" * 60)
    print("测试 2: 不绑工具，看模型原始输出")
    print("=" * 60)
    resp2 = await llm.ainvoke(msgs)
    print(f"resp2.content[:300] = {resp2.content[:300]}")


if __name__ == "__main__":
    asyncio.run(main())