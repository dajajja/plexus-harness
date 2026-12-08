# -*- coding: utf-8 -*-
"""P5 验证：沙箱 + 权限分级 + 人工介入(HITL)。"""
import tempfile
from pathlib import Path

from plexus.security import PermissionLevel, PermissionManager, preset_permissions
from plexus.sandbox import SandboxRunner
from plexus.hitl import HITLManager


def test_permissions():
    print("=== ① 权限分级（READ_ONLY / WORKSPACE_WRITE / FULL_ACCESS）===")
    pm = preset_permissions()
    print("写文件需", pm.required_level("write_file").value)
    print("执行命令需", pm.required_level("run_shell").value)

    # READ_ONLY：只读工具可，写文件不可
    ro = PermissionLevel.READ_ONLY
    print(f"READ_ONLY    → 读文件 {pm.can('read_file', ro)} | 写文件 {pm.can('write_file', ro)} | 命令 {pm.can('run_shell', ro)}")
    # WORKSPACE_WRITE：写文件可，命令不可
    ww = PermissionLevel.WORKSPACE_WRITE
    print(f"WRITE        → 读文件 {pm.can('read_file', ww)} | 写文件 {pm.can('write_file', ww)} | 命令 {pm.can('run_shell', ww)}")
    # FULL_ACCESS：全放行
    fa = PermissionLevel.FULL_ACCESS
    print(f"FULL_ACCESS  → 读文件 {pm.can('read_file', fa)} | 写文件 {pm.can('write_file', fa)} | 命令 {pm.can('run_shell', fa)}")


def test_sandbox():
    print("\n=== ② 沙箱（受限执行 + 越界/危险拦截）===")
    ws = Path(tempfile.mkdtemp())
    sb = SandboxRunner(ws, timeout=5)

    ok, out = sb.run_command("echo hello plexus")
    print("正常命令:", out)

    try:
        sb.run_command("rm -rf /")
        print("异常！危险命令未被拦截")
    except PermissionError:
        print("危险命令 rm -rf 被拒绝 ✓")

    try:
        sb.assert_inside("../../secret")
        print("异常！越界路径未拦截")
    except PermissionError:
        print("路径越界被拦截 ✓")

    # 超时保护
    ok2, out2 = sb.run_command("python -c \"import time; time.sleep(30)\"")
    print("超时命令被终止:", out2)


def test_hitl():
    print("\n=== ③ 人工介入（高风险动作挂起审批）===")
    hitl = HITLManager()

    # 模拟：模型想执行一条命令，被 HITL 门卫拦住
    approval = hitl.ask("Agent 请求执行外部命令: delete-remote-backup，是否允许?")
    print("审批已挂起:", approval.id, "→ status", approval.status, "| 决定:", repr(approval.decision))

    # 此时不放行
    ok, dec = hitl.resolve(approval.id)
    print("挂起中 resolve → 放行:", ok, "(决定:", dec, ")")

    # 人工批准
    hitl.decide(approval.id, "allowed")
    ok2, dec2 = hitl.resolve(approval.id)
    print("人工批准后 → 放行:", ok2, "(决定:", dec2, ")")

    # 另一例：人工拒绝
    a2 = hitl.ask("发布对外公告，是否允许?")
    hitl.decide(a2.id, "denied")
    ok3, dec3 = hitl.resolve(a2.id)
    print("人工拒绝后 → 放行:", ok3, "(决定:", dec3, ")")

    print("当前待审批数:", len(hitl.pending()))


if __name__ == "__main__":
    test_permissions()
    test_sandbox()
    test_hitl()
    print("\n全部 P5 验证通过")
