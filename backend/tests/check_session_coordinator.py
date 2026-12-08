# -*- coding: utf-8 -*-
"""
check_session_coordinator.py —— 写协调器自检（不依赖 pytest、不真 sleep）

覆盖：窗口内不写 / 后到事件不延长窗口 / 缓冲上限立刻写 / flush 屏障 /
后台失败保留缓冲并暂停重试 / 显式 flush 暴露异常 / discard / close / 后台线程真跑。
"""
from __future__ import annotations

import logging
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plexus.session.coordinator import SessionWriteCoordinator  # noqa: E402
from plexus.session.log_store import SessionLogStore  # noqa: E402

FAILED = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global FAILED
    if not ok:
        FAILED += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"   [{extra}]" if extra else ""))


class RecordingStore:
    """假存储：记录每次 append 的批次，可以安排失败。"""

    def __init__(self, fail_first: int = 0) -> None:
        self.batches: List[Tuple[str, List[Dict[str, Any]]]] = []
        self.fail_first = fail_first
        self.calls = 0

    def append(self, session_id: str, events: List[Dict[str, Any]]) -> Dict[str, Any]:
        self.calls += 1
        if self.fail_first > 0:
            self.fail_first -= 1
            raise RuntimeError("模拟写盘失败")
        self.batches.append((session_id, list(events)))
        return {"id": session_id}


class Clock:
    """可手动推进的时钟。"""

    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def main() -> int:
    print("----- 窗口：到点才落盘 -----")
    clock = Clock()
    store = RecordingStore()
    coord = SessionWriteCoordinator(store, max_delay_ms=200, clock=clock)
    coord.enqueue("s1", [{"kind": "user", "text": "1"}, {"kind": "assistant", "text": "2"}, {"kind": "end", "text": ""}])
    check("窗口内不写盘", store.batches == [] and coord.pending("s1") == 3)
    clock.advance(0.19)
    check("还没到点不写（sweep 空转）", coord.sweep() == 0 and store.batches == [])
    clock.advance(0.02)
    check("到点后 sweep 整批写出", coord.sweep() == 1 and len(store.batches) == 1)
    check("批次里就是那 3 条且有序", [e["text"] for e in store.batches[0][1]] == ["1", "2", ""])
    check("批次数统计", coord.batches_written == 1 and coord.pending() == 0)

    print("----- 后到的事件不延长窗口 -----")
    clock2 = Clock()
    store2 = RecordingStore()
    coord2 = SessionWriteCoordinator(store2, max_delay_ms=200, clock=clock2)
    coord2.enqueue("s2", [{"kind": "assistant", "text": "A"}])   # 截止 t+0.2
    clock2.advance(0.1)
    coord2.enqueue("s2", [{"kind": "assistant", "text": "B"}])   # 并入，不重置截止
    clock2.advance(0.11)                                          # 现在 t+0.21，已过 A 的截止
    check("按首事件截止时间写出 A+B", coord2.sweep() == 1 and [e["text"] for e in store2.batches[0][1]] == ["A", "B"])

    print("----- 缓冲上限：立刻写 -----")
    clock3 = Clock()
    store3 = RecordingStore()
    coord3 = SessionWriteCoordinator(store3, max_delay_ms=10_000, max_pending=4, clock=clock3)
    coord3.enqueue("s3", [{"kind": "assistant", "text": str(i)} for i in range(4)])
    check("满上限不等窗口直接写", len(store3.batches) == 1 and len(store3.batches[0][1]) == 4)

    print("----- flush 是屏障 -----")
    clock4 = Clock()
    store4 = RecordingStore()
    coord4 = SessionWriteCoordinator(store4, max_delay_ms=10_000, clock=clock4)
    coord4.enqueue("s4", [{"kind": "user", "text": "x"}])
    coord4.flush("s4")
    check("flush 后已落盘且缓冲清空", len(store4.batches) == 1 and coord4.pending("s4") == 0)
    coord4.flush("s4")   # 空缓冲再 flush 是幂等的
    check("空缓冲 flush 幂等", len(store4.batches) == 1)

    print("----- 后台失败：保留缓冲 + 暂停重试 -----")
    records: List[str] = []

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record.getMessage())

    coord_logger = logging.getLogger("plexus.session.coordinator")
    handler = Collect()
    coord_logger.addHandler(handler)
    clock5 = Clock()
    store5 = RecordingStore(fail_first=1)
    coord5 = SessionWriteCoordinator(store5, max_delay_ms=100, clock=clock5)
    coord5.enqueue("s5", [{"kind": "assistant", "text": "A"}])
    clock5.advance(0.2)
    check("失败那一批没写出", coord5.sweep() == 0 and store5.batches == [])
    check("缓冲有序保留", coord5.pending("s5") == 1)
    clock5.advance(1.0)
    check("暂停后不再自动重试", coord5.sweep() == 0 and store5.calls == 1)
    check("失败只记一次日志", len(records) == 1, f"records={len(records)}")
    coord5.enqueue("s5", [{"kind": "assistant", "text": "B"}])   # 新事件重新开窗
    clock5.advance(0.2)
    check("新事件重新开窗后能写出（含之前那批，顺序不变）",
          coord5.sweep() == 1 and [e["text"] for e in store5.batches[0][1]] == ["A", "B"])

    coord_logger.removeHandler(handler)

    print("----- 并发：后台 sweep 和前台 flush 抢同一个会话 -----")
    root = Path(tempfile.mkdtemp(prefix="plexus-conc-"))
    real_store = SessionLogStore(root)
    csid = real_store.create("并发")["id"]
    coord_c = SessionWriteCoordinator(real_store, max_delay_ms=1)
    coord_c.start_background(interval_ms=1)
    errors: List[str] = []

    def worker(n: int) -> None:
        try:
            for i in range(60):
                coord_c.enqueue(csid, [{"kind": "assistant", "text": f"w{n}-{i}"}])
                if i % 3 == 0:
                    coord_c.flush(csid)
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc))

    workers = [threading.Thread(target=worker, args=(n,)) for n in range(6)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    coord_c.stop_background()
    coord_c.flush(csid)
    try:
        snap = real_store.load(csid, repair=False)     # 严格校验：重复/断号会抛
        stored = [e["text"] for e in snap["events"] if e["kind"] == "assistant"]
        check("并发写后日志仍能严格读（没有 seq 重复/断号）", True)
        check("事件一条不多一条不少", len(stored) == 6 * 60, f"{len(stored)} vs 360")
        check("没有重复事件", len(set(stored)) == len(stored))
    except Exception as exc:  # noqa: BLE001
        check("并发写后日志仍能严格读（没有 seq 重复/断号）", False, str(exc)[:80])
    check("并发过程没有报错", errors == [], str(errors[:1]))
    shutil.rmtree(root, ignore_errors=True)

    print("----- 显式 flush 要把失败暴露出来 -----")
    store6 = RecordingStore(fail_first=1)
    coord6 = SessionWriteCoordinator(store6, max_delay_ms=100, clock=Clock())
    coord6.enqueue("s6", [{"kind": "user", "text": "x"}])
    try:
        coord6.flush("s6")
        check("flush 抛出写盘异常", False, "没有抛")
    except RuntimeError as exc:
        check("flush 抛出写盘异常", "模拟写盘失败" in str(exc))
    check("失败后缓冲还在（等重试）", coord6.pending("s6") == 1)

    print("----- discard / close / 后台线程 -----")
    store7 = RecordingStore()
    coord7 = SessionWriteCoordinator(store7, max_delay_ms=100, clock=Clock())
    coord7.enqueue("s7", [{"kind": "assistant", "text": "drop me"}])
    check("discard 返回丢掉的事件数", coord7.discard("s7") == 1 and coord7.pending("s7") == 0)
    coord7.enqueue("s8", [{"kind": "assistant", "text": "keep me"}])
    coord7.close()
    check("close 把剩下的一次性写完", len(store7.batches) == 1 and store7.batches[0][0] == "s8")

    store8 = RecordingStore()
    coord8 = SessionWriteCoordinator(store8, max_delay_ms=30)
    coord8.start_background(interval_ms=10)
    coord8.enqueue("s9", [{"kind": "assistant", "text": "thread"}])
    deadline = time.time() + 2.0
    while time.time() < deadline and not store8.batches:
        time.sleep(0.01)
    check("后台线程按窗口自动落盘", len(store8.batches) == 1, f"等 {round(2.0 - (deadline - time.time()), 2)}s")
    coord8.stop_background()
    check("stop_background 后线程已退出",
          all(not (t.name == "plexus-session-writer" and t.is_alive()) for t in threading.enumerate()))

    print()
    print("ALL PASS" if FAILED == 0 else f"{FAILED} FAILED")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
