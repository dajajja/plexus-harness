# -*- coding: utf-8 -*-
"""
post_execute.py —— 工具结果的后置策略（对齐 DSH 的 tools/post-execute 与 finalizeContent）

DSH 在后置阶段区分两层，职责不同：

  tools/post-execute（可重排 waterfall）
      可以：替换展示内容 / 替换 canonical 值 / block with feedback / 附带有序上下文
      注意：内容替换**不是**保密边界——真要挡住程序化消费方，应该 block 或替换值本身

  finalizeContent（工具定义自己拥有的可选函数）
      负责「内容层面最后一道不变式」，并且必须同时覆盖
      **正常结果**与**外层流水线失败**两种情形。
      返回 None 表示不修改。

本模块按这个分层实现：
  - PostExecuteChain : 可重排，监听器返回 None = next()
  - Finalizer        : 工具级可选函数，最后跑，兜住所有状态
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from .outcome import DENIED, ERROR, OK, ToolOutcome

# post-execute 监听器：返回 None = next()；返回 ToolOutcome 则替换当前结果
PostExecuteListener = Callable[[ToolOutcome], Optional[ToolOutcome]]

# finalizeContent：返回 str 替换内容；返回 None 表示不修改
Finalizer = Callable[[ToolOutcome], Optional[str]]


@dataclass
class _Entry:
    listener: PostExecuteListener
    name: str
    order: int


class PostExecuteChain:
    """可重排的后置策略 waterfall。

    与 pre-execute 一致：order 小的先跑，同 order 按注册顺序；
    监听器抛异常时不改结果（后置阶段出错不该把成功结果变成失败）。
    """

    def __init__(self, listeners: Optional[List[PostExecuteListener]] = None) -> None:
        self._entries: List[_Entry] = []
        for listener in listeners or []:
            self.add(listener)

    def add(self, listener: PostExecuteListener, *, name: str = "",
            order: int = 0) -> None:
        if any(e.listener is listener for e in self._entries):
            return
        self._entries.append(_Entry(
            listener=listener,
            name=name or getattr(listener, "__name__", "post"),
            order=int(order),
        ))
        self._entries.sort(key=lambda e: e.order)

    def listeners(self) -> List[str]:
        return [e.name for e in self._entries]

    def run(self, outcome: ToolOutcome) -> ToolOutcome:
        """依次跑监听器，返回最终结果（永不抛异常）。"""
        current = outcome
        for entry in self._entries:
            try:
                replaced = entry.listener(current)
            except Exception:  # noqa: BLE001 - 后置策略出错不能污染工具结果
                continue
            if replaced is not None:
                current = replaced
        return current


# --------------------------------------------------------------------------- #
# 内置后置监听器
# --------------------------------------------------------------------------- #

def truncating_listener(max_chars: int, *, marker: str = "…(截断)"
                        ) -> PostExecuteListener:
    """把超长内容截断到 max_chars（替换展示内容，不改状态）。"""
    limit = max(1, int(max_chars))

    def listener(outcome: ToolOutcome) -> Optional[ToolOutcome]:
        text = outcome.content or ""
        if len(text) <= limit:
            return None
        clipped = text[:limit] + marker
        return outcome.with_content(clipped, truncated=True, original_chars=len(text))

    listener.__name__ = "truncate"
    return listener


def error_tagging_listener() -> PostExecuteListener:
    """给失败结果统一加前缀，避免模型把错误当成正常输出。"""
    prefixes = {
        ERROR: "[工具执行失败] ",
        DENIED: "[工具调用被拒绝] ",
    }

    def listener(outcome: ToolOutcome) -> Optional[ToolOutcome]:
        prefix = prefixes.get(outcome.status)
        if prefix is None:
            return None
        text = outcome.content or ""
        if text.startswith(prefix):
            return None
        return outcome.with_content(prefix + text)

    listener.__name__ = "error_tagging"
    return listener


def default_post_execute_chain(max_chars: int = 4000) -> PostExecuteChain:
    """默认后置链：先统一错误标记，再按长度截断。"""
    chain = PostExecuteChain()
    chain.add(error_tagging_listener(), name="error_tagging", order=0)
    chain.add(truncating_listener(max_chars), name="truncate", order=1)
    return chain


# --------------------------------------------------------------------------- #
# finalizeContent
# --------------------------------------------------------------------------- #

class FinalizerRegistry:
    """按工具名登记 finalizeContent，未登记的工具用默认实现。

    默认实现保证「永远有非空内容」：工具返回空串时给一句明确占位，
    避免模型收到空 ToolMessage 后无从判断。
    """

    def __init__(self) -> None:
        self._by_tool: Dict[str, Finalizer] = {}

    def register(self, tool: str, finalizer: Finalizer) -> None:
        self._by_tool[tool] = finalizer

    def tools(self) -> List[str]:
        return sorted(self._by_tool)

    def finalize(self, outcome: ToolOutcome) -> ToolOutcome:
        """跑工具自己的 finalizeContent；覆盖正常结果与失败结果两种情形。"""
        finalizer = self._by_tool.get(outcome.tool)
        if finalizer is not None:
            try:
                replaced = finalizer(outcome)
            except Exception:  # noqa: BLE001 - 最终化失败就退回默认兜底
                replaced = None
            if replaced is not None:
                return outcome.with_content(str(replaced))
        return _default_finalize(outcome)


def _default_finalize(outcome: ToolOutcome) -> ToolOutcome:
    """内容层最后一道不变式：保证非空。"""
    if (outcome.content or "").strip():
        return outcome
    if outcome.status == OK:
        return outcome.with_content(f"（{outcome.tool} 没有返回内容）")
    return outcome.with_content(
        f"（{outcome.tool} 执行失败，但没有错误详情；状态：{outcome.status}）"
    )


__all__ = [
    "PostExecuteListener",
    "Finalizer",
    "PostExecuteChain",
    "FinalizerRegistry",
    "truncating_listener",
    "error_tagging_listener",
    "default_post_execute_chain",
]