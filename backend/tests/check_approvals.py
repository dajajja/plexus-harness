# -*- coding: utf-8 -*-
"""HITL 审批持久化 / 跨线程唤醒 / 重启恢复 自检。"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plexus.hitl.manager import HITLManager  # noqa: E402


def check_persistence_roundtrip(tmp: Path) -> None:
    path = tmp / "approvals.json"
    m = HITLManager(path)
    a = m.ask("执行 rm -rf /tmp/x ?", tool="run_shell",
              args={"cmd": "rm -rf /tmp/x"}, session_id="s1")
    assert path.exists(), "ask 后应落盘"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 1 and len(data["items"]) == 1
    assert data["items"][0]["id"] == a.id
    assert len(m.pending("s1")) == 1

    # 模拟服务重启：同一文件新建 manager，pending 必须变成 interrupted
    m2 = HITLManager(path)
    assert len(m2.pending("s1")) == 0, "重启后不应残留 pending 僵尸审批"
    hist = m2.history("s1")
    assert len(hist) == 1
    assert hist[0].status == "interrupted"
    assert hist[0].decision == "interrupted"
    print("  [ok] 持久化 + 重启后 pending → interrupted")


def check_decide_persists(tmp: Path) -> None:
    path = tmp / "decide.json"
    m = HITLManager(path)
    a = m.ask("允许写文件?", tool="write_file", session_id="s2")
    m.decide(a.id, "allowed")
    assert m.resolve(a.id) == (True, "allowed")

    m2 = HITLManager(path)
    got = m2.get(a.id)
    assert got is not None and got.status == "decided"
    assert got.decision == "allowed" and got.decided_at is not None
    assert m2.resolve(a.id) == (True, "allowed")
    print("  [ok] 决定落盘，重启后仍可读")


def check_cross_thread_wakeup(tmp: Path) -> None:
    path = tmp / "wake.json"
    m = HITLManager(path)

    async def scenario() -> str:
        a = m.ask("跨线程审批?", session_id="s3")

        def decider() -> None:
            time.sleep(0.1)
            m.decide(a.id, "allowed")

        t = threading.Thread(target=decider)
        t.start()
        try:
            return await m.wait(a.id, timeout=3)
        finally:
            t.join(timeout=1)

    decision = asyncio.run(scenario())
    assert decision == "allowed", f"线程池 decide 应唤醒 wait，实际 {decision!r}"
    print("  [ok] 线程池 decide 跨线程唤醒 wait")


def check_timeout_and_cancel(tmp: Path) -> None:
    path = tmp / "timeout.json"
    m = HITLManager(path)

    async def scenario() -> None:
        a = m.ask("会超时的审批", session_id="s4")
        got = await m.wait(a.id, timeout=0.2)
        assert got == "timeout"
        assert m.get(a.id).decision == "denied"
        assert m.get(a.id).status == "decided"

        b = m.ask("会取消的审批", session_id="s4")
        m.cancel(b.id)
        assert m.get(b.id).decision == "denied"
        assert m.get(b.id).status == "decided"

    asyncio.run(scenario())
    print("  [ok] 超时按拒绝处理 / cancel 生效")


def check_prune(tmp: Path) -> None:
    path = tmp / "prune.json"
    m = HITLManager(path)
    ids = []
    for i in range(6):
        a = m.ask(f"任务 {i}", session_id="s5")
        m.decide(a.id, "allowed")
        ids.append(a.id)
    m.prune(keep=2)
    hist = m.history("s5", limit=100)
    assert len(hist) == 2, f"prune(keep=2) 后应只剩 2 条，实际 {len(hist)}"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert len(data["items"]) == 2, "prune 也要同步写盘"
    assert not list(tmp.glob(".prune.json.*.tmp")), "不应残留临时文件"
    print("  [ok] prune 保留最近记录并同步落盘，无 tmp 残留")


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        check_persistence_roundtrip(tmp)
        check_decide_persists(tmp)
        check_cross_thread_wakeup(tmp)
        check_timeout_and_cancel(tmp)
        check_prune(tmp)
    print("ALL PASS (check_approvals)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
