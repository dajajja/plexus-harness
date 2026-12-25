# -*- coding: utf-8 -*-
"""
guards.py —— 单调守卫（对齐 DSH 的 ToolGuard）

守卫和策略链解决的是同一个问题的两个不同层面：

  tools/pre-execute（waterfall）
      可重排、可推翻。后注册的监听器能改掉前面监听器的决策——
      这是 waterfall 的固有性质，不是 bug。它适合「按上下文做灵活判断」。

  单调守卫（monotonic guard）
      不可重排、不可推翻。一旦某个守卫说「不行」，任何人都不能撤销。
      适合「绝对不能被放松的不变式」——比如上线环境禁网、只读模式下禁写。

DSH 的类型签名是：

    type ToolGuard = (execution) => string | undefined

注意它**没有 allow**：
  - 返回字符串  = 拒绝，字符串就是原因
  - 返回 undefined = 弃权（维持现状，不是放行）

这种非对称设计是刻意的：守卫的职责只有「收紧」，没有「放松」的权限。
如果守卫能返回 allow，那么它就能被用来推翻前序拒绝，单调性立刻失效。

水线位置：pre-execute → approval → **monotonic guards** → body → post-execute
守卫排在审批之后，意味着用户点了「批准」也推翻不了守卫的拒绝——
审批是「这一次要不要做」的一次性许可，不是「解除系统不变式」的通行证。

失败语义：守卫抛异常一律视为拒绝。守卫出错时宁可拒绝，也不能误放行。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

# 守卫：返回拒绝原因（字符串），或 None 表示弃权。
# 注意没有 allow —— 见模块 docstring。
Guard = Callable[["GuardContext"], Optional[str]]


@dataclass
class GuardContext:
    """守卫拿到的执行上下文（只读）。

    比 PreExecuteContext 多两个字段：
      - approved : 是否已通过人工审批（审批通过也无法推翻守卫）
      - permission : 当前权限级别
    """
    tool: str
    args: Dict[str, Any] = field(default_factory=dict)
    session_id: str = ""
    permission: str = ""
    approved: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class _Entry:
    guard: Guard
    name: str


class GuardChain:
    """单调守卫链。

    与策略链的关键差异：
      - **没有 order**：守卫不可重排，顺序就是注册顺序
      - **不短路**：所有守卫都要跑完，收集全部拒绝原因
        这样一次调用能同时告诉模型「你踩了哪几条线」，而不是修一条又撞一条
      - **不可推翻**：只要有一条拒绝，最终就是拒绝

    不短路是刻意的选择：短路能省一点 CPU，但会让模型只能看到第一个错误，
    反复试探、多跑几轮。把全部原因一次性回传，模型更容易一次改对。
    """

    def __init__(self, guards: Optional[List[Guard]] = None) -> None:
        self._entries: List[_Entry] = []
        for guard in guards or []:
            self.add(guard)

    def add(self, guard: Guard, *, name: str = "") -> None:
        """注册一个守卫。重复 guard 会被忽略。"""
        if any(e.guard is guard for e in self._entries):
            return
        self._entries.append(_Entry(
            guard=guard,
            name=name or getattr(guard, "__name__", "guard"),
        ))

    def guards(self) -> List[str]:
        return [e.name for e in self._entries]

    def __len__(self) -> int:
        return len(self._entries)

    def check(self, ctx: GuardContext) -> List[str]:
        """跑所有守卫，返回全部拒绝原因（空列表 = 没有守卫反对）。

        永不抛异常：守卫抛异常按「拒绝」处理。
        """
        denials: List[str] = []
        for entry in self._entries:
            try:
                reason = entry.guard(ctx)
            except Exception as exc:  # noqa: BLE001 - 守卫出错必须 fail closed
                denials.append(f"守卫 {entry.name} 执行出错（按拒绝处理）: {exc}")
                continue
            if reason:
                denials.append(str(reason))
        return denials

    def denied(self, ctx: GuardContext) -> Optional[str]:
        """便捷方法：只要有一条拒绝就返回合并后的原因，否则 None。"""
        denials = self.check(ctx)
        if not denials:
            return None
        return "；".join(denials)


# --------------------------------------------------------------------------- #
# 内置守卫
# --------------------------------------------------------------------------- #

# 只读模式下允许的工具（其余一律拒绝）。
# 注意这是「收紧」用的默认集合，不是命令白名单——沙箱不做命令白名单，
# 这里限制的是「哪些工具能在只读模式下被调用」。
READ_ONLY_ALLOWED = {
    "read_file", "list_dir", "web_fetch", "add", "multiply",
}

# 写类工具：只读模式下必须拒绝
WRITE_TOOLS = {"write_file", "edit_file", "apply_patch"}

# 执行类工具：只读模式下必须拒绝
EXEC_TOOLS = {"run_shell"}


def readonly_guard(permission_labels: Optional[List[str]] = None) -> Guard:
    """只读权限下禁止写入与执行。

    permission 是文案（如「只读」「Read only」），这里做包含匹配，
    避免因为前端文案微调（大小写/中英文）而漏掉守卫。
    """
    labels = [s.lower() for s in (permission_labels or ["只读", "read only", "read-only"])]

    def guard(ctx: GuardContext) -> Optional[str]:
        perm = (ctx.permission or "").lower()
        if not any(label in perm for label in labels):
            return None                      # 不是只读模式，弃权
        if ctx.tool in WRITE_TOOLS or ctx.tool in EXEC_TOOLS:
            return f"只读权限下不允许调用 {ctx.tool}"
        return None

    guard.__name__ = "readonly"
    return guard


def no_network_guard(tools: set[str], *, reason: str = "") -> Guard:
    """在需要断网的环境里禁用联网工具（守卫版，不可被审批推翻）。"""
    blocked = {t.strip() for t in tools if t and t.strip()}

    def guard(ctx: GuardContext) -> Optional[str]:
        if ctx.tool in blocked:
            return reason or f"当前环境不允许调用联网工具 {ctx.tool}"
        return None

    guard.__name__ = "no_network"
    return guard


def path_guard(checker: Callable[[str], Optional[str]]) -> Guard:
    """路径类守卫：把具体的路径校验交给 checker。

    checker 返回拒绝原因则拒绝。只对带 path 参数的工具生效，
    其它工具直接弃权——守卫只该管自己关心的事。
    """
    def guard(ctx: GuardContext) -> Optional[str]:
        path = ctx.args.get("path")
        if not isinstance(path, str) or not path:
            return None
        return checker(path)

    guard.__name__ = "path"
    return guard


def env_guard(*, allow_shell: bool = True) -> Guard:
    """按环境变量收紧：PLEXUS_GUARD_NO_SHELL=1 时禁掉所有执行类工具。

    这是「部署侧不变式」：一旦运维设了这个变量，用户审批也解不开，
    因为守卫排在审批之后。
    """
    def guard(ctx: GuardContext) -> Optional[str]:
        if not allow_shell and ctx.tool in EXEC_TOOLS:
            return "部署策略禁止执行 shell 命令"
        return None

    guard.__name__ = "env_shell"
    return guard


def default_guards(*, permission: str = "") -> GuardChain:
    """按环境变量组装默认守卫链。

    - PLEXUS_GUARD_NO_SHELL=1  → 禁掉执行类工具（部署侧不变式）
    - PLEXUS_GUARD_NO_NETWORK  → 逗号分隔的联网工具名，禁止调用
    - 只读权限                 → 由 readonly_guard 兜住（按 permission 判定）
    """
    chain = GuardChain()

    if os.getenv("PLEXUS_GUARD_NO_SHELL", "0") == "1":
        chain.add(env_guard(allow_shell=False), name="no_shell")

    net = {n.strip() for n in os.getenv("PLEXUS_GUARD_NO_NETWORK", "").split(",") if n.strip()}
    if net:
        chain.add(no_network_guard(net), name="no_network")

    chain.add(readonly_guard(), name="readonly")
    return chain


__all__ = [
    "Guard",
    "GuardContext",
    "GuardChain",
    "READ_ONLY_ALLOWED",
    "WRITE_TOOLS",
    "EXEC_TOOLS",
    "readonly_guard",
    "no_network_guard",
    "path_guard",
    "env_guard",
    "default_guards",
]