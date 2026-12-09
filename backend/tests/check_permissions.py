# -*- coding: utf-8 -*-
"""check_permissions.py —— 权限规则自检（不跑模型）。"""
from __future__ import annotations

import tempfile
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plexus.security import (  # noqa: E402
    PermissionLevel,
    permission_label,
    permission_level_from_label,
    preset_permissions,
)
from plexus.api.app import _filter_tools_by_perm  # noqa: E402
from plexus.tools.builtin import builtin_tools  # noqa: E402

FAILED = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global FAILED
    if not ok:
        FAILED += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"   [{extra}]" if extra else ""))


def names(tools) -> set[str]:
    return {t.name for t in tools}


def main() -> int:
    pm = preset_permissions()
    check("未知工具只读拒绝", not pm.can("future_tool", PermissionLevel.READ_ONLY))
    check("未知工具写权限拒绝", not pm.can("future_tool", PermissionLevel.WORKSPACE_WRITE))
    check("未知工具完全访问放行", pm.can("future_tool", PermissionLevel.FULL_ACCESS))
    check("命令工具名是 run_shell", pm.required_level("run_shell") == PermissionLevel.FULL_ACCESS)
    check("归档召回工具是只读", pm.can("recall_context", PermissionLevel.READ_ONLY))
    check("未登记旧名 run_command 按 fail-closed 处理",
          not pm.can("run_command", PermissionLevel.WORKSPACE_WRITE))

    for raw, expected in (
        ("Read Only", PermissionLevel.READ_ONLY),
        ("read_only", PermissionLevel.READ_ONLY),
        ("Workspace Write", PermissionLevel.WORKSPACE_WRITE),
        ("full_access", PermissionLevel.FULL_ACCESS),
        ("", PermissionLevel.WORKSPACE_WRITE),
        ("garbage", PermissionLevel.WORKSPACE_WRITE),
    ):
        got = permission_level_from_label(raw)
        check(f"标签解析 {raw!r}", got == expected, got.value)
    check("枚举转标签", permission_label(PermissionLevel.FULL_ACCESS) == "Full access")

    tools = builtin_tools(Path(tempfile.mkdtemp(prefix="plexus-perm-")))
    ro = names(_filter_tools_by_perm(tools, PermissionLevel.READ_ONLY))
    ww = names(_filter_tools_by_perm(tools, PermissionLevel.WORKSPACE_WRITE))
    fa = names(_filter_tools_by_perm(tools, PermissionLevel.FULL_ACCESS))
    check("只读工具集", ro == {"add", "multiply", "read_file", "list_dir", "web_fetch"}, repr(ro))
    check("写权限工具集", ww == ro | {"write_file"}, repr(ww))
    check("完全访问工具集", fa == ww | {"run_shell"}, repr(fa))

    print()
    print("ALL PASS" if FAILED == 0 else f"{FAILED} FAILED")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
