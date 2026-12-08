# -*- coding: utf-8 -*-
"""P7 验证：安全层（权限分级 + 人工介入 HITL + 沙箱拦截）。

把 P5 的三个安全模块串成一条"越界即拦"的链路：
  ① 权限分级：不同权限级别能执行哪些工具
  ② HITL：高风险动作挂起 → 人工批准 → 放行
  ③ 沙箱：危险命令 / 路径越界被拒绝
"""
import tempfile
from pathlib import Path

from plexus.security import PermissionLevel, preset_permissions
from plexus.hitl import HITLManager
from plexus.sandbox import SandboxRunner


def test_permissions():
    print("=== ① 权限分级（read < write < full）===")
    pm = preset_permissions()

    cases = [
        ("read_file", PermissionLevel.READ_ONLY),
        ("write_file", PermissionLevel.READ_ONLY),
        ("write_file", PermissionLevel.WORKSPACE_WRITE),
        ("run_shell", PermissionLevel.WORKSPACE_WRITE),
        ("run_shell", PermissionLevel.FULL_ACCESS),
    ]
    for tool, level in cases:
        ok = pm.can(tool, level)
        print(f"  {level.value:16s} 执行 {tool:12s} -> {'允许' if ok else '拒绝'}")

    assert pm.can("read_file", PermissionLevel.READ_ONLY)
    assert not pm.can("write_file", PermissionLevel.READ_ONLY)
    assert pm.can("write_file", PermissionLevel.WORKSPACE_WRITE)
    assert not pm.can("run_shell", PermissionLevel.WORKSPACE_WRITE)
    assert pm.can("run_shell", PermissionLevel.FULL_ACCESS)
    # 未登记工具 fail-closed：只有 FULL_ACCESS 才放行
    assert not pm.can("future_dangerous_tool", PermissionLevel.READ_ONLY)
    assert not pm.can("future_dangerous_tool", PermissionLevel.WORKSPACE_WRITE)
    assert pm.can("future_dangerous_tool", PermissionLevel.FULL_ACCESS)
    print("  权限判定符合预期 ✔")


def test_hitl():
    print("\n=== ② 人工介入（高风险动作挂起审批）===")
    hitl = HITLManager()

    a = hitl.ask("即将删除生产库表 users，是否放行？", options=["allowed", "denied"])
    print(f"  发起审批 id={a.id} status={a.status}")

    allowed, decision = hitl.resolve(a.id)
    print(f"  审批前 resolve -> allowed={allowed}, decision={decision}")
    assert not allowed and decision == "pending"

    hitl.decide(a.id, "allowed")
    allowed, decision = hitl.resolve(a.id)
    print(f"  人工批准后 resolve -> allowed={allowed}, decision={decision}")
    assert allowed and decision == "allowed"

    b = hitl.ask("是否发布到线上？")
    hitl.decide(b.id, "denied")
    allowed, _ = hitl.resolve(b.id)
    print(f"  人工拒绝后 resolve -> allowed={allowed}")
    assert not allowed
    print("  HITL 审批链路符合预期 ✔")


def test_sandbox():
    print("\n=== ③ 沙箱（危险命令 + 路径越界拦截）===")
    root = Path(tempfile.mkdtemp()) / "workspace"
    sb = SandboxRunner(root=root, timeout=5.0)

    # 正常命令
    ok, out = sb.run_command("echo hello-sandbox")
    print(f"  正常命令 echo -> ok={ok}, out={out!r}")
    assert ok and "hello-sandbox" in out

    # 危险命令
    for cmd in ("rm -rf /", "shutdown -h now", "mkfs.ext4 /dev/sda"):
        try:
            sb.run_command(cmd)
            raise AssertionError(f"危险命令未被拦截: {cmd}")
        except PermissionError as e:
            print(f"  危险命令被拒: {cmd!r} -> {e}")

    # 路径越界
    try:
        sb.assert_inside("../../etc/passwd")
        raise AssertionError("越界路径未被拦截")
    except PermissionError as e:
        print(f"  越界路径被拒 -> {e}")

    inside = sb.assert_inside("sub/a.txt")
    print(f"  合法路径解析 -> {inside}")
    print("  沙箱拦截符合预期 ✔")


if __name__ == "__main__":
    test_permissions()
    test_hitl()
    test_sandbox()
    print("\n全部 P7 验证通过")
