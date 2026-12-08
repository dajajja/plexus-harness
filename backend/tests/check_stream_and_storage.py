# -*- coding: utf-8 -*-
"""check_stream_and_storage.py —— 流式接线 + FileStorage 并发/索引自检。

不访问网络、不调用真实模型：
  1. LangChainModel 的流式聚合：文本 token 只推一次，最终回答不重复；
  2. 工具调用分片能拼回完整 tool_calls，工具照常执行；
  3. FileStorage 并发写不丢 key 索引、delete 同步更新索引、索引丢失可自愈。
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langchain_core.messages import AIMessageChunk  # noqa: E402

from plexus.harness.graph import HarnessLoop, create_harness  # noqa: E402
from plexus.model.provider import LangChainModel  # noqa: E402
from plexus.storage import FileStorage  # noqa: E402
from plexus.tools import add  # noqa: E402

FAILED = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global FAILED
    if not ok:
        FAILED += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"   [{extra}]" if extra else ""))


class StreamingLLM:
    """按剧本逐块返回 AIMessageChunk 的假模型（走 astream 路径）。"""

    context_window = 32000
    supports_tool_calling = True

    def __init__(self, script):
        self.script = script
        self.calls = 0

    def bind_tools(self, _tools):
        return self

    async def ainvoke(self, _messages):
        raise AssertionError("流式路径不应回落到 ainvoke")

    async def astream(self, _messages):
        chunks = self.script[self.calls]
        self.calls += 1
        for chunk in chunks:
            await asyncio.sleep(0)
            yield chunk


async def run_case(script, tools, user_input: str, thread_id: str):
    model = LangChainModel(StreamingLLM(script))
    queue: asyncio.Queue = asyncio.Queue()
    model.token_sink = queue.put
    graph = create_harness(model, tools=tools, max_steps=6, system_prompt="系统提示")
    loop = HarnessLoop(graph, max_steps=6, token_queue=queue)
    events = []
    async for ev in loop.run(user_input, thread_id=thread_id):
        events.append(ev)
    return events


async def test_text_stream() -> None:
    print("----- ① 文本流式：token 只推一次 -----")
    script = [[
        AIMessageChunk(content="你"),
        AIMessageChunk(content="好"),
        AIMessageChunk(content="，世界"),
    ]]
    events = await run_case(script, [], "打个招呼", "stream-text")
    assistant = "".join(
        ev.payload.get("text", "") for ev in events if ev.kind == "assistant"
    )
    check("assistant 文本完整且不重复", assistant == "你好，世界", repr(assistant))
    check("有 end 事件", bool(events) and events[-1].kind == "end")
    check("end 文本正确", events[-1].payload.get("text") == "你好，世界",
          repr(events[-1].payload.get("text")))


async def test_tool_stream() -> None:
    print("----- ② 工具调用分片：聚合后正常执行 -----")
    script = [
        [
            AIMessageChunk(content="", tool_call_chunks=[
                {"name": "add", "args": '{"a": 2,', "id": "c1", "index": 0},
            ]),
            AIMessageChunk(content="", tool_call_chunks=[
                {"name": None, "args": ' "b": 3}', "id": None, "index": 0},
            ]),
        ],
        [
            AIMessageChunk(content="结果"),
            AIMessageChunk(content="是 5"),
        ],
    ]
    events = await run_case(script, [add], "2+3 等于?", "stream-tool")
    calls = [ev for ev in events if ev.kind == "tool_call"]
    results = [ev for ev in events if ev.kind == "tool_result"]
    assistant = "".join(
        ev.payload.get("text", "") for ev in events if ev.kind == "assistant"
    )
    check("拼出一次工具调用", len(calls) == 1 and calls[0].payload.get("name") == "add",
          repr([c.payload for c in calls]))
    check("工具参数完整", calls[0].payload.get("args") == {"a": 2, "b": 3},
          repr(calls[0].payload.get("args")))
    check("工具结果回传", len(results) == 1 and results[0].payload.get("content") == "5",
          repr([r.payload for r in results]))
    check("最终回答不重复", assistant == "结果是 5", repr(assistant))


async def test_storage() -> None:
    print("----- ③ FileStorage：并发写 / 删除 / 索引自愈 -----")
    root = Path(tempfile.mkdtemp(prefix="plexus-storage-"))
    store = FileStorage(root)

    async def put(i: int) -> None:
        await store.set(f"k{i}", {"i": i})

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda i: asyncio.run(put(i)), range(60)))

    keys = await store.list("k")
    check("并发写不丢 key", len(keys) == 60, f"got {len(keys)}")
    check("新格式 get 自动解包", await store.get("k7") == {"i": 7},
          repr(await store.get("k7")))

    await store.delete("k7")
    check("delete 同步更新索引", "k7" not in await store.list("k"))

    # 旧格式（裸 JSON）仍然能读
    legacy = store._path("legacy")
    legacy.write_text(json.dumps({"a": 1}), encoding="utf-8")
    check("旧格式向后兼容", await store.get("legacy") == {"a": 1})

    # 索引丢失：从文件里内嵌的 key 自愈
    (root / "_keys.json").unlink()
    recovered = await store.list("")
    check("索引丢失可自愈", "k1" in recovered and len(recovered) == 59,
          f"got {len(recovered)}")
    check("无临时文件残留", not list(root.glob("*.tmp")),
          repr([p.name for p in root.glob("*.tmp")]))


async def main() -> int:
    await test_text_stream()
    await test_tool_stream()
    await test_storage()
    print()
    print("ALL PASS" if FAILED == 0 else f"{FAILED} FAILED")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
