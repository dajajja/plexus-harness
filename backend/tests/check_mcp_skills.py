# -*- coding: utf-8 -*-
"""MCP 接入 + 技能目录加载的闭环验证（不依赖网络 / 外部 server）。"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plexus.mcp import MCPManager
from plexus.runtime.builder import build_runtime
from plexus.security.permissions import PermissionLevel, filter_tools, preset_permissions
from plexus.skills import Skill, SkillRegistry, load_skills_from_dir
from plexus.tools import ToolRegistry

FAKE_SERVER = Path(__file__).with_name("_fake_mcp_server.py")


def check_skill_loader() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        d = root / "git_flow"
        d.mkdir()
        (d / "SKILL.md").write_text(
            "---\n"
            "name: git_flow\n"
            "description: Git 提交流程\n"
            "tools: [run_shell]\n"
            "deps: []\n"
            "enabled: true\n"
            "---\n"
            "提交前先跑 git status。\n",
            encoding="utf-8",
        )
        (root / "review.md").write_text(
            "---\nname: review\ndescription: 代码审查\n---\n逐行看 diff。\n",
            encoding="utf-8",
        )
        skills = load_skills_from_dir(root)
        names = {s.name for s in skills}
        assert names == {"git_flow", "review"}, names
        git = next(s for s in skills if s.name == "git_flow")
        assert git.tools == ["run_shell"], git.tools
        assert "git status" in git.instructions
        assert git.source == "dir"
        print("  ✅ 技能目录加载（SKILL.md frontmatter + 平铺 md）")


def check_skill_registry() -> None:
    reg = SkillRegistry()
    reg.register(Skill(name="a", description="A", tools=["t1"]))
    reg.register(Skill(name="b", description="B", tools=["t2"], deps=["a"]))
    reg.enable("a")
    reg.enable("b")
    assert reg.load("b").enabled
    reg.disable("a", manual=True)
    assert reg.is_manual_disabled("a")
    reg.enable("a")
    assert not reg.is_manual_disabled("a")
    reg.replace_source("dir", [Skill(name="c", description="C")])
    assert "c" in reg.list() and reg.find("c").source == "dir"
    reg.remove_source("dir")
    assert "c" not in reg.list()
    print("  ✅ 技能注册表：依赖门 / 手动开关 / 目录整体替换")


def check_tool_registry() -> None:
    from langchain_core.tools import tool

    @tool
    def demo(x: str) -> str:
        """demo tool"""
        return x

    reg = ToolRegistry()
    reg.register(demo, source="mcp:demo", permission="read_only")
    assert reg.get("demo") is not None
    assert reg.permission_map()["demo"] == "read_only"
    assert reg.snapshot()[0]["source"] == "mcp:demo"
    assert reg.unregister_source("mcp:demo") == 1
    assert len(reg) == 0
    print("  ✅ 动态工具注册表：登记 / 权限 / 按来源摘除")


async def check_mcp_manager() -> None:
    with tempfile.TemporaryDirectory() as td:
        cfg_path = Path(td) / "mcp.json"
        mgr = MCPManager(config_path=cfg_path)
        await mgr.start()
        server = await mgr.upsert("probe", {
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(FAKE_SERVER)],
            "permission": "read_only",
            "timeout": 30,
        })
        assert server["status"] == "ready", server
        summary = mgr.summary()
        assert summary["connected"] == 1 and summary["tool_count"] == 2, summary
        names = {t.name for t in mgr.tools()}
        assert names == {"mcp__probe__add", "mcp__probe__echo"}, names

        # 权限：read_only 工具在只读模式下放行
        pm = preset_permissions()
        for name, level in mgr.permission_map().items():
            pm.require(name, PermissionLevel(level))
        allowed = filter_tools(mgr.tools(), PermissionLevel.READ_ONLY, pm)
        assert len(allowed) == 2

        # 经 LangChain 包装后真实调用
        add = next(t for t in mgr.tools() if t.name.endswith("__add"))
        out = await add.ainvoke({"a": 2, "b": 40})
        assert "42" in out, out

        # 配置落盘 + 重启恢复
        assert cfg_path.is_file()
        saved = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert "probe" in saved["mcpServers"]

        await mgr.remove("probe")
        assert mgr.summary()["tool_count"] == 0
        await mgr.stop()
    print("  ✅ MCP：stdio 连接 / 工具桥接 / 权限 / 调用 / 配置落盘")


async def check_runtime_wiring() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        cfg_path = root / "mcp.json"
        cfg_path.write_text(json.dumps({
            "mcpServers": {
                "probe": {
                    "transport": "stdio",
                    "command": sys.executable,
                    "args": [str(FAKE_SERVER)],
                    "permission": "read_only",
                    "timeout": 30,
                }
            }
        }, ensure_ascii=False), encoding="utf-8")
        skills_dir = root / "skills"
        (skills_dir / "demo").mkdir(parents=True)
        (skills_dir / "demo" / "SKILL.md").write_text(
            "---\nname: demo\ndescription: demo skill\ntools: [mcp__probe__add]\n---\n调用 add。\n",
            encoding="utf-8",
        )

        rt = build_runtime(
            agent_log_path=root / "agent.jsonl",
            session_flush=lambda: None,
            hitl_prune=lambda: None,
            scheduler_state_path=root / "sched.json",
            skills_dir=skills_dir,
            mcp_config_path=cfg_path,
        )
        await rt.start()
        try:
            assert "mcp" in rt.kernel.started, rt.kernel.started
            assert len(rt.dynamic_tools()) == 2
            assert rt.permissions.can("mcp__probe__add", PermissionLevel.READ_ONLY)
            enabled = rt.sync_skills([t.name for t in rt.dynamic_tools()])
            assert "demo" in [s.name for s in enabled], [s.name for s in enabled]
            # 手动关闭后，自动 sync 不再打开
            rt.skills.disable("demo", manual=True)
            enabled = rt.sync_skills([t.name for t in rt.dynamic_tools()])
            assert "demo" not in [s.name for s in enabled]
        finally:
            await rt.stop()
    print("  ✅ Runtime 接线：MCP 插件 / 动态工具 / 权限表 / 技能自动开关")


def main() -> None:
    print("== MCP + Skills 验证 ==")
    check_skill_loader()
    check_skill_registry()
    check_tool_registry()
    asyncio.run(check_mcp_manager())
    asyncio.run(check_runtime_wiring())
    print("ALL PASS")


if __name__ == "__main__":
    main()
