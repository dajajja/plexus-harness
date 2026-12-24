 # -*- coding: utf-8 -*-
"""
policy.py —— 工具调用前的策略门（对齐 DSH 的 tools/pre-execute waterfall）

DSH 的工具水线顺序是：
    tools/pre-execute（可扩展 allow/deny/ask 门）
      → 单调守卫（不可重排）
      → tools/execute（超时/重试/metrics 环绕包装）
      → tools/post-execute（检查/替换结果）
      → finalizeContent → tools/result（只观察的通知）

本模块只负责第一段。它和沙箱是两件事：
  - 沙箱管「这个进程在 OS 上能碰到什么文件」（modes/backends/runner）
  - 策略门管「这一次调用要不要放行」，是可插拔、可重排的决策

决策模型（与 DSH 的 PreToolDecision 一一对应）：
    allow        —— 本层没有拒绝，继续交给下一层
    deny(reason) —— 拒绝，工具主体不执行，把原因回给模型
    ask(reason)  —— 需要外部决定（人工审批）；没有审批服务时降级为 deny

监听器返回 None 等价于 DSH 的 next()：我没意见，交给下一个监听器。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

# 决策类型常量
ALLOW = "allow"
DENY = "deny"
ASK = "ask"

_KINDS = (ALLOW, DENY, ASK)


@dataclass(frozen=True)
class PreToolDecision:
    """一次调用的前置决策（对应 DSH 的 PreToolDecision）。"""
    kind: str = ALLOW
    reason: str = ""

    def __post_init__(self) -> None:
        if self.kind not in _KINDS:
            raise ValueError(f"未知的决策类型: {self.kind!r}（只允许 {_KINDS}）")

    @classmethod
    def allow(cls) -> "PreToolDecision":
        return cls(kind=ALLOW)

    @classmethod
    def deny(cls, reason: str) -> "PreToolDecision":
        return cls(kind=DENY, reason=reason or "策略拒绝")

    @classmethod
    def ask(cls, reason: str = "") -> "PreToolDecision":
        return cls(kind=ASK, reason=reason)


@dataclass
class PreExecuteContext:
    """策略门拿到的上下文（只读，监听器不应改工具参数）。"""
    tool: str
    args: Dict[str, Any] = field(default_factory=dict)
    session_id: str = ""
    permission: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)


# 监听器：返回 PreToolDecision，或 None（= next()，交给下一个）
PolicyListener = Callable[[PreExecuteContext], Optional[PreToolDecision]]


@dataclass
class _Entry:
    listener: PolicyListener
    name: str
    order: int


class PreExecuteChain:
    """可重排的策略 waterfall。

    order 小的先执行；同 order 按注册顺序。任一监听器给出 allow/deny/ask 就短路。
    与 DSH 一致：`ask` 在没有审批服务时降级为 `deny`，绝不静默放行。
    """

    def __init__(self, listeners: Optional[List[PolicyListener]] = None) -> None:
        self._entries: List[_Entry] = []
        for listener in listeners or []:
            self.add(listener)

    def add(self, listener: PolicyListener, *, name: str = "", order: int = 0) -> None:
        """注册一个监听器。name 用于审计；重复 listener 会被忽略。"""
        if any(e.listener is listener for e in self._entries):
            return
        self._entries.append(_Entry(listener=listener,
                                    name=name or getattr(listener, "__name__", "policy"),
                                    order=int(order)))
        self._entries.sort(key=lambda e: e.order)

    def listeners(self) -> List[str]:
        return [e.name for e in self._entries]

    def evaluate(self, ctx: PreExecuteContext, *,
                 approval_available: bool) -> PreToolDecision:
        """跑完整条 waterfall，返回最终决策（永不抛异常）。

        - 监听器抛异常：视为 deny（策略出错时宁可拒绝，也不能误放行）
        - ask 且没有审批服务：降级为 deny（对齐 DSH）
        - 全部返回 None：allow
        """
        for entry in self._entries:
            try:
                decision = entry.listener(ctx)
            except Exception as exc:  # noqa: BLE001 - 策略异常不能崩主循环
                return PreToolDecision.deny(f"策略 {entry.name} 执行出错: {exc}")
            if decision is None:
                continue
            if decision.kind == ASK and not approval_available:
                # DSH: missing approval support turns `ask` into denial
                return PreToolDecision.deny(
                    decision.reason or "需要人工审批，但当前没有可用的审批服务"
                )
            return decision
        return PreToolDecision.allow()


# --------------------------------------------------------------------------- #
# 内置监听器
# --------------------------------------------------------------------------- #

def approval_listener(tools: set[str], *,
                      question: str = "") -> PolicyListener:
    """高风险工具转人工审批：命中 tools 集合就返回 ask。"""
    watched = {t.strip() for t in tools if t and t.strip()}

    def listener(ctx: PreExecuteContext) -> Optional[PreToolDecision]:
        if ctx.tool in watched:
            return PreToolDecision.ask(
                question or f"模型请求执行工具 {ctx.tool}，是否允许？"
            )
        return None

    listener.__name__ = "approval"
    return listener


def deny_listener(tools: set[str], reason: str = "") -> PolicyListener:
    """硬拒绝某些工具（例如上线后禁用某类能力）。"""
    blocked = {t.strip() for t in tools if t and t.strip()}

    def listener(ctx: PreExecuteContext) -> Optional[PreToolDecision]:
        if ctx.tool in blocked:
            return PreToolDecision.deny(reason or f"工具 {ctx.tool} 已被策略禁用")
        return None

    listener.__name__ = "deny"
    return listener


def default_pre_execute_chain(*, hitl_tools: Optional[set[str]] = None,
                              deny_tools: Optional[set[str]] = None
                              ) -> PreExecuteChain:
    """按环境变量组装默认策略链（保持 PLEXUS_HITL 开关语义）。

    - PLEXUS_HITL=0        → 不挂审批监听器（直接放行）
    - PLEXUS_HITL_TOOLS    → 需要人工审批的工具名，默认 run_shell,write_file
    - PLEXUS_DENY_TOOLS    → 强制禁用的工具名（可选）
    """
    chain = PreExecuteChain()

    blocked = deny_tools
    if blocked is None:
        raw = os.getenv("PLEXUS_DENY_TOOLS", "")
        blocked = {n.strip() for n in raw.split(",") if n.strip()}
    if blocked:
        chain.add(deny_listener(blocked), name="deny", order=0)

    if hitl_tools is None:
        if os.getenv("PLEXUS_HITL", "1") == "0":
            hitl_tools = set()
        else:
            hitl_tools = {
                n.strip()
                for n in os.getenv("PLEXUS_HITL_TOOLS", "run_shell,write_file").split(",")
                if n.strip()
            }
    if hitl_tools:
        chain.add(approval_listener(hitl_tools), name="approval", order=1)

    return chain


__all__ = [
    "ALLOW",
    "DENY",
    "ASK",
    "PreToolDecision",
    "PreExecuteContext",
    "PolicyListener",
    "PreExecuteChain",
    "approval_listener",
    "deny_listener",
    "default_pre_execute_chain",
]