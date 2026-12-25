# -*- coding: utf-8 -*-
"""
check_concurrency.py —— 验证工具并发执行与按序回填（对齐 DSH 的 executionMode / slots）

核心验证三件事：
  1. 读类工具**真的并发**（用耗时证明，不是靠断言类型）
  2. 结果**按调用顺序**提交（后完成的调用不能插队）
  3. 写类 / 执行类 / 未知工具**独占**（不与任何调用重叠）
"""
import asyncio
import os
import sys
import time

os.environ["PLEXUS_HITL"] = "0"
os.environ["PLEXUS_TOOL_TIMEOUT"] = "5"

from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from plexus.harness.graph import HarnessLoop, create_harness
from plexus.tools.concurrency import (
    EXCLUSIVE,
    MODE_ATTR,
    PARALLEL,
    PlannedCall,
    execution_mode,
    group,
    plan,
    run_ordered,
)

PASS = 0
FAIL = 0

DELAY = 0.25          # 单个调用耗时，用来判断是否真的并发


def check(label, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS {label}")
    else:
        FAIL += 1
        print(f"FAIL {label} {extra}")


@tool
async def read_file(path: str = "") -> str:
    """读文件（模拟耗时）。"""
    await asyncio.sleep(DELAY)
    return f"content:{path}"


@tool
async def list_dir(path: str = "") -> str:
    """列目录（模拟耗时）。"""
    await asyncio.sleep(DELAY)
    return f"listing:{path}"


@tool
async def write_file(path: str = "", text: str = "") -> str:
    """写文件（模拟耗时）。"""
    await asyncio.sleep(DELAY)
    return f"wrote:{path}"


@tool
async def run_shell(command: str = "") -> str:
    """跑命令（模拟耗时）。"""
    await asyncio.sleep(DELAY)
    return f"ran:{command}"


# 同耗时、但被显式标注为独占的「读」工具。
# 用来做串行基线：它和 read_file 干一样的事、一样慢，唯一区别是执行模式。
# 这样并发/串行的对比就不受图执行固定开销干扰，不必靠魔法阈值。
def _make_exclusive_clone(fn, name):
    from langchain_core.tools import StructuredTool
    t = StructuredTool.from_function(coroutine=fn, name=name,
                                     description="同耗时但独占的克隆")
    # BaseTool 是 pydantic 模型，不能 setattr 自定义字段；
    # 执行模式标注走标准 metadata 字典。
    t.metadata = {MODE_ATTR: EXCLUSIVE}
    return t


read_file_x = _make_exclusive_clone(read_file.coroutine, "read_file_x")


class FakeModel:
    """第一轮给工具调用，第二轮给文字结论。"""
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


async def run_case(label, tools, calls, expect_order, **kwargs):
    """跑一轮真实图执行，返回 (tool_result 事件列表, 耗时秒)。"""
    model = FakeModel(calls)
    graph = create_harness(model=model, tools=tools, session_id="s1",
                           max_steps=3, **kwargs)
    started = time.time()
    events = []
    async for ev in HarnessLoop(graph, max_steps=3).run("go", thread_id=f"c-{label}"):
        events.append(ev)
    elapsed = time.time() - started
    results = [e for e in events if e.kind == "tool_result"]

    check(f"{label}: 结果数量正确", len(results) == len(calls),
          f"期望 {len(calls)} 实际 {len(results)}")
    # 顺序：结果内容里的标识必须与调用顺序一一对应
    got = [r.payload.get("content", "") for r in results]
    order_ok = all(expect_order[i] in got[i] for i in range(min(len(got), len(expect_order))))
    check(f"{label}: 结果按调用顺序", order_ok, f"实际 {got}")
    return elapsed


async def main():
    print("=== 1. execution_mode 判定 ===")
    check("read_file 可并发", execution_mode("read_file") == PARALLEL)
    check("list_dir 可并发", execution_mode("list_dir") == PARALLEL)
    check("write_file 独占", execution_mode("write_file") == EXCLUSIVE)
    check("run_shell 独占", execution_mode("run_shell") == EXCLUSIVE)
    check("未知工具独占（兜底保守）", execution_mode("nonexistent_tool") == EXCLUSIVE)
    check("显式标注优先于默认集合",
          execution_mode("read_file",
                         type("T", (), {"metadata": {MODE_ATTR: EXCLUSIVE}})())
          == EXCLUSIVE)

    print("=== 2. 分组规则 ===")
    calls = [
        {"id": "c1", "name": "read_file", "args": {}},
        {"id": "c2", "name": "list_dir", "args": {}},
        {"id": "c3", "name": "write_file", "args": {}},
        {"id": "c4", "name": "read_file", "args": {}},
    ]
    planned = plan(calls)
    groups = group(planned)
    check("4 个调用分成 3 组", len(groups) == 3, f"实际 {len(groups)}")
    check("第一组是 2 个可并发调用", len(groups[0]) == 2, f"实际 {len(groups[0])}")
    check("第二组是独占的写调用", len(groups[1]) == 1 and groups[1][0].name == "write_file")
    check("第三组是尾部的读调用", len(groups[2]) == 1 and groups[2][0].name == "read_file")

    print("=== 3. run_ordered 按序提交 ===")
    # 故意让后面的调用先完成：如果实现是「谁先完成谁先出」，顺序就会错
    async def runner(item):
        if item.name == "read_file" and item.call.get("args", {}).get("path") == "slow":
            await asyncio.sleep(0.4)
        else:
            await asyncio.sleep(0.05)
        return item.name

    p = plan([
        {"id": "a", "name": "read_file", "args": {"path": "slow"}},
        {"id": "b", "name": "list_dir", "args": {}},
    ])
    out = await run_ordered(p, runner)
    check("后完成的不插队", out == ["read_file", "list_dir"], f"实际 {out}")

    print("=== 4. runner 抛异常不连累同批 ===")
    async def flaky(item):
        if item.name == "list_dir":
            raise RuntimeError("这个调用炸了")
        return item.name

    p2 = plan([
        {"id": "a", "name": "read_file", "args": {}},
        {"id": "b", "name": "list_dir", "args": {}},
    ])
    out2 = await run_ordered(p2, flaky)
    check("异常被装进对应槽位", isinstance(out2[1], Exception), f"实际 {out2}")
    check("同批其它调用不受影响", out2[0] == "read_file", f"实际 {out2}")

    print("=== 5. 端到端：并发真的比串行快（对比基线，不用魔法阈值）===")
    # 同一批工作：3 个各耗时 DELAY 的调用。
    # 并发版用 read_file（可并发），串行基线用 read_file_x（同耗时但独占）。
    # 两者图执行固定开销相同，差值就纯粹来自「是否并发」。
    parallel_elapsed = await run_case(
        "并发3读",
        [read_file],
        [("read_file", {"path": "a"}, "c1"),
         ("read_file", {"path": "b"}, "c2"),
         ("read_file", {"path": "c"}, "c3")],
        ["content:a", "content:b", "content:c"],
    )
    serial_elapsed = await run_case(
        "串行3读基线",
        [read_file_x],
        [("read_file_x", {"path": "a"}, "c1"),
         ("read_file_x", {"path": "b"}, "c2"),
         ("read_file_x", {"path": "c"}, "c3")],
        ["content:a", "content:b", "content:c"],
    )
    # 3 个调用串行约 3*DELAY，并发约 1*DELAY，理论差值约 2*DELAY=0.5s。
    # 只要求「并发明显更快」：差值超过 1.5*DELAY 即可，留出调度抖动余量。
    gain = serial_elapsed - parallel_elapsed
    check(f"并发比串行快（{parallel_elapsed:.2f}s vs {serial_elapsed:.2f}s，"
          f"省 {gain:.2f}s）", gain >= 1.5 * DELAY, f"只省了 {gain:.2f}s")

    print("=== 6. 端到端：读写混合，写独占 ===")
    await run_case(
        "读写混合",
        [read_file, list_dir, write_file],
        [("read_file", {"path": "p"}, "c1"),
         ("list_dir", {"path": "q"}, "c2"),
         ("write_file", {"path": "r"}, "c3")],
        ["content:p", "listing:q", "wrote:r"],
    )

    print("=== 8. 端到端：两个写调用必须串行（对比并发基线）===")
    # 两个写都独占，各自一组 → 耗时约 2*DELAY。
    # 对照第 5 节测到的并发耗时（约 1*DELAY），差值应超过 DELAY。
    serial_writes = await run_case(
        "两个写串行",
        [write_file],
        [("write_file", {"path": "a"}, "c1"),
         ("write_file", {"path": "b"}, "c2")],
        ["wrote:a", "wrote:b"],
    )
    # 同一批工作换成可并发的读：耗时约 1*DELAY
    concurrent_reads = await run_case(
        "两个读并发",
        [read_file],
        [("read_file", {"path": "a"}, "c1"),
         ("read_file", {"path": "b"}, "c2")],
        ["content:a", "content:b"],
    )
    check(f"两个写比两个读慢（{serial_writes:.2f}s vs {concurrent_reads:.2f}s）",
          serial_writes - concurrent_reads >= 0.7 * DELAY,
          f"差值仅 {serial_writes - concurrent_reads:.2f}s")

    print("=== 9. 端到端：未知工具独占且不崩 ===")
    await run_case(
        "未知工具",
        [read_file],
        [("read_file", {"path": "ok"}, "c1"), ("mystery_tool", {}, "c2")],
        ["content:ok", "未知工具"],
    )

    print("=== 10. 前置拒绝不影响同批其它调用 ===")
    from plexus.tools.policy import PreExecuteChain, PreToolDecision
    chain = PreExecuteChain()
    chain.add(lambda ctx: PreToolDecision.deny("禁了") if ctx.tool == "write_file" else None,
              name="deny_write")
    await run_case(
        "拒绝混批",
        [read_file, write_file],
        [("read_file", {"path": "a"}, "c1"), ("write_file", {"path": "b"}, "c2")],
        ["content:a", "禁了"],
        pre_execute=chain,
    )

    print("=== 11. 结果顺序与调用顺序严格一致（大混合）===")
    # 读慢、写快：如果按完成顺序回填，写的结果会跑到读前面
    await run_case(
        "顺序严格",
        [read_file, write_file, list_dir],
        [("read_file", {"path": "slow1"}, "c1"),
         ("write_file", {"path": "fast"}, "c2"),
         ("list_dir", {"path": "slow2"}, "c3")],
        ["content:slow1", "wrote:fast", "listing:slow2"],
    )

    print("=== 12. 前置拒绝夹在中间时结果不错位（原始位置 vs 队列下标）===")
    # 关键回归：plan() 曾用「在待执行队列里的下标」编号，
    # 而 early 用「原始 tool_calls 位置」编号。中间有调用被拒时两者错位，
    # 会导致拒绝结果被覆盖、后续结果整体前移。
    # 这里让第 2 个（中间）调用被拒，必须仍然落在第 2 个位置上。
    from plexus.tools.policy import PreExecuteChain, PreToolDecision
    chain2 = PreExecuteChain()
    chain2.add(lambda ctx: PreToolDecision.deny("中间被拒") if ctx.tool == "write_file" else None,
               name="deny_write2")
    await run_case(
        "中间拒绝不错位",
        [read_file, write_file, list_dir],
        [("read_file", {"path": "a"}, "c1"),
         ("write_file", {"path": "b"}, "c2"),
         ("list_dir", {"path": "c"}, "c3")],
        ["content:a", "中间被拒", "listing:c"],
        pre_execute=chain2,
    )

    print(f"\n总计 {PASS} 通过 / {FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))