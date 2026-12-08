# -*- coding: utf-8 -*-
"""
coordinator.py —— 会话写入协调器（对齐 DSH 的 PersistenceCoordinator 写入侧）

DSH 的会话持久化不会"一个事件写一次盘"：每个会话有一个写控制器，
事件先进入缓冲，**第一个待写事件开启一个固定长度的窗口**（后到的事件并入，
但不会延长它），窗口到期整批落盘。本模块把这条规则搬过来：

  - `enqueue()`：进缓冲。窗口由第一个事件开启；缓冲超过 `max_pending` 时立刻写；
  - `sweep()`：把到期的缓冲整批写掉（后台线程定时调用，也可手动调，便于测试）；
  - `flush()`：**静默屏障**，立刻写完（turn 边界、收尾、暴露真实错误时用）；
  - 后台写失败：只记一次日志、保留有序缓冲、暂停自动重试；新事件重新开窗，
    显式 `flush()` 会立刻重试并把异常抛给调用方；
  - `close()`：把所有缓冲写完并停掉后台线程。

时间来自可注入的 `clock`（默认 `time.monotonic`），所以测试里不用真的 sleep。
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import Any, Callable, Deque, Dict, List, Optional

from .log_store import SessionLogStore

logger = logging.getLogger("plexus.session.coordinator")


class _SessionBuffer:
    """一个会话的待写缓冲。"""

    __slots__ = ("events", "deadline", "paused")

    def __init__(self) -> None:
        self.events: Deque[Dict[str, Any]] = deque()
        self.deadline: Optional[float] = None
        self.paused = False   # 后台写失败后暂停自动重试，等新事件或显式 flush


class SessionWriteCoordinator:
    """按会话缓冲 + 批量落盘的写入协调器。"""

    def __init__(
        self,
        store: SessionLogStore,
        *,
        max_delay_ms: int = 200,
        max_pending: int = 4096,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.store = store
        self.max_delay = max_delay_ms / 1000.0
        self.max_pending = max_pending
        self.clock = clock
        self._buffers: Dict[str, _SessionBuffer] = {}
        self._lock = threading.RLock()
        # 每个会话一把"写盘锁"：后台 sweep 和事件流可能同时想写同一个会话，
        # 没有它两边会取到同一批事件（重复写），或者各写一半把 seq 搅乱。
        self._session_locks: Dict[str, threading.Lock] = {}
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._batches_written = 0

    # ------------------------------------------------------------ 统计
    @property
    def batches_written(self) -> int:
        """已落盘的批次数（测试与可观测性用）。"""
        return self._batches_written

    def pending(self, session_id: Optional[str] = None) -> int:
        """待写事件数（不传会话就是全部）。"""
        with self._lock:
            if session_id is not None:
                buf = self._buffers.get(session_id)
                return len(buf.events) if buf else 0
            return sum(len(b.events) for b in self._buffers.values())

    # ------------------------------------------------------------ 写入
    def enqueue(self, session_id: str, events: List[Dict[str, Any]]) -> None:
        """把事件放进该会话的缓冲；第一个事件开启窗口，后到的不延长窗口。"""
        if not events:
            return
        with self._lock:
            buf = self._buffers.get(session_id)
            if buf is None:
                buf = self._buffers[session_id] = _SessionBuffer()
            if not buf.events or buf.paused:
                # 空缓冲，或上一次后台写失败被暂停 = 新一轮窗口（首个事件定截止时间）
                buf.deadline = self.clock() + self.max_delay
                buf.paused = False
            buf.events.extend(events)
            over = len(buf.events) >= self.max_pending
        if over:
            # 缓冲上限：不等窗口，立刻写（避免内存无限增长）
            self._write(session_id, background=True)

    def discard(self, session_id: str) -> int:
        """丢掉某会话的待写缓冲（删除会话时用，避免后台把它又写回来）。"""
        with self._lock:
            buf = self._buffers.pop(session_id, None)
            return len(buf.events) if buf else 0

    def flush(self, session_id: Optional[str] = None) -> None:
        """静默屏障：立刻写完并返回；写失败会抛异常。"""
        targets = [session_id] if session_id is not None else self._dirty_sessions()
        for sid in targets:
            self._write(sid, background=False)

    def sweep(self) -> int:
        """把到期的缓冲写掉，返回本次写出的批次数（后台线程定时调用）。"""
        now = self.clock()
        written = 0
        for sid in self._dirty_sessions():
            with self._lock:
                buf = self._buffers.get(sid)
                if buf is None or buf.paused or not buf.events or buf.deadline is None:
                    continue
                due = now >= buf.deadline
            if due and self._write(sid, background=True):
                written += 1
        return written

    # ------------------------------------------------------------ 生命周期
    def start_background(self, interval_ms: int = 50) -> None:
        """起一个后台线程定时 sweep（幂等）。"""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()

            def loop() -> None:
                while not self._stop.wait(interval_ms / 1000.0):
                    try:
                        self.sweep()
                    except Exception:  # noqa: BLE001 - sweep 内部已记录，这里只保证线程不死
                        pass

            self._thread = threading.Thread(target=loop, name="plexus-session-writer", daemon=True)
            self._thread.start()

    def stop_background(self) -> None:
        """停掉后台线程（缓冲里的内容由 close()/flush() 负责写）。"""
        with self._lock:
            thread = self._thread
            self._thread = None
        self._stop.set()
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)

    def close(self) -> None:
        """收尾：停线程 + 写完所有缓冲。"""
        self.stop_background()
        self.flush()

    # ------------------------------------------------------------ 内部
    def _session_lock(self, session_id: str) -> threading.Lock:
        with self._lock:
            lock = self._session_locks.get(session_id)
            if lock is None:
                lock = self._session_locks[session_id] = threading.Lock()
            return lock

    def _dirty_sessions(self) -> List[str]:
        with self._lock:
            return [sid for sid, buf in self._buffers.items() if buf.events]

    def _write(self, session_id: str, *, background: bool) -> bool:
        """把该会话的缓冲整批落盘。成功返回 True；后台失败记一次日志并暂停重试。"""
        with self._session_lock(session_id):   # 取批 + 写盘 + 出队 整体串行
            with self._lock:
                buf = self._buffers.get(session_id)
                if buf is None or not buf.events:
                    return False
                batch = list(buf.events)

            try:
                self.store.append(session_id, batch)
            except Exception as exc:  # noqa: BLE001 - 失败要保留缓冲并按 DSH 的语义处理
                if background:
                    # 只记一次，保留有序缓冲，暂停自动重试（新事件会重新开窗）
                    with self._lock:
                        buf = self._buffers.get(session_id)
                        if buf is not None and not buf.paused:
                            buf.paused = True
                            logger.warning("会话 %s 的后台写入失败，已暂停自动重试：%s", session_id, exc)
                    return False
                raise

            with self._lock:
                buf = self._buffers.get(session_id)
                if buf is not None:
                    for _ in range(len(batch)):
                        if buf.events:
                            buf.events.popleft()
                    # 期间可能又有新事件进来 → 重新开一个窗口
                    buf.deadline = (self.clock() + self.max_delay) if buf.events else None
                    buf.paused = False
                self._batches_written += 1
            return True
