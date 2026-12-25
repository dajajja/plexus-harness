# -*- coding: utf-8 -*-
"""
check_guards.py —— 验证单调守卫（对齐 DSH 的 ToolGuard）

核心验证的是「单调」这个不变式：
  守卫只收紧不放松、不可重排、不可被审批或策略链推翻。
"""
import asyncio
import os
import sys

os.environ["PLEXUS_HITL"] = "0"
os.environ["PLEXUS_TOOL_TIMEOUT"] = "1"

from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from plexus.harness.graph import HarnessLoop, create_harness
from plexus.tools.guards import (
    EXEC_TOOLS,
    GuardChain,
    GuardContext,
    WRITE_TOOLS,
    default_guards,
    env_guard,
    no_network_guard,
    path_guard,
    readonly_guard,
)
from plexus.tools.outcome import DENIED, OK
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
def read_file(path: str = "") -> str:
    """读文件。"""
    return f"content of {path}"


@tool
def write_file(path: str = "", text: str = "") -> str:
    """写文件。"""
    return f"wrote {path}"


@tool
def run_shell(command: str = "") -> str:
    """跑命令。"""
    return f"ran {command}"


@tool
def web_fetch(url: str = "") -> str:
    """抓网页。"""
    return f"fetched {url}"


class FakeModel:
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


async def run_case(label, tools, calls, *, guards=None, chain=None,
                   permission="", hitl=None, expect_status=OK, expect_contains=""):
    model = FakeModel(calls)
    graph = create_harness(
        model=model, tools=tools, session_id="s1", permission=permission,
        hitl=hitl, pre_execute=chain, guards=guards, max_steps=3,
    )
    events = []
    async for ev in HarnessLoop(graph, max_steps=3).run("go", thread_id=f"g-{label}"):
        events.append(ev)
    results = [e for e in events if e.kind == "tool_result"]
    check(f"{label}: 只有一个结果事件", len(results) == 1, f"实际 {len(results)}")
    if not results:
        return None
    payload = results[0].payload
    check(f"{label}: 状态={expect_status}", payload.get("status") == expect_status,
          f"实际 {payload.get('status')}")
    if expect_contains:
        check(f"{label}: 内容含 {expect_contains!r}",
              expect_contains in payload.get("content", ""),
              f"实际 {payload.get('content')!r}")
    return payload


async def main():
    print("=== 1. 只读权限拦住写入 ===")
    await run_case("只读拦写", [write_file], [("write_file", {"path": "a.txt"}, "c1")],
                   permission="只读", expect_status=DENIED, expect_contains="只读权限")

    print("=== 2. 只读权限拦住执行 ===")
    await run_case("只读拦执行", [run_shell], [("run_shell", {"command": "ls"}, "c1")],
                   permission="Read only", expect_status=DENIED, expect_contains="只读权限")

    print("=== 3. 只读权限放行读取 ===")
    await run_case("只读放行读", [read_file], [("read_file", {"path": "a.txt"}, "c1")],
                   permission="只读", expect_status=OK)

    print("=== 4. 写权限下不拦写入 ===")
    await run_case("写权限放行", [write_file], [("write_file", {"path": "a.txt"}, "c1")],
                   permission="Workspace write", expect_status=OK)

    print("=== 5. 守卫没有 allow，只有弃权/拒绝 ===")
    g = GuardChain()
    g.add(lambda ctx: None, name="abstain")
    check("守卫返回 None = 弃权（放行）", g.check(GuardContext(tool="read_file")) == [])
    g2 = GuardChain()
    g2.add(lambda ctx: "我拒绝", name="say_no")
    check("守卫返回字符串 = 拒绝", g2.check(GuardContext(tool="read_file")) == ["我拒绝"])

    print("=== 6. 不短路：收集全部拒绝原因 ===")
    g3 = GuardChain()
    g3.add(lambda ctx: "原因A", name="a")
    g3.add(lambda ctx: "原因B", name="b")
    denials = g3.check(GuardContext(tool="x"))
    check("两条拒绝都收集到", len(denials) == 2, f"实际 {denials}")
    check("合并后同时包含 A/B",
          "原因A" in g3.denied(GuardContext(tool="x"))
          and "原因B" in g3.denied(GuardContext(tool="x")))

    print("=== 7. 守卫抛异常 = 拒绝（fail closed）===")
    def boom(ctx):
        raise RuntimeError("守卫崩了")
    g4 = GuardChain()
    g4.add(boom, name="boom")
    d = g4.check(GuardContext(tool="x"))
    check("异常转拒绝", len(d) == 1 and "按拒绝处理" in d[0], f"实际 {d}")

    print("=== 8. 单调性：审批通过也推翻不了守卫 ===")
    guard = GuardChain()
    guard.add(env_guard(allow_shell=False), name="no_shell")

    class ApproveAll:
        """总是批准的人工审批服务。"""
        def ask(self, question, tool="", args=None, session_id=""):
            class A:
                id = "a1"
            return A()

        async def wait(self, approval_id, timeout=0):
            return "allowed"

    await run_case("审批通过仍被守卫拦", [run_shell],
                   [("run_shell", {"command": "ls"}, "c1")],
                   guards=guard, hitl=ApproveAll(),
                   expect_status=DENIED, expect_contains="禁止执行")

    print("=== 9. 单调性：策略链 allow 也推翻不了守卫 ===")
    allow_chain = PreExecuteChain()
    allow_chain.add(lambda ctx: PreToolDecision.allow(), name="allow_all", order=0)
    await run_case("策略放行仍被守卫拦", [run_shell],
                   [("run_shell", {"command": "ls"}, "c1")],
                   guards=guard, chain=allow_chain,
                   expect_status=DENIED, expect_contains="禁止执行")

    print("=== 10. 断网守卫 ===")
    net_guard = GuardChain()
    net_guard.add(no_network_guard({"web_fetch"}), name="no_net")
    await run_case("断网守卫拦抓取", [web_fetch],
                   [("web_fetch", {"url": "http://x"}, "c1")],
                   guards=net_guard, expect_status=DENIED, expect_contains="联网")

    print("=== 11. 路径守卫 ===")
    path_guard_chain = GuardChain()
    path_guard_chain.add(
        path_guard(lambda p: "越界路径" if ".." in p else None), name="path")
    await run_case("路径守卫拦越界", [read_file],
                   [("read_file", {"path": "../../etc/passwd"}, "c1")],
                   guards=path_guard_chain, expect_status=DENIED, expect_contains="越界路径")
    await run_case("路径守卫放行合法", [read_file],
                   [("read_file", {"path": "docs/a.txt"}, "c1")],
                   guards=path_guard_chain, expect_status=OK)

    print("=== 12. 守卫不可重排：无 order 概念 ===")
    order = []
    g5 = GuardChain()
    g5.add(lambda ctx: order.append("first"), name="first")
    g5.add(lambda ctx: order.append("second"), name="second")
    g5.check(GuardContext(tool="x"))
    check("按注册顺序执行", order == ["first", "second"], f"实际 {order}")
    check("GuardChain 没有 add(order=) 参数",
          "order" not in GuardChain.add.__code__.co_varnames)

    print("=== 13. 默认链按环境变量组装 ===")
    os.environ["PLEXUS_GUARD_NO_SHELL"] = "1"
    dg = default_guards()
    check("默认链含 no_shell", "no_shell" in dg.guards(), f"实际 {dg.guards()}")
    os.environ["PLEXUS_GUARD_NO_SHELL"] = "0"
    dg2 = default_guards()
    check("关闭后不含 no_shell", "no_shell" not in dg2.guards(), f"实际 {dg2.guards()}")
    check("默认链始终含 readonly", "readonly" in dg2.guards(), f"实际 {dg2.guards()}")

    print("=== 14. 只读工具集合自洽 ===")
    check("写工具与执行工具不重叠", not (WRITE_TOOLS & EXEC_TOOLS))
    check("read_file 不在写工具集", "read_file" not in WRITE_TOOLS)

    print(f"\n总计 {PASS} 通过 / {FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))