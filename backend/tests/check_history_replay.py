# -*- coding: utf-8 -*-
"""check_history_replay.py —— 无模型依赖的历史回灌自检。

验证两件事：
  1. _history_from_session_log 能把流式 assistant 分片拼回一条 AIMessage；
  2. checkpoint 被清空（模拟重启 / 换机器）后，同 thread_id 的 /api/run
     能从会话日志回灌上一轮 user/assistant，而不是失忆。

用假 LLM 替换 build_llm，不访问网络、不调用真实模型。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

TMP = Path(tempfile.mkdtemp(prefix="plexus-replay-"))
WORKSPACE = TMP / "workspace"
WORKSPACE.mkdir()
os.environ["PLEXUS_SESSIONS_DIR"] = str(TMP / "sessions")
os.environ["PLEXUS_WORKSPACE"] = str(WORKSPACE)
os.environ["PLEXUS_HITL"] = "0"

from langchain_core.messages import AIMessage  # noqa: E402
from langgraph.checkpoint.memory import MemorySaver  # noqa: E402

import plexus.api.app as server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FAILED = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global FAILED
    if not ok:
        FAILED += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"   [{extra}]" if extra else ""))


class FakeLLM:
    """记录收到的消息，并按最后一条用户输入返回固定答案。"""

    context_window = 32000
    supports_tool_calling = True

    def __init__(self) -> None:
        self.calls = []

    def bind_tools(self, _tools):
        return self

    async def ainvoke(self, messages):
        self.calls.append(messages)
        current = str(messages[-1].content or "")
        history = "\n".join(str(m.content or "") for m in messages[:-1])
        if "我刚才说的数字" in current:
            answer = "42" if "记住数字 42" in history else "我不知道"
        else:
            answer = "好的，我记住了 42"
        return AIMessage(content=answer)


def sse_text(body: str, kind: str) -> str:
    """把 SSE 里指定 kind 的 text 字段拼起来（流式回答会被切成多段）。"""
    import json

    out = []
    for line in body.splitlines():
        if not line.startswith("data: "):
            continue
        try:
            event = json.loads(line[6:])
        except json.JSONDecodeError:
            continue
        if event.get("kind") == kind:
            out.append(str(event.get("text") or ""))
    return "".join(out)


def main() -> int:
    client = TestClient(server.app)
    sid = "replay-session"
    try:
        print("----- 第一轮：建立日志 + checkpoint -----")
        client.post("/api/sessions", json={"title": "回灌测试", "id": sid})
        first = FakeLLM()
        server.build_llm = lambda _model: first
        server._CHECKPOINTER = MemorySaver()
        with client.stream("POST", "/api/run", json={
            "input": "记住数字 42",
            "thread_id": sid,
            "perm": "Full access",
            "cwd": str(WORKSPACE),
        }) as resp:
            body1 = "".join(resp.iter_text())
        check("第一轮返回 200", resp.status_code == 200)
        check("第一轮拿到回答", "记住了 42" in sse_text(body1, "assistant"),
              repr(sse_text(body1, "assistant")))
        check("假模型确实被调用", len(first.calls) == 1)

        print("----- 日志回灌函数本身 -----")
        server._COORDINATOR.flush(sid)
        history = server._history_from_session_log(sid)
        check("回灌出 2 条消息", len(history) == 2, repr(history))
        check("第一条是 user", type(history[0]).__name__ == "HumanMessage",
              type(history[0]).__name__)
        check("第二条是 assistant", type(history[1]).__name__ == "AIMessage",
              type(history[1]).__name__)
        check("assistant 分片已拼接", str(history[1].content) == "好的，我记住了 42",
              repr(history[1].content))

        print("----- 模拟重启：清空 checkpoint，同 thread_id 再跑 -----")
        server._CHECKPOINTER = MemorySaver()
        second = FakeLLM()
        server.build_llm = lambda _model: second
        with client.stream("POST", "/api/run", json={
            "input": "我刚才说的数字是多少？",
            "thread_id": sid,
            "perm": "Full access",
            "cwd": str(WORKSPACE),
        }) as resp:
            body2 = "".join(resp.iter_text())
        check("第二轮返回 200", resp.status_code == 200)
        check("第二轮回答 42", sse_text(body2, "assistant").strip() == "42",
              repr(sse_text(body2, "assistant")))
        check("第二轮模型看到了旧历史", len(second.calls) == 1 and any(
            "记住数字 42" in str(getattr(m, "content", "") or "")
            for m in second.calls[0][:-1]
        ))

        print()
        print("ALL PASS" if FAILED == 0 else f"{FAILED} FAILED")
        return 1 if FAILED else 0
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
