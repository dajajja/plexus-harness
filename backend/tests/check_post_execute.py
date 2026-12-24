# -*- coding: utf-8 -*-
"""
check_post_execute.py —— 验证工具结果水线后半段（对齐 DSH）

覆盖 DSH 列举的「一次调用、一个权威结果」收敛路径：
  正常 / 未知工具 / 策略拒绝 / 工具抛错 / 超时 /
  后置链替换内容 / finalizeContent 兜底非空 / tools/result 只观察
"""
import asyncio
import os
import sys

os.environ.setdefault("PLEXUS_TOOL_TIMEOUT", "1")

from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

from plexus.harness.graph import HarnessLoop, create_harness
from plexus.tools.outcome import DENIED, ERROR, OK, TIMEOUT, ToolOutcome
from plexus.tools.post_execute import FinalizerRegistry, PostExecuteChain
from plexus.tools.policy import PreExecuteChain, PreToolDecision

PASS = 0
FAIL = 0


def check(label, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS {label}")
    else:
        FAIL += 1
        print(f"FAIL {label} {extra}")


@tool
def echo(text: str) -> str:
    """原样返回文本。"""
    return text


@tool
def boom(text: str) -> str:
    """总是抛错。"""
    raise RuntimeError("故意失败")


@tool
def slow(text: str) -> str:
    """睡很久，用于触发超时。"""
    import time
    time.sleep(5)
    return "不该走到这里"


@tool
def empty(text: str) -> str:
    """返回空串，用于验证 finalizeContent 兜底。"""
    return ""


class FakeModel:
    """第一轮请求指定工具，第二轮给结论。"""

    def __init__(self, calls):
        self.calls = calls
        self.n = 0

    async def chat(self, messages, tools=None):
        from plexus.model.provider import ChatResult

        class M:
            def __init__(self, content="", tool_calls=None):
                self.content = content
                self.tool_calls = tool_calls or []

            def to_lc(self):
                return AIMessage(content=self.content,
                                 tool_calls=[{"name": c[0], "args": c[1], "id": c[2]}
                                             for c in self.tool_calls])

        if self.n == 0:
            self.n += 1
            return ChatResult(message=M(tool_calls=self.calls), usage={})
        return ChatResult(message=M(content="完成"), usage={})


seen_results = []


def on_result(outcome: ToolOutcome):
    seen_results.append(outcome)


async def run_case(label, tool_obj, calls, *, chain=None, finalizers=None,
                   post=None, expect_status=OK, expect_contains="", content_eq=None):
    seen_results.clear()
    model = FakeModel(calls)
    graph = create_harness(
        model=model, tools=[tool_obj], session_id="s1",
        pre_execute=chain, post_execute=post, finalizers=finalizers,
        on_result=on_result, max_steps=3,
    )
    loop = HarnessLoop(graph, max_steps=3)
    events = []
    async for ev in loop.run("go", thread_id=f"t-{label}"):
        events.append(ev)

    tmsgs = [e for e in events if e.kind == "tool_result"]
    check(f"{label}: 只有一个工具结果事件", len(tmsgs) == 1, f"实际 {len(tmsgs)}")
    if not tmsgs:
        return
    payload = tmsgs[0].payload
    st = payload.get("status")
    check(f"{label}: 状态={expect_status}", st == expect_status, f"实际 {st}")
    check(f"{label}: 恰好一次 tools/result 通知", len(seen_results) == 1,
          f"实际 {len(seen_results)}")
    if expect_contains:
        check(f"{label}: 内容包含 {expect_contains!r}",
              expect_contains in payload.get("content", ""),
              f"实际 {payload.get('content')!r}")
    if content_eq is not None:
        check(f"{label}: 内容等于 {content_eq!r}", payload.get("content") == content_eq,
              f"实际 {payload.get('content')!r}")


async def main():
    print("=== A. 正常结果 ===")
    await run_case("正常执行", echo, [("echo", {"text": "hello"}, "c1")],
                   expect_status=OK, expect_contains="hello")

    print("=== B. 未知工具 ===")
    await run_case("未知工具", echo, [("nope", {}, "c1")],
                   expect_status=ERROR, expect_contains="未知工具")

    print("=== C. 策略拒绝 ===")
    deny_chain = PreExecuteChain()
    deny_chain.add(lambda ctx: PreToolDecision.deny("测试拒绝"), name="d", order=0)
    await run_case("策略拒绝", echo, [("echo", {"text": "x"}, "c1")],
                   chain=deny_chain, expect_status=DENIED, expect_contains="测试拒绝")

    print("=== D. 工具抛错 ===")
    await run_case("工具抛错", boom, [("boom", {"text": "x"}, "c1")],
                   expect_status=ERROR)

    print("=== E. 超时 ===")
    os.environ["PLEXUS_TOOL_TIMEOUT"] = "0.5"
    await run_case("工具超时", slow, [("slow", {"text": "x"}, "c1")],
                   expect_status=TIMEOUT, expect_contains="超时")
    os.environ["PLEXUS_TOOL_TIMEOUT"] = "1"

    print("=== F. 空内容 finalize 兜底 ===")
    await run_case("空内容兜底", empty, [("empty", {"text": "x"}, "c1")],
                   expect_status=OK, expect_contains="没有返回内容")

    print("=== G. 后置链替换内容 ===")
    post = PostExecuteChain()
    post.add(lambda o: o.with_content("[已脱敏]") if "secret" in o.content else None,
             name="mask", order=0)
    await run_case("后置链替换", echo, [("echo", {"text": "my secret"}, "c1")],
                   post=post, content_eq="[已脱敏]")

    print("=== H. finalizeContent 工具级登记 ===")
    reg = FinalizerRegistry()
    reg.register("echo", lambda o: f"<{o.tool}> {o.content}")
    await run_case("工具级 finalize", echo, [("echo", {"text": "hi"}, "c1")],
                   finalizers=reg, content_eq="<echo> hi")

    print("=== I. 观察钩子拿到不可变结果 ===")
    seen_results.clear()
    model = FakeModel([("echo", {"text": "z"}, "c1")])
    g4 = create_harness(model=model, tools=[echo], on_result=on_result, max_steps=3)
    async for _ in HarnessLoop(g4, max_steps=3).run("go", thread_id="t-i"):
        pass
    o = seen_results[0]
    check("观察钩子收到 ToolOutcome", isinstance(o, ToolOutcome))
    try:
        o.content = "被篡改"
        check("结果不可变", False, "居然允许改写")
    except Exception:
        check("结果不可变", True)

    print(f"\n总计 {PASS} 通过 / {FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))