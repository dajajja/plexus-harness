# -*- coding: utf-8 -*-
"""
executor.py —— 工具执行水线（对齐 DSH 的 tools/execute 水线）

DSH 在 tools/execute 水线上统一包装三件事：超时、重试、metrics。
本模块把这三件事收敛到一个 ToolExecutor，避免散落在 graph 节点里。

设计要点：
  - timeout : 每个工具调用包 asyncio.wait_for，防止单个工具卡死整轮循环
  - retry   : 只对「只读 / 幂等」工具重试；run_shell / write_file 有副作用，
              重试可能重复执行（写两次文件、跑两次命令），默认永不重试
  - metrics : 每次调用上报 name / ok / attempts / duration_ms / timed_out / error
"""
from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Set

from .outcome import ToolOutcome, failed, ok
from .outcome import timed_out as timed_out_outcome

# 有副作用、绝不重试的工具
NEVER_RETRY_TOOLS: Set[str] = {"run_shell", "write_file", "edit_file", "apply_patch"}


@dataclass
class ToolExecution:
    """一次工具执行的水线结果（供 metrics 上报，不直接喂给模型）。"""
    name: str
    ok: bool
    attempts: int = 1
    duration_ms: float = 0.0
    timed_out: bool = False
    error: str = ""
    output_chars: int = 0


class ToolExecutor:
    """把工具调用包上超时 / 重试 / metrics。

    用法：
        executor = ToolExecutor(on_metric=logger.log)
        out = await executor.execute(tool, name, args)
    """

    def __init__(self, *,
                 timeout: float | None = None,
                 max_retries: int | None = None,
                 retry_tools: Set[str] | None = None,
                 on_metric: Callable[[Dict[str, Any]], None] | None = None) -> None:
        # 超时要大于工具自身超时（run_shell 内部有自己的超时），否则外层先熔断。
        self.timeout = float(timeout if timeout is not None
                             else os.getenv("PLEXUS_TOOL_TIMEOUT", "180"))
        self.max_retries = int(max_retries if max_retries is not None
                               else os.getenv("PLEXUS_TOOL_RETRIES", "1"))
        if retry_tools is None:
            raw = os.getenv("PLEXUS_TOOL_RETRY_TOOLS", "read_file,list_dir,web_fetch")
            retry_tools = {n.strip() for n in raw.split(",") if n.strip()}
        # 即便环境变量里配了有副作用的工具，也强制剔除，防止重复执行
        self.retry_tools: Set[str] = set(retry_tools) - NEVER_RETRY_TOOLS
        self.on_metric = on_metric

    def _emit(self, ex: ToolExecution) -> None:
        if self.on_metric is None:
            return
        try:
            self.on_metric({
                "name": ex.name,
                "ok": ex.ok,
                "attempts": ex.attempts,
                "duration_ms": round(ex.duration_ms, 2),
                "timed_out": ex.timed_out,
                "error": ex.error,
                "output_chars": ex.output_chars,
            })
        except Exception:
            # metrics 上报失败绝不能影响工具执行本身
            pass

    async def execute(self, tool: Any, name: str, args: Dict[str, Any]) -> str:
        """执行一个工具调用，返回喂给模型的字符串结果（永不抛异常）。

        成功返回 str(out)；失败返回「工具执行出错: ...」或「工具执行超时: ...」，
        让模型自己看到明确原因并调整方案。

        需要区分成功/失败状态时用 execute_outcome——字符串形态丢失了状态信息。
        """
        outcome = await self.execute_outcome(tool, name, args)
        return outcome.content

    async def execute_outcome(self, tool: Any, name: str,
                              args: Dict[str, Any]) -> ToolOutcome:
        """执行一个工具调用，返回带状态的权威结果（永不抛异常）。

        对齐 DSH：body failure / timeout / wrapper failure 都收敛成
        唯一一个 ToolOutcome，状态不丢，调用方不必靠字符串前缀猜。
        """
        retryable = name in self.retry_tools
        attempts_allowed = (self.max_retries + 1) if retryable else 1
        started = time.time()
        last_error = ""
        timed_out = False

        for attempt in range(1, attempts_allowed + 1):
            try:
                out = await asyncio.wait_for(tool.ainvoke(args), timeout=self.timeout)
                ex = ToolExecution(
                    name=name, ok=True, attempts=attempt,
                    duration_ms=(time.time() - started) * 1000,
                    output_chars=len(str(out)),
                )
                self._emit(ex)
                return ok(name, str(out), attempts=attempt,
                          duration_ms=ex.duration_ms)
            except asyncio.TimeoutError:
                timed_out = True
                last_error = f"超过 {self.timeout:g}s 未返回"
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)

        ex = ToolExecution(
            name=name, ok=False, attempts=attempts_allowed,
            duration_ms=(time.time() - started) * 1000,
            timed_out=timed_out, error=last_error,
        )
        self._emit(ex)
        if timed_out:
            return timed_out_outcome(name, last_error, duration_ms=ex.duration_ms)
        return failed(name, last_error, duration_ms=ex.duration_ms)


__all__ = ["ToolExecutor", "ToolExecution", "NEVER_RETRY_TOOLS"]