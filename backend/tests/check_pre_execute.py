# -*- coding: utf-8 -*-
"""验证 tools/pre-execute 策略链在主循环里真实生效（deny / ask / allow）。"""
import asyncio
import sys
from typing import Any, Dict, List

sys.path.insert(0, ".")

from langchain_core.tools import tool

from plexus.harness.graph import create_harness, HarnessLoop
from plexus.hitl.manager import HITLManager
from plexus.model.messages import ChatMessage
from plexus.model.provider import ChatResult
from plexus.tools.policy import PreExecuteChain, approval_listener, deny_listener


class FakeModel:
    """第一次返回工具调用，第二次返回文字结论（按 ModelProvider.chat 契约）。"""
    context_window = 8192

    def __init__(self, tool_name: str) -> None:
        self.tool_name = tool_name
        self.calls = 0

    async def chat(self, messages, tools=None, **kw):
        self.calls += 1
        if self.calls == 1:
            msg = ChatMessage(
                role="assistant", content="",
                tool_calls=[{"name": self.tool_name, "args": {"x": "1"}, "id": "call_1"}],
            )
        else:
            msg = ChatMessage(role="assistant", content="完成")
        return ChatResult(message=msg, usage={})


executed: List[str] = []


@tool
def probe(x: str = "") -> str:
    """探针工具，记录是否真的被执行。"""
    executed.append(x)
    return f"probe ran with {x}"


async def scenario(label: str, chain: PreExecuteChain, *, hitl, expect_ran: bool):
    executed.clear()
    graph = create_harness(
        FakeModel("probe"), [probe], max_steps=3,
        system_prompt="你是测试助手",
        hitl=hitl, session_id="s-test",
        pre_execute=chain,
    )
    loop = HarnessLoop(graph, max_steps=3)
    events = []
    async for ev in loop.run("跑一下", thread_id=f"t-{label}"):
        events.append((ev.kind, ev.payload))
    ran = bool(executed)
    ok = ran == expect_ran
    print(f"{'PASS' if ok else 'FAIL'} {label}: 工具执行={ran}（期望 {expect_ran}）")
    for kind, payload in events:
        text = str(payload.get("text") or "")[:70]
        if kind in ("assistant", "error") and text:
            print(f"       {kind}: {text}")
    return ok


async def main() -> int:
    results = []

    results.append(await scenario(
        "1) 空链 -> allow，工具真实执行",
        PreExecuteChain(), hitl=None, expect_ran=True,
    ))

    results.append(await scenario(
        "2) deny 链 -> 工具不执行",
        PreExecuteChain([deny_listener({"probe"}, "上线策略禁用")]),
        hitl=None, expect_ran=False,
    ))

    # ask 路径：有审批服务，后台自动批准
    hitl = HITLManager()

    async def auto_approve():
        for _ in range(50):
            await asyncio.sleep(0.05)
            for a in hitl.pending():
                hitl.decide(a.id, "allowed")
                return

    chain_ask = PreExecuteChain()
    from plexus.tools.policy import approval_listener
    chain_ask.add(approval_listener({"probe"}), name="approval")

    approve_task = asyncio.create_task(auto_approve())
    results.append(await scenario(
        "3) ask + 有审批服务且批准 -> 工具执行",
        chain_ask, hitl=hitl, expect_ran=True,
    ))
    approve_task.cancel()

    # ask 路径：无审批服务 -> 降级 deny（DSH 语义）
    results.append(await scenario(
        "4) ask + 无审批服务 -> 降级 deny，工具不执行",
        chain_ask, hitl=None, expect_ran=False,
    ))

    # 有审批服务但用户拒绝
    hitl2 = HITLManager()

    async def auto_deny():
        for _ in range(50):
            await asyncio.sleep(0.05)
            for a in hitl2.pending():
                hitl2.decide(a.id, "denied")
                return

    deny_task = asyncio.create_task(auto_deny())
    results.append(await scenario(
        "5) ask + 用户拒绝 -> 工具不执行",
        chain_ask, hitl=hitl2, expect_ran=False,
    ))
    deny_task.cancel()

    print()
    print(f"总计 {sum(results)}/{len(results)} 通过")
    return 0 if all(results) else 1


sys.exit(asyncio.run(main()))