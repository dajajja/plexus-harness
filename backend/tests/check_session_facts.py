# -*- coding: utf-8 -*-
"""check_session_facts.py —— 对齐 DSH 的 tool/call + tool/result 会话事实自检。

DSH 的模型历史不单独存储，永远从事件日志**重新派生**（deriveMessages）。
本脚本验证本项目的日志也够格当唯一真相：

  1. tool_call / tool_result 事件带 call_id（配对键）；
  2. tool_result 落盘保存完整 content（会话事实），不是 300 字预览；
  3. _history_from_session_log 能从日志重建严格配对的
     AIMessage(tool_calls) + ToolMessage 序列；
  4. 有调用没结果的半截历史会被整组丢弃（否则供应商 400）；
  5. 崩溃修复补的合成 tool_result 带着原调用的 call_id，回放能配对。

不访问网络、不调真实模型。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

TMP = Path(tempfile.mkdtemp(prefix="plexus-facts-"))
WORKSPACE = TMP / "workspace"
WORKSPACE.mkdir()
os.environ["PLEXUS_SESSIONS_DIR"] = str(TMP / "sessions")
os.environ["PLEXUS_WORKSPACE"] = str(WORKSPACE)
os.environ["PLEXUS_HITL"] = "0"

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402

from plexus.session.log_store import SessionLogStore  # noqa: E402

FAILED = 0
PASSED = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global FAILED, PASSED
    if ok:
        PASSED += 1
    else:
        FAILED += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"   [{extra}]" if extra else ""))


def replay(store: SessionLogStore, sid: str, *, repair: bool = True) -> list:
    """独立实现一份最小 deriveMessages，只依赖日志内容。

    不直接调 app 里的私有函数：这里要证明的是「日志本身」够格当唯一真相，
    换一个消费者也能重建出同样的配对历史。

    repair=False 用于测试「修复不可用时的丢弃兜底」：生产路径默认 repair=True，
    孤儿调用会被合成收尾事件补平，永远走不到丢弃分支。
    """
    snap = store.load(sid, repair=repair)
    out: list = []
    buf: list[str] = []

    def flush() -> None:
        text = "".join(buf).strip()
        buf.clear()
        if text:
            out.append(AIMessage(content=text))

    for ev in snap.get("events") or []:
        kind = ev.get("kind")
        if kind == "user":
            flush()
            if str(ev.get("text") or ""):
                out.append(HumanMessage(content=str(ev.get("text") or "")))
        elif kind == "assistant":
            buf.append(str(ev.get("text") or ""))
        elif kind == "tool_call":
            cid = str(ev.get("call_id") or "")
            if not cid:
                continue
            call = {"name": str(ev.get("name") or ""), "args": {}, "id": cid}
            if out and isinstance(out[-1], AIMessage) and getattr(out[-1], "tool_calls", None):
                prev = out[-1]
                out[-1] = AIMessage(content=prev.content,
                                    tool_calls=list(prev.tool_calls) + [call])
            else:
                flush()
                out.append(AIMessage(content="", tool_calls=[call]))
        elif kind == "tool_result":
            flush()
            cid = str(ev.get("call_id") or "")
            if not cid:
                continue
            body = ev.get("content")
            if not isinstance(body, str) or not body:
                body = str(ev.get("text") or "")
            out.append(ToolMessage(content=body, tool_call_id=cid))
        else:
            flush()
    flush()

    answered = {str(m.tool_call_id) for m in out
                if isinstance(m, ToolMessage) and getattr(m, "tool_call_id", None)}
    kept = []
    for m in out:
        if isinstance(m, AIMessage) and getattr(m, "tool_calls", None):
            ids = [str(c.get("id") or "") for c in m.tool_calls]
            if not all(cid in answered for cid in ids):
                continue
        kept.append(m)
    live_ids = {str(c.get("id") or "") for m in kept if isinstance(m, AIMessage)
                for c in (getattr(m, "tool_calls", None) or [])}
    return [m for m in kept
            if not (isinstance(m, ToolMessage)
                    and str(getattr(m, "tool_call_id", "") or "") not in live_ids)]


def main() -> int:
    store = SessionLogStore(TMP / "sessions")
    sid = "facts-1"
    store.create("会话事实测试", session_id=sid)

    print("----- 1. call_id 与完整 content 落盘 -----")
    long_body = "X" * 1000 + "|TAIL"      # 超过 300 字预览上限，尾标用于校验未被截断
    store.append(sid, [
        {"kind": "user", "text": "帮我读文件", "step": 0},
        {"kind": "assistant", "text": "我先调用工具", "step": 1},
        {"kind": "tool_call", "text": "调用 read_file", "detail": "{'path': 'a.txt'}",
         "name": "read_file", "call_id": "call_aaa", "step": 1},
        {"kind": "tool_result", "text": long_body[:300], "content": long_body,
         "call_id": "call_aaa", "status": "ok", "step": 1},
        {"kind": "end", "text": "", "step": 1},
    ])
    snap = store.load(sid)
    evs = snap["events"]
    tc = next(e for e in evs if e.get("kind") == "tool_call")
    tr = next(e for e in evs if e.get("kind") == "tool_result")
    check("tool_call 落了 call_id", tc.get("call_id") == "call_aaa", repr(tc.get("call_id")))
    check("tool_call 落了 name", tc.get("name") == "read_file", repr(tc.get("name")))
    check("tool_result 落了 call_id", tr.get("call_id") == "call_aaa", repr(tr.get("call_id")))
    check("tool_result 落了完整 content",
          isinstance(tr.get("content"), str) and tr["content"].endswith("|TAIL"),
          f"len={len(tr.get('content') or '')}")
    check("完整 content 长度未被截断",
          len(tr.get("content") or "") == len(long_body), f"{len(tr.get('content') or '')}")

    print("----- 2. 从日志重建严格配对历史 -----")
    hist = replay(store, sid)
    kinds = [type(m).__name__ for m in hist]
    check("重建出 4 条消息", len(hist) == 4, repr(kinds))
    check("顺序为 user/assistant/ai_tools/tool",
          kinds == ["HumanMessage", "AIMessage", "AIMessage", "ToolMessage"], repr(kinds))
    ai_tools = hist[2]
    tool_msg = hist[3]
    check("AIMessage 带 tool_calls", bool(getattr(ai_tools, "tool_calls", None))
          and ai_tools.tool_calls[0]["id"] == "call_aaa",
          repr(getattr(ai_tools, "tool_calls", None)))
    check("ToolMessage 的 tool_call_id 配对",
          tool_msg.tool_call_id == "call_aaa", repr(tool_msg.tool_call_id))
    check("ToolMessage 内容是完整事实",
          str(tool_msg.content).endswith("|TAIL"), f"len={len(str(tool_msg.content))}")
    check("配对完整（每个 tool_call 都有结果）",
          {c["id"] for c in ai_tools.tool_calls} == {tool_msg.tool_call_id})

    print("----- 3. 多调用同一条 AIMessage -----")
    sid2 = "facts-2"
    store.create("并发调用", session_id=sid2)
    store.append(sid2, [
        {"kind": "user", "text": "并发读两个文件", "step": 0},
        {"kind": "tool_call", "text": "调用 read_file", "name": "read_file",
         "call_id": "c1", "step": 1},
        {"kind": "tool_call", "text": "调用 list_dir", "name": "list_dir",
         "call_id": "c2", "step": 1},
        {"kind": "tool_result", "text": "内容A", "content": "内容A",
         "call_id": "c1", "step": 1},
        {"kind": "tool_result", "text": "内容B", "content": "内容B",
         "call_id": "c2", "step": 1},
        {"kind": "end", "text": "", "step": 1},
    ])
    hist2 = replay(store, sid2)
    ai2 = next(m for m in hist2 if isinstance(m, AIMessage) and getattr(m, "tool_calls", None))
    tm2 = [m for m in hist2 if isinstance(m, ToolMessage)]
    check("两个调用挂在同一条 AIMessage",
          len(ai2.tool_calls) == 2, repr([c["id"] for c in ai2.tool_calls]))
    check("两个结果都保留", len(tm2) == 2, repr([m.tool_call_id for m in tm2]))
    check("调用与结果一一对应",
          {c["id"] for c in ai2.tool_calls} == {m.tool_call_id for m in tm2})

    print("----- 4. 半截历史（有调用没结果）整组丢弃 -----")
    sid3 = "facts-3"
    store.create("半截调用", session_id=sid3)
    store.append(sid3, [
        {"kind": "user", "text": "这次会崩", "step": 0},
        {"kind": "tool_call", "text": "调用 bash", "name": "bash",
         "call_id": "c_orphan", "step": 1},
        # 故意不给 tool_result，也没有 end —— 模拟进程崩在半途
    ])
    # 关键：repair=False。默认 load 会补合成收尾事件把孤儿补平，
    # 那样就测不到「丢弃兜底」这条最后防线了。
    hist3 = replay(store, sid3, repair=False)
    has_orphan_ai = any(isinstance(m, AIMessage) and getattr(m, "tool_calls", None)
                        for m in hist3)
    has_orphan_tool = any(isinstance(m, ToolMessage) for m in hist3)
    check("孤立的 AIMessage(tool_calls) 被丢弃", not has_orphan_ai, repr(hist3))
    check("没有孤立 ToolMessage", not has_orphan_tool, repr(hist3))
    check("用户消息仍保留", any(isinstance(m, HumanMessage) for m in hist3), repr(hist3))

    print("----- 5. 崩溃修复补齐 call_id，回放能配对 -----")
    # load 会补合成收尾事件并落盘；补出来的 tool_result 必须带原调用的 call_id
    repaired = store.load(sid3)
    closers = [e for e in repaired["events"] if e.get("synthetic")]
    check("修复补了收尾事件", bool(closers), repr([e.get("kind") for e in closers]))
    synth_tr = [e for e in closers if e.get("kind") == "tool_result"]
    check("合成 tool_result 带着原 call_id",
          len(synth_tr) == 1 and synth_tr[0].get("call_id") == "c_orphan",
          repr([e.get("call_id") for e in synth_tr]))
    hist3b = replay(store, sid3)
    ai3 = next((m for m in hist3b
                if isinstance(m, AIMessage) and getattr(m, "tool_calls", None)), None)
    tm3 = [m for m in hist3b if isinstance(m, ToolMessage)]
    check("修复后调用不再孤立", ai3 is not None, repr(hist3b))
    check("修复后调用有了配对结果",
          bool(tm3) and tm3[0].tool_call_id == "c_orphan",
          repr([m.tool_call_id for m in tm3]))
    check("修复后历史可安全喂给模型",
          ai3 is not None and {c["id"] for c in ai3.tool_calls}
          == {m.tool_call_id for m in tm3})

    print()
    print(f"总计 {PASSED} 通过 / {FAILED} 失败")
    return 1 if FAILED else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        shutil.rmtree(TMP, ignore_errors=True)