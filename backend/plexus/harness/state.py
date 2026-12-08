# -*- coding: utf-8 -*-
"""
state.py —— 主循环的核心状态（AgentState）

随 LangGraph 状态图在节点间流动，是整个 Agent 的"黑板上写的东西"。
"""
from __future__ import annotations
from operator import add
from typing import Annotated, Any, Dict, List, TypedDict


def merge_usage(left: Dict[str, Any] | None,
                right: Dict[str, Any] | None) -> Dict[str, Any]:
    """把每一步的 token 用量累加成一个总数（LangGraph reducer）。"""
    out: Dict[str, Any] = dict(left or {})
    for key, value in (right or {}).items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[key] = int(out.get(key, 0) or 0) + int(value)
        else:
            out[key] = value
    return out


class AgentState(TypedDict):
    """LangGraph 图的状态 schema。
    - input    : 用户原始任务
    - messages : 与 LLM 的完整对话；Annotated[..., add] 表示追加而非覆盖，
                 （LangGraph reducer：保证消息随节点累积）
    - model    : 当前模型名（日志/审计用）
    - step / max_steps : 已执行步数 / 上限（防失控）
    - references : 已收集的引用（P4 深度研究用）
    - final    : 最终结论文本（final 节点写出）
    - final_fallback : 上一条是不是"没文字可用时的兜底说明"（前端据此决定要不要当正文显示）
    """
    input: str
    messages: Annotated[List[Any], add]
    model: str
    step: int
    max_steps: int
    references: List[Dict[str, Any]]
    final: str
    final_fallback: bool
    # 累计 token 用量：每一步 agent_node 返回本步 usage，reducer 负责相加
    usage: Annotated[Dict[str, Any], merge_usage]
