# -*- coding: utf-8 -*-
"""
graph.py —— 主循环 Harness（基于 LangGraph StateGraph）

核心是 ReAct 闭环：思考(agent) -> 行动(tools) -> 观察 -> 再思考 -> 结论(final)。
LangGraph 用图把节点和条件边描述出来，天然支持 checkpoint 断点续跑（P3 接入）。

节点：
  agent —— 调模型推理；若模型返回工具调用，则转 tools，否则转 final
  tools —— 依次执行模型请求的工具，结果写回 messages（观察）
  final —— 提取最终结论文本

硬上限：max_steps 步后强制进 final（防失控）。
"""
from __future__ import annotations
import asyncio
import os
from dataclasses import replace
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Tuple

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph

from ..context.manager import ContextManager
from ..model.messages import lc_to_message
from ..model.provider import ModelProvider
from ..tools.concurrency import PlannedCall, plan, run_ordered
from ..tools.executor import ToolExecutor
from ..tools.guards import GuardChain, GuardContext, default_guards
from ..tools.outcome import ToolOutcome, denied, aborted, failed
from ..tools.post_execute import (
    FinalizerRegistry,
    PostExecuteChain,
    default_post_execute_chain,
)
from ..tools.policy import (
    ASK,
    DENY,
    PreExecuteChain,
    PreExecuteContext,
    default_pre_execute_chain,
)
from .events import AgentEvent
from .prompt import SYSTEM_PROMPT
from .state import AgentState, merge_usage


def _as_tool_call(obj: Any, tools_map: Dict[str, BaseTool]) -> Dict[str, Any] | None:
    """把一个 JSON 对象识别成工具调用；不是工具调用就返回 None。"""
    import json as _json
    import uuid as _uuid

    if not isinstance(obj, dict):
        return None
    name = obj.get("name") or obj.get("tool")
    args = obj.get("arguments", obj.get("args", obj.get("parameters")))
    fn = obj.get("function")            # OpenAI 风格：{"function": {"name": ..., "arguments": ...}}
    if isinstance(fn, dict):
        name = fn.get("name") or name
        args = fn.get("arguments", args)
    if not isinstance(name, str) or name not in tools_map:
        return None
    if isinstance(args, str):
        try:
            args = _json.loads(args)
        except Exception:
            return None
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return None
    return {"name": name, "args": args, "id": f"call_{_uuid.uuid4().hex[:8]}"}


def _parse_text_tool_calls(content: str, tools_map: Dict[str, BaseTool]) -> List[Dict[str, Any]]:
    """从模型输出的文本里解析工具调用 JSON。

    部分本地模型（deepseek-r1 系、qwen2.5-coder 等）在 Ollama 下不走原生
    tool_calls，而是把调用写成 ```json {"name": ..., "arguments": {...}}``` 文本。
    不解析的话工具永远不执行，这段 JSON 还会留在历史里被模型反复模仿。
    """
    import json as _json
    import re as _re

    text = (content or "").strip()
    if not text:
        return []
    candidates = [b.strip() for b in _re.findall(r"```(?:json|JSON)?\s*(.*?)```", text, _re.S)]
    candidates.append(text)
    for cand in candidates:
        calls: List[Dict[str, Any]] = []
        depth = 0
        start = -1
        for i, ch in enumerate(cand):
            if ch == "{":
                if depth == 0:
                    start = i
                depth += 1
            elif ch == "}" and depth:
                depth -= 1
                if depth == 0 and start >= 0:
                    try:
                        obj = _json.loads(cand[start:i + 1])
                    except Exception:
                        start = -1
                        continue
                    call = _as_tool_call(obj, tools_map)
                    if call:
                        calls.append(call)
                    start = -1
        if calls:
            return calls
    return []


def _expand_latest_attachments(msgs: List[Any]) -> List[Any]:
    """把最近一条带附件标记的 HumanMessage 展开成多模态内容（仅本次模型调用）。

    附件元数据（路径/名称/类型）保存在 HumanMessage.additional_kwargs 里，
    不把 base64 写进 state / checkpoint；每次调模型时按需编码，图片有缓存。
    只展开最近一条，避免旧图片在每一轮里重复塞进上下文。
    """
    from ..model.attachments import build_user_content

    idx = -1
    for i in range(len(msgs) - 1, -1, -1):
        m = msgs[i]
        if isinstance(m, HumanMessage) and (getattr(m, "additional_kwargs", None) or {}).get(
            "plexus_attachments"
        ):
            idx = i
            break
    if idx < 0:
        return msgs
    msg = msgs[idx]
    atts = msg.additional_kwargs.get("plexus_attachments") or []
    content = build_user_content(str(msg.content or ""), atts)
    if isinstance(content, str):
        return msgs
    expanded = list(msgs)
    extra = {
        k: v for k, v in (msg.additional_kwargs or {}).items()
        if k != "plexus_attachments"
    }
    expanded[idx] = HumanMessage(content=content, additional_kwargs=extra)
    return expanded


def create_harness(
    model: ModelProvider,
    tools: List[BaseTool],
    *,
    max_steps: int = 8,
    checkpointer: Any = None,
    system_prompt: str = "",
    hitl: Any = None,
    session_id: str = "",
    context_storage: Any = None,
    tool_executor: ToolExecutor | None = None,
    pre_execute: PreExecuteChain | None = None,
    guards: GuardChain | None = None,
    post_execute: PostExecuteChain | None = None,
    finalizers: FinalizerRegistry | None = None,
    on_result: Callable[[ToolOutcome], None] | None = None,
    permission: str = "",
) -> Any:
    """构建并编译一个 ReAct 主循环图。

    - model        : 模型插件（LangChainModel）
    - tools        : LangChain 工具列表（@tool 生成）
    - max_steps    : 最大推理/工具循环步数
    - checkpointer : LangGraph 检查点（传入 sqlite/memory saver 即支持断点续跑）
    - hitl         : HITLManager；传入后 run_shell / write_file 执行前会挂起等人工批准
    - session_id   : 审批按会话隔离（多个会话并发时互不串台）
    - context_storage: 长对话外置存储；传入后被窗口裁掉的历史会归档并可召回
    - tool_executor: 工具执行水线（超时/重试/metrics）；不传则按环境变量建一个默认的
    - pre_execute  : tools/pre-execute 策略链（allow/deny/ask）；不传则按环境变量建默认链
    - guards       : 单调守卫链（不可重排、不可被审批推翻）；不传则按环境变量建默认链
    - post_execute : tools/post-execute 后置链（替换内容/block/附上下文）；不传则用默认链
    - finalizers   : 按工具登记的 finalizeContent；不传则只用默认「保证非空」实现
    - on_result    : tools/result 观察钩子（只读，拿到的是不可变权威结果）
    - permission   : 权限级别文案，透传给策略监听器（便于按权限差异化决策）
    返回已 compile 的 LangGraph 图。
    """
    prompt_text = system_prompt or SYSTEM_PROMPT
    tools_map: Dict[str, BaseTool] = {t.name: t for t in tools}

    # ---- 工具执行水线：超时 / 重试 / metrics ----
    # 调用方可以传自定义 executor（带 metrics 上报）；不传就用环境变量默认配置。
    executor = tool_executor or ToolExecutor()

    # ---- 上下文预算：按模型窗口算，而不是固定条数 ----
    # PLEXUS_CONTEXT_WINDOW 可显式覆盖（云端模型窗口通常比默认 8192 大）；
    # PLEXUS_CONTEXT_BUDGET 直接给绝对预算；否则用窗口 × 比例（默认 0.6）。
    context_window = int(os.getenv("PLEXUS_CONTEXT_WINDOW", "0") or 0) or int(
        getattr(model, "context_window", 8192) or 8192
    )
    budget_override = int(os.getenv("PLEXUS_CONTEXT_BUDGET", "0") or 0)
    context_budget = budget_override or int(
        context_window * float(os.getenv("PLEXUS_CONTEXT_RATIO", "0.6"))
    )
    context_manager = ContextManager(max_tokens=context_budget, storage=context_storage)
    archived_keys: set[str] = set()

    # ---- tools/pre-execute：可重排的策略 waterfall（allow / deny / ask）----
    # 与沙箱分工：沙箱管 OS 级文件系统隔离，这里管「这一次调用要不要放行」。
    # 没传 hitl 时不挂审批监听器：子 Agent 这类无审批服务的运行若挂了审批，
    # 所有 ask 都会按 DSH 语义降级成 deny，反而把 run_shell 全禁掉。
    if pre_execute is not None:
        policy_chain = pre_execute
    elif hitl is not None:
        policy_chain = default_pre_execute_chain()
    else:
        policy_chain = default_pre_execute_chain(hitl_tools=set())
    hitl_timeout = float(os.getenv("PLEXUS_HITL_TIMEOUT", "300"))

    # ---- 单调守卫：不可重排、不可被审批推翻的最后一道门 ----
    # 与策略链的区别：策略链可重排、后注册者可推翻前者的决策；
    # 守卫只收紧不放松，且排在审批之后——用户批准也解不开守卫的拒绝。
    guard_chain = guards if guards is not None else default_guards(permission=permission)

    # ---- tools/post-execute + finalizeContent：结果的后置收敛 ----
    # 后置链可替换展示内容；finalizer 保证内容层最后一道不变式（非空）。
    # tools/result 只观察不可变权威结果，不能改写它。
    post_chain = post_execute if post_execute is not None else default_post_execute_chain(
        int(os.getenv("PLEXUS_TOOL_RESULT_CHARS", "4000"))
    )
    finalizer_registry = finalizers if finalizers is not None else FinalizerRegistry()

    # ---- 节点 1：思考（调模型）----
    async def agent_node(state: AgentState) -> Dict[str, Any]:
        # 把用户输入注入消息列表（只注入一次）；state 里存的是 LangChain 消息
        lc_msgs = list(state.get("messages", []))
        # 每轮都用当前系统提示词重建：checkpoint 里的会话记忆会留着上一轮的
        # SystemMessage（旧模型名、旧提示词），只注入一次会让切换模型后它仍自称旧模型。
        lc_msgs = [SystemMessage(content=prompt_text)] + [
            m for m in lc_msgs if not isinstance(m, SystemMessage)
        ]
        # 清空历史 AIMessage 的文字回复，只保留 tool_calls —— 避免旧回复的长文本
        # 分散小模型注意力，让它聚焦在最新的工具结果上。
        _stripped = []
        for m in lc_msgs:
            if isinstance(m, AIMessage) and getattr(m, "tool_calls", None):
                _stripped.append(AIMessage(content="", tool_calls=m.tool_calls))
            elif isinstance(m, AIMessage) and _parse_text_tool_calls(
                    str(getattr(m, "content", "") or ""), tools_map):
                # 历史里没真正执行过的"文本工具调用"：丢掉，否则模型会一直模仿这段 JSON
                continue
            else:
                _stripped.append(m)
        # 历史里只留最近一条文字回答，更早的全部丢掉：7B 模型会逐字复读旧回答
        # （表现为每轮开头先重念上一轮的结论）。保留一条是为了维持 Human/AI 交替，
        # 连续多条 HumanMessage 会让模型答错对象；旧回答仍完整留在会话日志里。
        _text_idxs = [
            _i for _i, _m in enumerate(_stripped)
            if isinstance(_m, AIMessage) and not getattr(_m, "tool_calls", None)
            and str(getattr(_m, "content", "") or "").strip()
        ]
        _keep_idx = _text_idxs[-1] if _text_idxs else -1
        lc_msgs = [
            _m for _i, _m in enumerate(_stripped)
            if _i == _keep_idx or not (isinstance(_m, AIMessage)
                                       and not getattr(_m, "tool_calls", None)
                                       and str(getattr(_m, "content", "") or "").strip())
        ]
        # ---- 历史窗口裁剪（token 预算 + 工具配对保护）----
        # 长历史全量塞给小模型会被"复读"，但按固定 16 条裁剪会误伤：
        # 云端模型窗口更大、工具调用链更长时都不合适。这里按 token 预算从新到旧保留，
        # 并把 AI(tool_calls) + ToolMessage 视为不可拆的整块。
        lc_msgs, dropped = context_manager.split_lc(lc_msgs, max_tokens=context_budget)
        archive_key = ""
        if dropped and context_storage is not None:
            import hashlib as _hashlib
            import json as _json

            fingerprint_src = _json.dumps([
                {
                    "type": type(m).__name__,
                    "content": getattr(m, "content", ""),
                    "tool_calls": getattr(m, "tool_calls", None),
                    "tool_call_id": getattr(m, "tool_call_id", None),
                }
                for m in dropped
            ], ensure_ascii=False, default=str, sort_keys=True)
            digest = _hashlib.sha1(fingerprint_src.encode("utf-8")).hexdigest()[:16]
            archive_key = f"{session_id or 'default'}:{digest}"
            if archive_key not in archived_keys:
                try:
                    await context_manager.externalize_lc(dropped, archive_key)
                    archived_keys.add(archive_key)
                    print(f"   [context] 已外置 {len(dropped)} 条历史 -> ctx:{archive_key}")
                except Exception as exc:  # noqa: BLE001 - 归档失败不应中断本轮
                    archive_key = ""
                    print(f"   [context] 外置失败（本轮继续）: {exc}")
            if archive_key:
                # 只在本轮模型调用里注入提示，不写回 state/checkpoint。
                lc_msgs = [
                    lc_msgs[0],
                    SystemMessage(content=(
                        f"[上下文归档] 较早的 {len(dropped)} 条消息已归档，key={archive_key}。"
                        f"需要时调用 recall_context(key=\"{archive_key}\") 召回。"
                    )),
                    *lc_msgs[1:],
                ]
        print(f"   SYSTEM_PROMPT 字数={len(prompt_text)}")
        for i, m in enumerate(lc_msgs):
            content_preview = str(getattr(m, 'content', ''))[:80]
            print(f"   msg[{i}] type={type(m).__name__} content={content_preview!r}")
        # 附件直达模型：最近一条带附件的用户消息展开为多模态内容
        lc_msgs = _expand_latest_attachments(lc_msgs)
        # 统一转回内部 ChatMessage 再交给模型插件
        chat_msgs = [lc_to_message(m) for m in lc_msgs]
        # 绑定工具 schema，让模型知道有哪些工具可用
        resp = await model.chat(chat_msgs, tools=tools)
        usage_total: Dict[str, Any] = dict(resp.usage or {})
        lc_msg = resp.message.to_lc()
        # 模型没走原生 tool_calls，但文本里写了调用 JSON：兜底解析成真正的工具调用
        if not getattr(lc_msg, "tool_calls", None):
            _fallback_calls = _parse_text_tool_calls(str(lc_msg.content or ""), tools_map)
            if _fallback_calls:
                lc_msg = AIMessage(content="", tool_calls=_fallback_calls)
        # 复读兜底：模型把历史回答整段抄进本轮输出（小模型常见），
        # 这里把与历史逐字重复的部分删掉，避免界面上反复出现同一句话。
        _prev_texts = [
            str(getattr(_m, "content", "") or "").strip()
            for _m in lc_msgs
            if isinstance(_m, AIMessage) and not getattr(_m, "tool_calls", None)
        ]
        _cur = str(lc_msg.content or "")
        if _cur.strip() and _prev_texts:
            _cleaned = _cur
            for _p in _prev_texts:
                if _p and _p in _cleaned:
                    _cleaned = _cleaned.replace(_p, "")
            _cleaned = _cleaned.strip()
            if _cleaned != _cur.strip():
                lc_msg = AIMessage(content=_cleaned,
                                   tool_calls=list(getattr(lc_msg, "tool_calls", None) or []))
        # 空回复兜底：模型想调未授权的工具时，本地小模型常常直接返回空内容。
        # 催一次，让它要么回答，要么明确说权限不够 —— 否则整轮界面一片空白。
        if not getattr(lc_msg, "tool_calls", None) and not str(lc_msg.content or "").strip():
            from ..model.messages import ChatMessage as _CM
            _nudge = _CM(role="user", content=(
                "请直接回答上面这条消息的问题，不要复述之前的回答，不要返回空内容。"
                "只有当前问题确实需要某个未授权的工具时，才说明权限不足。"
            ))
            _resp2 = await model.chat(chat_msgs + [_nudge], tools=tools)
            _lc2 = _resp2.message.to_lc()
            if getattr(_lc2, "tool_calls", None) or str(_lc2.content or "").strip():
                lc_msg = _lc2
                usage_total = merge_usage(usage_total, _resp2.usage)
        print(f"   模型返回: tool_calls={lc_msg.tool_calls}")
        print(f"   模型返回: content={str(lc_msg.content)[:120]!r}")
        return {"messages": [lc_msg], "step": state.get("step", 0) + 1,
                "usage": usage_total}

    # ---- 节点 2：行动（执行工具）----
    async def tools_node(state: AgentState) -> Dict[str, Any]:
        last = state["messages"][-1]          # 上一轮模型的 AIMessage
        results = []
        extra_image_msgs: List[HumanMessage] = []

        def publish(outcome: ToolOutcome) -> ToolMessage:
            """把权威结果发布成 ToolMessage。

            对齐 DSH：一次调用只发布一个结果。这里统一做三段后置处理——
            post-execute（替换内容）→ finalizeContent（最后不变式）→ tools/result（只观察）。
            任何一条分支（拒绝 / 审批未通过 / 未知工具 / 超时 / 失败）都走这里，
            不允许各自拼字符串。
            """
            settled = post_chain.run(outcome)
            settled = finalizer_registry.finalize(settled)
            if on_result is not None:
                try:
                    on_result(settled)      # 只观察：拿到的是不可变结果，不能改写
                except Exception:           # noqa: BLE001 - 观察钩子出错不能影响主循环
                    pass
            return ToolMessage(
                content=settled.content,
                tool_call_id=settled.tool_call_id,
                additional_kwargs={"status": settled.status, **settled.to_meta()},
                status="success" if settled.ok else "error",
            )

        # ---- 阶段一：前置门（策略 / 审批 / 守卫），严格串行 ----
        # 这一段不并发，理由是：审批要等用户交互，策略监听器可能依赖共享状态，
        # 并发化只会引入难以推理的交错。DSH 的并发主张针对的是「工具主体」。
        # 前置阶段就短路的调用不进执行队列，直接占据自己的结果槽位。
        #
        # 用 (idx, tc, kind) 元组贯穿全程：idx 是它在模型 tool_calls 里的原始位置，
        # 不能事后用 tool_calls.index(tc) 反查——dict 是按值比较的，
        # 两个参数完全相同的调用会都命中第一个，索引就错乱了。
        early: Dict[int, ToolOutcome] = {}      # 位置 -> 已确定的结果
        pending: List[Tuple[int, Dict[str, Any], str]] = []
        for idx, tc in enumerate(last.tool_calls):
            if tools_map.get(tc["name"]) is None:
                early[idx] = failed(tc["name"], "未知工具", tool_call_id=tc["id"],
                                    content=f"[未知工具: {tc['name']}]")
                continue
            # 策略链只跑一次：它的判定结果要同时用于放行判断和后续守卫的
            # approved 标记，重复执行既浪费也可能因监听器有副作用而不一致。
            decision = policy_chain.evaluate(
                PreExecuteContext(
                    tool=tc["name"], args=tc["args"] or {},
                    session_id=session_id, permission=permission,
                ),
                approval_available=hitl is not None,
            )
            if decision.kind == DENY:
                early[idx] = denied(tc["name"], decision.reason,
                                    tool_call_id=tc["id"])
                continue
            pending.append((idx, tc, decision.kind))

        # 审批串行等待：一次只让用户面对一个问题，避免弹窗互相打断。
        after_approval: List[Tuple[int, Dict[str, Any], str]] = []
        for idx, tc, kind in pending:
            if kind != ASK:
                after_approval.append((idx, tc, kind))
                continue
            # 策略链已保证 ask 只在有审批服务时出现；这里再兜一层，
            # 避免有人传了自定义链却没传 hitl，导致 AttributeError。
            if hitl is None:
                early[idx] = denied(
                    tc["name"], "需要人工审批，但当前没有可用的审批服务",
                    tool_call_id=tc["id"],
                )
                continue
            approval = hitl.ask(
                f"模型请求执行工具 {tc['name']}，是否允许？",
                tool=tc["name"], args=tc["args"], session_id=session_id,
            )
            verdict = await hitl.wait(approval.id, timeout=hitl_timeout)
            if verdict != "allowed":
                if verdict == "denied":
                    reason = "用户拒绝执行"
                elif verdict == "timeout":
                    reason = "审批超时，已按拒绝处理"
                else:
                    reason = f"审批未通过（{verdict}）"
                early[idx] = aborted(tc["name"], reason, tool_call_id=tc["id"])
                continue
            after_approval.append((idx, tc, kind))

        # 单调守卫：排在审批之后、执行之前。
        # 审批是「这一次要不要做」的一次性许可，不是「解除系统不变式」的通行证；
        # 所以即便用户刚刚批准，守卫依然可以拒绝，且无人能推翻。
        executable: List[Tuple[int, Dict[str, Any]]] = []
        for idx, tc, kind in after_approval:
            guard_denials = guard_chain.check(GuardContext(
                tool=tc["name"], args=tc["args"] or {},
                session_id=session_id, permission=permission,
                approved=(kind == ASK),
            ))
            if guard_denials:
                early[idx] = denied(tc["name"], "；".join(guard_denials),
                                    tool_call_id=tc["id"])
                continue
            executable.append((idx, tc))

        # ---- 阶段二：工具主体，可并发（DSH 的 executionMode 分组）----
        # 读类工具并发跑；写类 / 执行类 / 未知工具独占。
        # 并发只发生在这一段，结果仍按调用顺序提交（见 run_ordered）。
        # indices 传原始位置：前置阶段短路的调用不在队列里，不能按队列下标编号。
        planned = plan([tc for _, tc in executable], tools_map,
                       indices=[idx for idx, _ in executable])

        async def body(item: PlannedCall) -> ToolOutcome:
            tc = item.call
            tool = tools_map.get(tc["name"])
            try:
                outcome = await executor.execute_outcome(tool, tc["name"], tc["args"])
            except Exception as exc:      # executor 理论上不抛，兜底防图节点崩溃
                return failed(tc["name"], str(exc), tool_call_id=tc["id"])
            return replace(outcome, tool=tc["name"], tool_call_id=tc["id"])

        executed = await run_ordered(planned, body)

        # ---- 阶段三：后置处理 + 发布，严格按调用顺序 ----
        # 把前置阶段的终止性结果与执行结果按原位置合并，再逐条走
        # post-execute → finalizeContent → tools/result → ToolMessage。
        # 这一段不并发：tools/result 观察钩子与前端事件都要求顺序确定。
        by_index: Dict[int, ToolOutcome] = dict(early)
        for item, outcome in zip(planned, executed):
            if isinstance(outcome, Exception):
                outcome = failed(item.name, str(outcome),
                                 tool_call_id=item.tool_call_id)
            by_index[item.index] = outcome

        for idx, tc in enumerate(last.tool_calls):
            outcome = by_index.get(idx)
            if outcome is None:
                outcome = failed(tc["name"], "调用未产出结果",
                                 tool_call_id=tc["id"])
            out_str = outcome.content
            # 图片文件：read_file 返回 __IMAGE_FILE__:path，这里转成多模态 HumanMessage
            if out_str.startswith("__IMAGE_FILE__:"):
                from pathlib import Path as _P
                from ..model.attachments import attachment_kind, build_attachment_parts
                img_path = _P(out_str.split(":", 1)[1])
                try:
                    att = [{
                        "path": str(img_path),
                        "name": img_path.name,
                        "kind": attachment_kind(img_path),
                    }]
                    extra_image_msgs.append(HumanMessage(content=build_attachment_parts(att)))
                    out_str = f"图片 {img_path.name} 已压缩并作为多模态消息加载，请直接观察图片内容。"
                except Exception as exc:
                    results.append(publish(failed(tc["name"], str(exc),
                                                  tool_call_id=tc["id"])))
                    continue
            # 保留水线给出的状态（ok / error / timeout），只替换可能被改写的内容。
            results.append(publish(outcome.with_content(out_str)))
        results.extend(extra_image_msgs)
        return {"messages": results}

    # ---- 节点 3：收尾（提取结论）----
    async def final_node(state: AgentState) -> Dict[str, Any]:
        last = state["messages"][-1]
        text = str(getattr(last, "content", "") or "").strip()
        if text:
            # 模型自己给了文字结论：照原样收尾（这段通常已经作为 thinking 流过前端了）
            return {"final": text, "final_fallback": False}
        # 没有文字可收尾（典型：步数用尽时最后一条消息只带工具调用）→ 给一句明确的兜底。
        # 否则前端只会看到"跑着跑着不动了"，什么都说明不了。
        calls = list(getattr(last, "tool_calls", None) or [])
        capped = state.get("step", 0) >= state["max_steps"]
        if calls:
            names = "、".join(str(c.get("name")) for c in calls)
            reason = (f"已达本轮最大步数（{state['max_steps']}）"
                      if capped else "模型没有给出文字结论")
            return {"final": f"（{reason}，已强制收尾；最后一次工具调用：{names}）",
                    "final_fallback": True}
        return {"final": "（本轮没有产出文字结论）", "final_fallback": True}

    # ---- 条件边：走 tools 还是 final ----
    def route(state: AgentState) -> str:
        if state.get("step", 0) >= state["max_steps"]:
            return "final"                      # 超步数，强制收尾
        last = state["messages"][-1]
        return "tools" if getattr(last, "tool_calls", None) else "final"

    g = StateGraph(AgentState)
    g.add_node("agent", agent_node)
    g.add_node("tools", tools_node)
    g.add_node("final", final_node)

    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", route, {"tools": "tools", "final": "final"})
    g.add_edge("tools", "agent")
    g.add_edge("final", END)

    return g.compile(checkpointer=checkpointer)


class HarnessLoop:
    """主循环的可运行封装：把图运行结果转成流式 AgentEvent。

    用法：
        loop = HarnessLoop(graph)
        async for ev in loop.run("帮我算 2+3"):
            print(ev.kind, ev.payload)
    """

    def __init__(self, graph: Any, *, max_steps: int = 8,
                 token_queue: Any = None) -> None:
        self.graph = graph
        self.max_steps = max_steps
        # 模型流式 token 的队列（LangChainModel.token_sink 往里 put）。
        # 图节点执行期间队列持续进 token，这里边等图状态边把 token 推给前端。
        self.token_queue = token_queue

    async def run(self, user_input: str, thread_id: str = "default",
                  history: Optional[List[Any]] = None,
                  attachments: Optional[List[dict]] = None) -> AsyncIterator[AgentEvent]:
        """执行一次任务，流式产出事件。

        thread_id 相同 = 同一会话；配合 checkpointer 实现多轮对话记忆。
        新用户输入作为 HumanMessage 追加到 messages 末尾，历史自动保留。
        history：没有 checkpoint 时从会话日志回灌的历史消息（只含 user/assistant 文本）。
        attachments：本轮附件元数据（path/name/kind）。只把路径写进 checkpoint，
        真正的内容（图片 base64 / 文本）在调模型前按需展开，避免撑爆状态。
        """
        from langchain_core.messages import HumanMessage
        new_msg = HumanMessage(content=user_input)
        if attachments:
            # additional_kwargs 会随 checkpoint 持久化（只含路径元数据，很小）
            new_msg = HumanMessage(
                content=user_input,
                additional_kwargs={"plexus_attachments": list(attachments)},
            )
        initial: AgentState = {
            "input": user_input,
            "messages": list(history or []) + [new_msg],
            "model": "",
            "step": 0,
            "max_steps": self.max_steps,
            "references": [],
            "final": "",
            "usage": {},
        }
        config = {"configurable": {"thread_id": thread_id}}

        # 第一次快照包含 checkpointer 里的历史 + 本轮新输入。seen 若从 0 开始，
        # 每轮都会把历史回答当成本轮事件重播给前端（表现为界面反复出现旧回答）。
        # 从"本轮新输入之后"开始算：首帧只跳过最后一条（新 HumanMessage）。
        seen = -1
        final_text = ""
        final_fallback = False
        step = 0
        usage: Dict[str, Any] = {}
        streamed = ""       # 当前这次模型调用已经推给前端的文本

        def drain_tokens() -> str:
            nonlocal streamed
            parts: List[str] = []
            if self.token_queue is None:
                return ""
            while not self.token_queue.empty():
                text = self.token_queue.get_nowait()
                if isinstance(text, str) and text:
                    streamed += text
                    parts.append(text)
            # 一次轮询里的多个 token 合并成一条 SSE 事件：既保留流式观感，
            # 又避免每个 token 都写一条会话日志（长回答会把日志撑得很大）。
            return "".join(parts)

        agen = self.graph.astream(initial, config=config, stream_mode="values").__aiter__()
        next_task = asyncio.create_task(agen.__anext__())
        try:
            while True:
                # 模型正在生成时，token 会不断进队列：先推给前端，再等图状态。
                text = drain_tokens()
                if text:
                    yield AgentEvent("assistant", {"text": text}, step + 1)
                if not next_task.done():
                    await asyncio.sleep(0.02)
                    continue
                try:
                    state = next_task.result()
                except StopAsyncIteration:
                    break
                # 节点返回前可能还有几个 token 没排空
                text = drain_tokens()
                if text:
                    yield AgentEvent("assistant", {"text": text}, step + 1)

                msgs = state.get("messages", [])
                step = state.get("step", 0)
                usage = dict(state.get("usage") or usage)
                if seen < 0:
                    seen = max(0, len(msgs) - 1)
                for m in msgs[seen:]:
                    if isinstance(m, AIMessage):
                        has_tools = bool(getattr(m, "tool_calls", None))
                        content = str(getattr(m, "content", "") or "")
                        if content:
                            if streamed:
                                # 已经流式推过：只补推模型后处理新增的尾巴。
                                # 后处理（复读清理/兜底）可能把内容改短或改写，
                                # 这时不重发整段，避免界面上同一段出现两次。
                                if content.startswith(streamed):
                                    tail = content[len(streamed):]
                                    if tail:
                                        yield AgentEvent("assistant", {"text": tail}, step)
                            elif has_tools:
                                yield AgentEvent("thinking", {"text": content}, step)
                            else:
                                # 没走流式（PLEXUS_STREAM=0 / 供应商不支持）：
                                # 切成小段逐段推，模拟打字机流式
                                chunk_size = max(2, len(content) // 30)
                                for i in range(0, len(content), chunk_size):
                                    yield AgentEvent("assistant", {"text": content[i:i+chunk_size]}, step)
                                    await asyncio.sleep(0.02)
                        for tc in (m.tool_calls or []):
                            # call_id 是 tool_call 与 tool_result 的配对键（对齐 DSH 的
                            # tool/call → tool/result 事实）。没有它，日志就无法重建
                            # 严格配对的 AIMessage(tool_calls) + ToolMessage 历史。
                            yield AgentEvent("tool_call", {
                                "name": tc["name"], "args": tc["args"],
                                "call_id": str(tc.get("id") or ""),
                            }, step)
                        streamed = ""
                    elif isinstance(m, ToolMessage):
                        # 带上权威状态与元数据，前端据此区分成功/拒绝/超时/失败，
                        # 不必再去猜内容字符串。
                        _meta = dict(m.additional_kwargs or {})
                        _status = _meta.pop("status", "success" if getattr(m, "status", None) == "success" else "error")
                        yield AgentEvent("tool_result", {
                            "content": str(m.content),
                            "status": _status,
                            "call_id": str(getattr(m, "tool_call_id", "") or ""),
                            **{k: v for k, v in _meta.items() if k not in ("status", "ok")},
                        }, step)
                seen = len(msgs)
                if state.get("final"):
                    final_text = state["final"]
                    final_fallback = bool(state.get("final_fallback"))

                next_task = asyncio.create_task(agen.__anext__())
        finally:
            if not next_task.done():
                next_task.cancel()
                try:
                    await next_task
                except (asyncio.CancelledError, StopAsyncIteration):
                    pass
            try:
                await agen.aclose()
            except Exception:  # noqa: BLE001
                pass

        # 告诉上层"为什么停"：正常收尾 or 步数用尽被强制收尾
        status = "max_steps" if step >= self.max_steps else "final"
        yield AgentEvent("end", {"status": status, "text": final_text,
                                 "fallback": final_fallback, "usage": usage}, step)