# -*- coding: utf-8 -*-
"""
check_session_api.py —— 会话 HTTP 接口自检（不依赖 pytest）

用 FastAPI 的 TestClient 真打一遍接口：
列出 / 新建 / 读（含崩溃修复）/ 追加 / 改名 / 删除 / 坏输入 / 日志损坏的报错。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# 存储目录必须在 import plexus.api.app 之前指定（模块级单例按环境变量建）
TMP = Path(tempfile.mkdtemp(prefix="plexus-api-"))
os.environ["PLEXUS_SESSIONS_DIR"] = str(TMP)

from fastapi.testclient import TestClient  # noqa: E402

from plexus.api.app import app  # noqa: E402

FAILED = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global FAILED
    if not ok:
        FAILED += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"   [{extra}]" if extra else ""))


def main() -> int:
    client = TestClient(app)
    try:
        print("----- 列表 / 新建 -----")
        check("初始列表为空", client.get("/api/sessions").json()["sessions"] == [])
        created = client.post("/api/sessions", json={"title": "Redis 作业"}).json()["session"]
        sid = created["id"]
        check("新建返回会话头", created["title"] == "Redis 作业" and created["nextSeq"] == 0)
        check("立刻能在列表里看到", [s["id"] for s in client.get("/api/sessions").json()["sessions"]] == [sid])

        print("----- 会话目录锚定（跟启动时的工作目录无关）-----")
        from plexus.api.app import _SESSIONS
        check("默认会话目录是绝对路径", Path(str(_SESSIONS.root)).is_absolute(), str(_SESSIONS.root))

        print("----- 新建后立刻读（懒物化，曾经 500）-----")
        fresh = client.post("/api/sessions", json={"title": "还没跑过"}).json()["session"]
        res = client.get(f"/api/sessions/{fresh['id']}")
        check("新建后 GET 是 200 而不是 500", res.status_code == 200, str(res.status_code))
        check("返回空事件列表", res.json()["events"] == [])
        check("前缀读也是空", client.post(f"/api/sessions/{fresh['id']}/events", json={"events": []}).status_code == 200)

        print("----- 追加事件 -----")
        events = [
            {"kind": "user", "text": "扫一遍目录"},
            {"kind": "thinking", "text": "先看看"},
            {"kind": "tool_call", "text": "调用 list_dir", "detail": "{'path': '.'}"},
            {"kind": "tool_result", "text": "README.md docs/"},
            {"kind": "assistant", "text": "## 结果\n\n- 3 项\n"},
            {"kind": "end", "text": ""},
        ]
        appended = client.post(f"/api/sessions/{sid}/events", json={"events": events}).json()["session"]
        check("追加后头里 seq/count 更新", appended["nextSeq"] == 6 and appended["eventCount"] == 6)
        loaded = client.get(f"/api/sessions/{sid}").json()
        check("读回事件序列正确", [e["kind"] for e in loaded["events"]] == [e["kind"] for e in events])
        check("已收尾 → 无需修复", loaded["repaired"] is False)

        print("----- 崩溃修复（半途 turn）-----")
        crash = client.post("/api/sessions", json={"title": "半途"}).json()["session"]
        cid = crash["id"]
        client.post(f"/api/sessions/{cid}/events", json={"events": [
            {"kind": "user", "text": "扫目录"},
            {"kind": "tool_call", "text": "调用 read_file", "detail": "{'path': 'a.txt'}"},
        ]})
        repaired = client.get(f"/api/sessions/{cid}").json()
        check("读的时候补了收尾事件", [e["kind"] for e in repaired["events"]][-2:] == ["tool_result", "end"])
        check("标记为已修复", repaired["repaired"] is True)
        check("再读一次幂等", client.get(f"/api/sessions/{cid}").json()["repaired"] is False)

        print("----- 改名 / 删除 -----")
        renamed = client.patch(f"/api/sessions/{sid}", json={"title": "Redis 作业（改）"}).json()["session"]
        check("改名生效", renamed["title"] == "Redis 作业（改）")
        check("列表里也是新名字", {s["id"]: s["title"] for s in client.get("/api/sessions").json()["sessions"]}[sid] == "Redis 作业（改）")
        check("删除返回 ok", client.delete(f"/api/sessions/{sid}").json()["ok"] is True)
        check("删完不在列表里", all(s["id"] != sid for s in client.get("/api/sessions").json()["sessions"]))

        print("----- 错误路径 -----")
        check("读不存在的会话 → 404", client.get("/api/sessions/nope").status_code == 404)
        check("删不存在的会话 → 404", client.delete("/api/sessions/nope").status_code == 404)
        check("追加到不存在的会话 → 404", client.post("/api/sessions/nope/events", json={"events": [{"kind": "user", "text": "x"}]}).status_code == 404)
        bad = client.post(f"/api/sessions/{cid}/events", json={"events": [{"kind": "不存在的类型", "text": "x"}]})
        check("未知事件类型 → 409", bad.status_code == 409, bad.json().get("detail", "")[:40])

        print("----- 日志损坏 → 报错而不是静默吞 -----")
        corrupted = client.post("/api/sessions", json={"title": "损坏"}).json()["session"]
        kid = corrupted["id"]
        client.post(f"/api/sessions/{kid}/events", json={"events": [{"kind": "user", "text": "1"}, {"kind": "assistant", "text": "2"}]})
        log_path = TMP / kid / "log.jsonl"
        lines = log_path.read_text(encoding="utf-8").splitlines()
        log_path.write_text(lines[0] + "\n{坏行}\n" + lines[1] + "\n", encoding="utf-8")
        res = client.get(f"/api/sessions/{kid}")
        check("损坏 → 409 且带原因", res.status_code == 409 and "损坏" in res.json()["detail"], res.json().get("detail", "")[:50])
        check("列表仍可用（不解析日志）", any(s["id"] == kid for s in client.get("/api/sessions").json()["sessions"]))

        print()
        print("ALL PASS" if FAILED == 0 else f"{FAILED} FAILED")
        return 1 if FAILED else 0
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
