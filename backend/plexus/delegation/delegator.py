# -*- coding: utf-8 -*-
"""
delegator.py —— 子 Agent 编排（Delegator）

对标 Harness 的 delegation 理念：大任务拆成若干子任务，
分发给子 Agent（P4 里用一个可调用的 runner 代表，真实实现可接 HarnessLoop），
收集各子结果后汇总成最终答案。

职责：
  - split    : 把任务按规则/提示拆成子任务
  - run      : 串行或并行执行子任务（默认串行，并行由注入的调度决定）
  - aggregate: 汇总子结果
"""
from __future__ import annotations
import inspect
from dataclasses import dataclass, field
from typing import Any, Callable, List, Optional


@dataclass
class SubTask:
    """一个子任务。"""
    id: str
    description: str
    result: str = ""
    status: str = "pending"      # pending / done / failed


class Delegator:
    """子 Agent 编排器。"""

    def __init__(self, runner: Callable[[str, str], Any],
                 *, max_subtasks: int = 8,
                 on_event: Optional[Callable[[str, SubTask], None]] = None) -> None:
        """runner(子任务描述, 父任务上下文) -> 子结果文本（可为 awaitable）

        on_event(kind, subtask) 可选：在子任务开始/完成/失败时回调，
        kind ∈ {"subtask_start", "subtask_done", "subtask_failed"}。
        用于把子 Agent 的进度实时推给前端。
        """
        self.runner = runner
        self.max_subtasks = max_subtasks
        self.on_event = on_event

    def _emit(self, kind: str, subtask: SubTask) -> None:
        cb = self.on_event
        if cb is None:
            return
        try:
            cb(kind, subtask)
        except Exception:  # noqa: BLE001
            # 进度回调失败不能影响子任务本身
            pass

    # ---- 任务拆分 ----
    def split(self, task: str, parts: Optional[List[str]] = None) -> List[SubTask]:
        """按给定的 parts 拆成子任务；未给 parts 时退化为单任务。"""
        if not parts:
            return [SubTask(id="t0", description=task)]
        if len(parts) > self.max_subtasks:
            parts = parts[:self.max_subtasks]
        return [SubTask(id=f"t{i}", description=p) for i, p in enumerate(parts)]

    # ---- 执行 ----
    async def run(self, task: str, parts: List[str],
                  *, parallel: bool = False) -> List[SubTask]:
        """执行一组子任务，返回带结果的 SubTask 列表。"""
        subtasks = self.split(task, parts)
        if parallel:
            # 并行：并发调度所有子任务
            import asyncio
            async def _one(st: SubTask) -> SubTask:
                self._emit("subtask_start", st)
                try:
                    if inspect.iscoroutinefunction(self.runner):
                        st.result = await self.runner(st.description, task)
                    else:
                        st.result = await asyncio.to_thread(self.runner, st.description, task)
                        if inspect.isawaitable(st.result):
                            st.result = await st.result
                    st.status = "done"
                    self._emit("subtask_done", st)
                except Exception as exc:  # noqa: BLE001
                    st.result = f"[子任务失败] {exc}"
                    st.status = "failed"
                    self._emit("subtask_failed", st)
                return st
            return await asyncio.gather(*(_one(st) for st in subtasks))
        # 串行
        for st in subtasks:
            self._emit("subtask_start", st)
            try:
                st.result = self.runner(st.description, task)
                if inspect.isawaitable(st.result):
                    st.result = await st.result
                st.status = "done"
                self._emit("subtask_done", st)
            except Exception as exc:  # noqa: BLE001
                st.result = f"[子任务失败] {exc}"
                st.status = "failed"
                self._emit("subtask_failed", st)
        return subtasks

    # ---- 汇总 ----
    def aggregate(self, subtasks: List[SubTask]) -> str:
        """把各子结果拼成最终汇总文本。"""
        lines = [f"- {st.description}\n  → {st.result}" for st in subtasks]
        return "\n".join(lines)
