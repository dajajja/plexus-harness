# -*- coding: utf-8 -*-
"""一次性冒烟：真实 /api/run 触发 write_file 审批 → 允许 → 落盘。用完即删。"""
from __future__ import annotations

import json
import sys
import tempfile
import urllib.request

BASE = "http://127.0.0.1:8001"


def main() -> int:
    workspace = tempfile.mkdtemp(prefix="plexus-approval-")
    body = json.dumps({
        "input": "请调用 write_file 工具，把内容 hello 写入文件 approval_smoke.txt"
                 "（相对当前工作目录），只做这一步，不要解释。",
        "thread_id": "approval-smoke-20261202",
        "model": "cn:deepseek-v4.1-flash",
        "perm": "Workspace Write",
        "cwd": workspace,
    }).encode("utf-8")
    req = urllib.request.Request(
        BASE + "/api/run", data=body,
        headers={"Content-Type": "application/json"},
    )
    saw_approval = False
    saw_end = False
    with urllib.request.urlopen(req, timeout=180) as resp:
        for raw in resp:
            line = raw.decode("utf-8").strip()
            if not line.startswith("data:"):
                continue
            ev = json.loads(line[5:].strip())
            kind = ev.get("kind")
            print(f"  {kind}: {str(ev.get('text'))[:60]}")
            if kind == "approval_request":
                saw_approval = True
                aid = ev["approval_id"]
                d = urllib.request.Request(
                    BASE + f"/api/approvals/{aid}",
                    data=json.dumps({"decision": "allowed"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                print("  decide ->", urllib.request.urlopen(d, timeout=10).read().decode())
            if kind == "end":
                saw_end = True
                break
    assert saw_approval, "没有触发 approval_request"
    assert saw_end, "没有收到 end"

    hist = json.loads(urllib.request.urlopen(
        BASE + "/api/approvals/history?session_id=approval-smoke-20261202", timeout=10
    ).read().decode("utf-8"))
    rows = hist.get("approvals") or []
    assert rows and rows[0]["decision"] == "allowed", f"历史里没有 allowed: {rows}"
    print("  history ->", json.dumps(rows[0], ensure_ascii=False))
    print("SMOKE PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
