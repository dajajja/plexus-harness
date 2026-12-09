# -*- coding: utf-8 -*-
"""
manager.py —— 人工介入（Human-in-the-loop）

某些高风险动作（写外部、发布、删除、执行危险命令）不应由 Agent 自动执行，
而是先挂起、请求人工批准，批准后才放行。

HITLManager 提供审批队列：
  ask(question, options)      —— 发起一次人工确认，返回挂起的 Approval
  decide(id, decision)        —— 人工给出决定（allowed / denied / escalated）
  wait(id)                    —— 工具侧 await 人工决定
  pending() / history()       —— 查询待审批 / 历史记录
  resolve(id)                 —— 同步取出结果

持久化：传入 store_path 时，审批记录会原子写到磁盘（默认由 plexus.api.app 启用），
服务重启后历史仍在；重启前仍处于 pending 的审批会标记为 interrupted
（那一轮运行已随进程结束，不可能再被唤醒，保留 pending 只会变成僵尸）。

线程安全：FastAPI 的同步路由跑在线程池里，而 wait() 的 Future 属于事件循环。
因此 decide()/cancel() 通过 loop.call_soon_threadsafe 唤醒 Future，不能直接
set_result()——否则跨线程唤醒不可靠，工具侧可能一直挂着。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class Approval:
    """一次待人工确认的动作。"""
    id: str
    question: str
    options: List[str] = field(default_factory=lambda: ["allowed", "denied"])
    status: str = "pending"          # pending / decided / interrupted
    decision: str = ""               # allowed / denied / escalated / timeout / interrupted
    tool: str = ""                   # 触发审批的工具名
    args: Dict[str, Any] = field(default_factory=dict)
    session_id: str = ""             # 所属会话（多个会话并发时按它过滤）
    created_at: float = field(default_factory=time.time)
    decided_at: Optional[float] = None


_APPROVAL_FIELDS = {f.name for f in fields(Approval)}


def _json_default(value: Any) -> str:
    """args 理论上都是 JSON 值；遇到不可序列化对象时退化成字符串，别让审计写盘炸掉。"""
    return repr(value)


class HITLManager:
    """人工介入审批队列（可选磁盘持久化）。"""

    def __init__(self, store_path: str | Path | None = None) -> None:
        self._items: Dict[str, Approval] = {}
        # 每个 pending 审批配一个 Future：工具侧 await 它，UI 侧 decide() 唤醒。
        # 同时记住创建它的 loop，decide() 可能来自线程池，必须跨线程安全唤醒。
        self._waiters: Dict[str, Tuple[asyncio.AbstractEventLoop, asyncio.Future]] = {}
        self._lock = threading.RLock()
        self._store_path = Path(store_path) if store_path else None
        self._load()

    # ------------------------------------------------------------------ #
    # 持久化
    # ------------------------------------------------------------------ #
    def _load(self) -> None:
        """启动时读回历史；上一进程遗留的 pending 标记为 interrupted。"""
        if self._store_path is None or not self._store_path.exists():
            return
        try:
            raw = json.loads(self._store_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 - 审计文件坏了不能让服务起不来
            print(f"[hitl] 审批记录读取失败，忽略：{exc}", file=sys.stderr)
            return
        rows = raw.get("items") if isinstance(raw, dict) else raw
        if not isinstance(rows, list):
            return
        changed = False
        with self._lock:
            for row in rows:
                if not isinstance(row, dict):
                    continue
                data = {k: v for k, v in row.items() if k in _APPROVAL_FIELDS}
                if "id" not in data or "question" not in data:
                    continue
                try:
                    a = Approval(**data)
                except TypeError:
                    continue
                if a.status == "pending":
                    # 上一进程里等它的那次运行已经没了，不可能再被唤醒。
                    a.status = "interrupted"
                    a.decision = "interrupted"
                    a.decided_at = a.decided_at or time.time()
                    changed = True
                self._items[a.id] = a
            if changed:
                self._persist_locked()

    def _persist(self) -> None:
        with self._lock:
            self._persist_locked()

    def _persist_locked(self) -> None:
        """原子写：临时文件 + os.replace；失败只告警，不影响审批主流程。"""
        if self._store_path is None:
            return
        payload = {
            "version": 1,
            "updated_at": time.time(),
            "items": [asdict(a) for a in self._items.values()],
        }
        try:
            self._store_path.parent.mkdir(parents=True, exist_ok=True)
            data = json.dumps(payload, ensure_ascii=False, default=_json_default)
            fd, tmp = tempfile.mkstemp(
                dir=str(self._store_path.parent),
                prefix=f".{self._store_path.name}.",
                suffix=".tmp",
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(data)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp, self._store_path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except Exception as exc:  # noqa: BLE001
            print(f"[hitl] 审批记录写盘失败：{exc}", file=sys.stderr)

    # ------------------------------------------------------------------ #
    # 发起
    # ------------------------------------------------------------------ #
    def ask(self, question: str, options: Optional[List[str]] = None,
            *, tool: str = "", args: Optional[Dict[str, Any]] = None,
            session_id: str = "") -> Approval:
        """发起一次人工确认，返回挂起的 Approval（decision 为空直到人工决定）。"""
        a = Approval(id=uuid.uuid4().hex[:8], question=question,
                     options=options or ["allowed", "denied"],
                     tool=tool, args=args or {}, session_id=session_id)
        with self._lock:
            self._items[a.id] = a
            try:
                loop = asyncio.get_running_loop()
                self._waiters[a.id] = (loop, loop.create_future())
            except RuntimeError:
                # 不在事件循环里（例如同步脚本直接调用）时退化为轮询式 resolve()
                pass
            self._persist_locked()
        return a

    # ------------------------------------------------------------------ #
    # 人工决定
    # ------------------------------------------------------------------ #
    def decide(self, approval_id: str, decision: str) -> Approval:
        """人工给出决定。decision 必须是 options 之一。"""
        with self._lock:
            a = self._items.get(approval_id)
            if a is None:
                raise KeyError(f"未知审批: {approval_id}")
            if decision not in a.options:
                raise ValueError(f"非法决定 {decision}，可选 {a.options}")
            a.decision = decision
            a.status = "decided"
            a.decided_at = time.time()
            self._persist_locked()
            waiter = self._waiters.get(approval_id)
        self._settle(waiter, decision)
        return a

    @staticmethod
    def _settle(waiter: Optional[Tuple[asyncio.AbstractEventLoop, asyncio.Future]],
                decision: str) -> None:
        """跨线程安全地把结果交给等待中的工具协程。"""
        if waiter is None:
            return
        loop, fut = waiter
        if fut.done():
            return

        def _set() -> None:
            if not fut.done():
                fut.set_result(decision)

        try:
            loop.call_soon_threadsafe(_set)
        except RuntimeError:
            # 事件循环已经关闭（服务正在退出）：直接尝试一次，失败就算了
            try:
                _set()
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------ #
    # 工具侧异步等待
    # ------------------------------------------------------------------ #
    async def wait(self, approval_id: str, timeout: float = 300.0) -> str:
        """等待人工决定；超时返回 "timeout"，未知 id 返回 "unknown"。

        这是 HITL 真正接入主循环的关键：工具执行前 await 这里，
        UI 通过 /api/approvals/{id} 调 decide() 后 future 立刻唤醒。
        """
        with self._lock:
            a = self._items.get(approval_id)
            if a is None:
                return "unknown"
            if a.status == "decided":
                return a.decision
            if a.status == "interrupted":
                return "interrupted"
            waiter = self._waiters.get(approval_id)

        if waiter is None:
            # 发起时不在事件循环里：只能轮询（正常服务端不会走到这里）
            deadline = asyncio.get_running_loop().time() + timeout
            while a.status == "pending" and asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(0.2)
            return a.decision if a.status != "pending" else "timeout"

        loop, fut = waiter
        if loop is not asyncio.get_running_loop():
            # Future 属于别的 loop（理论上不会发生）：退化成轮询，避免跨 loop await
            deadline = asyncio.get_running_loop().time() + timeout
            while a.status == "pending" and asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(0.2)
            return a.decision if a.status != "pending" else "timeout"

        try:
            return await asyncio.wait_for(asyncio.shield(fut), timeout)
        except asyncio.TimeoutError:
            # 超时视为拒绝，避免整轮永久挂起
            with self._lock:
                if a.status == "pending":
                    a.decision = "denied"
                    a.status = "decided"
                    a.decided_at = time.time()
                    self._persist_locked()
            return "timeout"

    def cancel(self, approval_id: str, decision: str = "denied") -> None:
        """取消一个 pending 审批（客户端断开 / 运行被取消时用）。"""
        with self._lock:
            a = self._items.get(approval_id)
            if a is not None and a.status == "pending":
                a.decision = decision
                a.status = "decided"
                a.decided_at = time.time()
                self._persist_locked()
            waiter = self._waiters.get(approval_id)
        self._settle(waiter, decision)

    # ------------------------------------------------------------------ #
    # 查询
    # ------------------------------------------------------------------ #
    def pending(self, session_id: Optional[str] = None) -> List[Approval]:
        """列出待审批项；传 session_id 时只返回该会话的。"""
        with self._lock:
            return [
                a for a in self._items.values()
                if a.status == "pending"
                and (session_id is None or a.session_id == session_id)
            ]

    def history(self, session_id: Optional[str] = None,
                limit: int = 50) -> List[Approval]:
        """最近的审批记录（含已决定 / 中断），按时间倒序。"""
        with self._lock:
            rows = [
                a for a in self._items.values()
                if session_id is None or a.session_id == session_id
            ]
        rows.sort(key=lambda a: (a.decided_at or a.created_at), reverse=True)
        return rows[: max(0, limit)]

    def get(self, approval_id: str) -> Optional[Approval]:
        with self._lock:
            return self._items.get(approval_id)

    # ------------------------------------------------------------------ #
    # 工具侧门卫
    # ------------------------------------------------------------------ #
    def resolve(self, approval_id: str) -> Tuple[bool, str]:
        """取出结果：(是否放行, 决定)。仍 pending 则不放行。"""
        with self._lock:
            a = self._items.get(approval_id)
            if a is None or a.status != "decided":
                return False, "pending"
            return (a.decision == "allowed"), a.decision

    def prune(self, keep: int = 200) -> None:
        """保留全部 pending + 最近 keep 条已结束记录，防止长期运行后无限膨胀。"""
        with self._lock:
            if len(self._items) <= keep:
                return
            done = [
                a for a in self._items.values()
                if a.status != "pending"
            ]
            done.sort(key=lambda a: (a.decided_at or a.created_at), reverse=True)
            drop = {a.id for a in done[keep:]}
            if not drop:
                return
            for approval_id in drop:
                self._items.pop(approval_id, None)
                self._waiters.pop(approval_id, None)
            self._persist_locked()
