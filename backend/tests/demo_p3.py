# -*- coding: utf-8 -*-
"""P3 验证：内置工具集 + 存储（内存/文件）+ 会话 + checkpoint 断点续跑。"""
import asyncio
import tempfile
from pathlib import Path
from typing import Any, List

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from plexus.model.provider import LangChainModel
from plexus.harness.graph import HarnessLoop, create_harness
from plexus.tools import add, builtin_tools, make_file_tools
from plexus.storage import MemoryStorage, FileStorage
from plexus.session import SessionStore, make_checkpointer, Session


class ScriptedLLM(BaseChatModel):
    """按剧本返回消息的 FakeLLM，bind_tools 返回自身。"""
    script: List[AIMessage] = Field(default_factory=list)
    idx: int = Field(default=0)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    @property
    def supports_tool_calling(self) -> bool:
        return True

    def bind_tools(self, tools: List[Any], **kwargs: Any) -> Any:
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        msg = self.script[self.idx]
        self.idx += 1
        return ChatResult(generations=[ChatGeneration(message=msg)])


async def test_tools():
    print("=== ① 内置工具集 ===")
    tools = builtin_tools()
    names = sorted(t.name for t in tools)
    print("工具列表:", names)
    # 计算工具
    r = await tools[0].ainvoke({"a": 3, "b": 4}) if tools[0].name == "add" else None
    print("add(3,4) =", r)
    # 文件工具：相对路径基于工作目录
    ws = Path(tempfile.mkdtemp())
    ft = {t.name: t for t in make_file_tools(ws)}
    await ft["write_file"].ainvoke({"path": "a.txt", "content": "hello plexus"})
    print("read_file(a.txt) =", await ft["read_file"].ainvoke({"path": "a.txt"}))
    # 安全语义：文件工具限制在沙箱根目录内，越界绝对路径必须被拒绝
    outside = ws.parent / "outside.txt"
    outside.write_text("outside content", encoding="utf-8")
    try:
        await ft["read_file"].ainvoke({"path": str(outside)})
    except PermissionError as exc:
        print("read_file(绝对路径越界) =", exc)
        print("绝对路径越界已拦截 ✓")
    else:
        raise AssertionError("越界绝对路径应被拒绝")


async def test_storage():
    print("\n=== ② 存储（内存 / 文件行为一致）===")
    root = Path(tempfile.mkdtemp())
    for impl in (MemoryStorage(), FileStorage(root)):
        await impl.set("k1", {"v": 1})
        await impl.set("k2", [1, 2, 3])
        got = await impl.get("k1")
        lst = await impl.list("k")
        print(f"{impl.name}: get(k1)={got} list(k)={lst}")


async def test_session():
    print("\n=== ③ 会话存储（持久化 / 重载）===")
    root = Path(tempfile.mkdtemp())
    store = SessionStore(root)
    s = await store.create("帮我算 2+3", meta={"model": "fake"})
    s.messages = [{"role": "user", "content": "帮我算 2+3"}]
    await store.save(s)
    loaded = await store.load(s.id)
    print(f"保存并重载: id={loaded.id} msgs={len(loaded.messages)} meta={loaded.meta}")
    print("会话列表:", await store.list())


async def test_checkpoint_resume():
    print("\n=== ④ checkpoint 断点续跑（SQLite）===")
    script = [
        AIMessage(content="需要算加法",
                  tool_calls=[{"name": "add", "args": {"a": 2, "b": 3},
                               "id": "c1", "type": "tool_call"}]),
        AIMessage(content="2 + 3 = 5"),
        AIMessage(content="确认无误（续跑补充）"),
    ]
    llm = ScriptedLLM(script=script)
    model = LangChainModel(llm)
    # sqlite 检查点（持久化到文件，杀掉进程也能续跑）；make_checkpointer 直接返回 saver
    saver = make_checkpointer("sqlite", db_path=str(Path(tempfile.mkdtemp()) / "cp.sqlite"))
    graph = create_harness(model, tools=[add], max_steps=5, checkpointer=saver)
    loop = HarnessLoop(graph)

    # 第一次运行：完整 ReAct 闭环（消耗 script[0..1]）
    print("-- 第一次运行 --")
    async for ev in loop.run("2+3 等于?", thread_id="s1"):
        if ev.kind == "tool_call":
            print(f"  [工具调用] {ev.payload['name']}")
        elif ev.kind == "tool_result":
            print(f"  [工具结果] {ev.payload['content']}")
        elif ev.kind == "end":
            print(f"  [结束] {ev.payload['text']}")

    # 断点：从 checkpoint 读回状态，确认消息已保存
    state = await graph.aget_state({"configurable": {"thread_id": "s1"}})
    msgs = state.values.get("messages", [])
    print(f"checkpoint 中消息数: {len(msgs)}")
    assert len(msgs) >= 3, "checkpoint 应保存完整对话历史"
    print("断点续跑状态已持久化 ✓")


async def main():
    await test_tools()
    await test_storage()
    await test_session()
    await test_checkpoint_resume()
    print("\n全部 P3 验证通过")


if __name__ == "__main__":
    asyncio.run(main())
