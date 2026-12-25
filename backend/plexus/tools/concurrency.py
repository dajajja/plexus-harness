# -*- coding: utf-8 -*-
"""
concurrency.py —— 工具并发执行与按序回填（对齐 DSH 的 executionMode / slots）

DSH 在工具执行上的核心主张是：

    并发执行，但按调用顺序提交。

模型一次可能给出多个 tool call。读文件这类调用可以并发跑；
写文件、执行命令、以及**未知工具**必须独占（不能和任何调用重叠）。
某个调用可能后启动却先完成，但最终写进 Session 的 tool/result 仍要和
模型给出的调用顺序一一对应——否则下一次模型请求看到的历史就无法重放。

DSH 的做法是把整条链拆成「有序的外层 + 可并发的中段」：

    assistant/message → tool/call → prepare → dispatch → finalize → tools/result → tool/result

本模块负责其中的分组与回填两件事：

    execution_mode(exec)  —— 这个调用能不能和别的调用一起跑
    group(calls)          —— 从第一个开始，把连续可并发的调用分成一组
    run_ordered(...)      —— 并发执行，但按槽位顺序提交

为什么不用「所有工具串行执行」换简单：
  串行正确但慢。模型给出 5 个 read_file 时，串行要排 5 次队；
  并发能把这段时间压成一个最长调用的时间。而正确性靠「按序回填」保住，
  不必靠串行。

为什么未知工具要独占：
  未知意味着我们对它的副作用一无所知。把它和别的调用并发，
  可能产生无法解释的交错结果；独占是最保守也最容易推理的选择。
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence, Set

# 执行模式
PARALLEL = "parallel"
EXCLUSIVE = "exclusive"

# 默认可并发工具：只读、无副作用、互不干扰。
# 注意这里是「可并发集合」而不是命令白名单——沙箱不做命令白名单，
# 这里决定的是「这次调用能不能和同批其它调用重叠」。
PARALLEL_SAFE_TOOLS: Set[str] = {
    "read_file", "list_dir", "web_fetch", "add", "multiply",
}

# 工具对象上的显式标注键。工具作者可以自己声明执行模式，
# 显式标注优先于默认集合——这样 MCP 工具也能表达自己的并发安全性。
# 用 LangChain BaseTool 的标准 metadata 字段承载，而不是往对象上塞自定义属性：
# BaseTool 是 pydantic 模型，不允许任意属性，setattr 会直接抛 ValueError。
MODE_ATTR = "plexus_execution_mode"


@dataclass(frozen=True)
class PlannedCall:
    """一个待执行的调用（对齐 DSH 的 PlannedCall：block + exec）。"""
    index: int                    # 在模型 tool_calls 列表里的位置
    call: Dict[str, Any]          # {id, name, args}
    mode: str                     # PARALLEL / EXCLUSIVE

    @property
    def tool_call_id(self) -> str:
        return str(self.call.get("id") or "")

    @property
    def name(self) -> str:
        return str(self.call.get("name") or "")


def execution_mode(name: str, tool: Any = None,
                   parallel_tools: Optional[Set[str]] = None) -> str:
    """判定一个调用的执行模式。

    优先级：
      1. 工具对象上的显式标注（metadata[MODE_ATTR]，兼容直接属性）
      2. 调用方传入的 parallel_tools
      3. 模块默认的 PARALLEL_SAFE_TOOLS
      4. 兜底：EXCLUSIVE

    兜底是独占而不是并发——这是刻意的：并发是「已证明安全」才给的许可，
    不是默认待遇。未知工具按独占处理，对齐 DSH 对 unknown tool 的保守姿态。
    """
    declared = _declared_mode(tool)
    if declared in (PARALLEL, EXCLUSIVE):
        return declared
    allowed = PARALLEL_SAFE_TOOLS if parallel_tools is None else parallel_tools
    return PARALLEL if name in allowed else EXCLUSIVE


def _declared_mode(tool: Any) -> Optional[str]:
    """读工具自带的执行模式标注。

    优先读 metadata 字典（LangChain BaseTool 的标准字段，也是 MCP 工具能用的），
    再退回直接属性（普通函数 / 自定义对象也能标注）。
    """
    if tool is None:
        return None
    meta = getattr(tool, "metadata", None)
    if isinstance(meta, dict) and meta.get(MODE_ATTR) in (PARALLEL, EXCLUSIVE):
        return meta[MODE_ATTR]
    declared = getattr(tool, MODE_ATTR, None)
    return declared if declared in (PARALLEL, EXCLUSIVE) else None


def plan(calls: Sequence[Dict[str, Any]],
         tools_map: Optional[Dict[str, Any]] = None, *,
         parallel_tools: Optional[Set[str]] = None,
         indices: Optional[Sequence[int]] = None) -> List[PlannedCall]:
    """给每个调用标注执行模式。

    indices 用来指定每个调用在**原始 tool_calls 列表**里的位置。
    默认按传入顺序编号。调用方若只传入待执行的子集（前置阶段已短路的
    调用不进来），务必显式传 indices——否则 index 会与原始位置错位，
    按序回填时结果就会被贴到错误的调用上。
    """
    tools_map = tools_map or {}
    planned: List[PlannedCall] = []
    for i, call in enumerate(calls):
        name = str(call.get("name") or "")
        planned.append(PlannedCall(
            index=indices[i] if indices is not None else i,
            call=call,
            mode=execution_mode(name, tools_map.get(name),
                                parallel_tools=parallel_tools),
        ))
    return planned


def group(planned: Sequence[PlannedCall]) -> List[List[PlannedCall]]:
    """把调用按执行模式分组。

    规则与 DSH 一致：从第一个调用开始看它的模式——
      可并发 → 把**连续**的可并发调用都收进这一组，遇到独占就截断；
      独占   → 自成一组。

    所以 [P, P, X, P] 会分成 [P, P] / [X] / [P] 三组。
    组与组之间是屏障：前一组全部提交完，才启动下一组。
    """
    groups: List[List[PlannedCall]] = []
    i = 0
    n = len(planned)
    while i < n:
        first = planned[i]
        if first.mode != PARALLEL:
            groups.append([first])
            i += 1
            continue
        run = [first]
        i += 1
        while i < n and planned[i].mode == PARALLEL:
            run.append(planned[i])
            i += 1
        groups.append(run)
    return groups


async def run_ordered(
    planned: Sequence[PlannedCall],
    runner: Callable[[PlannedCall], Any],
) -> List[Any]:
    """并发执行，但**按调用顺序**返回结果。

    runner 是异步函数，接收 PlannedCall，返回任意结果（通常是 ToolOutcome）。
    返回值与 planned 一一对应、顺序一致——这就是「槽位 + 从前往后提交」。

    关键点：
      - 组内用 gather 并发，结果写进各自的槽位（不按完成顺序追加）
      - 提交指针只从前往后推进：前面的槽位没填好，后面的结果先等着
      - 组间是屏障：前一组全部落地才启动下一组

    异常处理：runner 抛异常不会让整批崩掉——该槽位记为异常对象，
    由调用方转成失败结果。一个调用失败不能连累同批其它调用。
    """
    slots: List[Any] = [None] * len(planned)
    settled = [False] * len(planned)
    ordered: List[Any] = []
    cursor = 0
    # 用「在本次传入序列里的位置」做槽位下标，而不是 PlannedCall.index。
    # 因为调用方可能只传入待执行的子集（前置阶段已短路的调用不进来），
    # 那时 index 是不连续的，直接当下标会越界。
    pos = {id(item): i for i, item in enumerate(planned)}

    def commit() -> None:
        """把从 cursor 开始、已经填好的槽位按序交出去。"""
        nonlocal cursor
        while cursor < len(planned) and settled[cursor]:
            ordered.append(slots[cursor])
            cursor += 1

    for batch in group(planned):
        if len(batch) == 1:
            item = batch[0]
            i = pos[id(item)]
            try:
                slots[i] = await runner(item)
            except Exception as exc:      # noqa: BLE001 - 单个调用失败不连累同批
                slots[i] = exc
            settled[i] = True
        else:
            async def one(item: PlannedCall) -> None:
                i = pos[id(item)]
                try:
                    slots[i] = await runner(item)
                except Exception as exc:  # noqa: BLE001
                    slots[i] = exc
                finally:
                    settled[i] = True

            await asyncio.gather(*[one(item) for item in batch])
        # 组内全部落地后统一提交（组间屏障）
        commit()

    # 理论上 cursor 已走到底；万一有槽位异常没标记，兜底收尾避免丢结果
    for i in range(cursor, len(planned)):
        if not settled[i]:
            slots[i] = RuntimeError(f"工具调用 {planned[i].name} 未产出结果")
            settled[i] = True
    commit()
    return ordered


__all__ = [
    "PARALLEL",
    "EXCLUSIVE",
    "PARALLEL_SAFE_TOOLS",
    "MODE_ATTR",
    "PlannedCall",
    "execution_mode",
    "plan",
    "group",
    "run_ordered",
]