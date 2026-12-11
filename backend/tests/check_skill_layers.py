# -*- coding: utf-8 -*-
"""验证技能三层：Provider 发现 → Registry 去重/优先级 → Consumer 按需加载。"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plexus.harness.prompt import render_system_prompt
from plexus.model import ModelSettings
from plexus.runtime import build_runtime
from plexus.skills import (
    BuiltinSkillProvider,
    DirectorySkillProvider,
    HttpSkillProvider,
    Skill,
    SkillConsumer,
    SkillManager,
    SkillRegistry,
)


def check_providers_and_priority() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "shared").mkdir()
        (root / "shared" / "SKILL.md").write_text(
            "---\n"
            "name: shared\n"
            "description: 目录版本\n"
            "tools: [read_file]\n"
            "enabled: true\n"
            "---\n"
            "DIR INSTRUCTIONS\n",
            encoding="utf-8",
        )
        (root / "extra.md").write_text(
            "---\nname: extra\ndescription: 目录独有\n---\nEXTRA\n",
            encoding="utf-8",
        )
        reg = SkillRegistry()
        manager = SkillManager(reg, [
            BuiltinSkillProvider(
                [Skill(name="shared", description="内置版本", instructions="BUILTIN")],
                priority=10,
            ),
            DirectorySkillProvider(root, priority=50),
        ])
        loaded = manager.reload()
        assert {s.name for s in loaded} == {"shared", "extra"}, loaded
        shared = reg.find("shared")
        assert shared is not None
        assert shared.source == "dir" and shared.priority == 50, shared
        assert shared.description == "目录版本" and shared.instructions == "DIR INSTRUCTIONS"

        # 删掉目录覆盖后，内置版本应重新出现（整体重建，而不是只摘除来源）
        (root / "shared" / "SKILL.md").unlink()
        manager.reload()
        shared = reg.find("shared")
        assert shared is not None
        assert shared.source == "builtin" and shared.description == "内置版本", shared
    print("  ✅ Provider：内置/目录发现、同名去重、高优先级覆盖、重载回退")


def check_registry_priority() -> None:
    reg = SkillRegistry()
    reg.upsert(Skill(name="x", description="low", instructions="LOW"), 10)
    reg.upsert(Skill(name="x", description="high", instructions="HIGH"), 50)
    skill = reg.find("x")
    assert skill is not None and skill.description == "high" and skill.priority == 50

    # 低优先级只补空字段，不改写高优先级正文
    reg.upsert(Skill(name="m", description="", instructions=""), 50)
    reg.upsert(Skill(name="m", description="from low", instructions="LOW"), 10)
    merged = reg.find("m")
    assert merged is not None
    assert merged.description == "from low" and merged.instructions == "LOW"

    # 手动关闭状态跨 reset 保留
    reg.disable("x", manual=True)
    reg.reset()
    reg.upsert(Skill(name="x", description="high", instructions="HIGH"), 50)
    assert reg.find("x").enabled is False
    reg.enable("x")
    assert reg.find("x").enabled is True and not reg.is_manual_disabled("x")
    print("  ✅ Registry：优先级覆盖 / 空字段合并 / 手动关闭跨重载保留")


def check_consumer() -> None:
    reg = SkillRegistry()
    reg.register(Skill(
        name="alpha",
        description="A skill",
        instructions="ALPHA INSTRUCTIONS",
        tools=["read_file"],
    ))
    reg.register(Skill(
        name="beta",
        description="B skill",
        instructions="BETA INSTRUCTIONS",
    ))
    reg.enable("alpha")

    consumer = SkillConsumer(reg)
    assert consumer.render_catalog() == ["- alpha: A skill"]
    tool = consumer.make_load_tool()
    assert tool.name == "load_skill"
    loaded = tool.invoke({"name": "alpha"})
    assert "ALPHA INSTRUCTIONS" in loaded and "read_file" in loaded
    assert "未启用" in tool.invoke({"name": "beta"})
    assert "不存在" in tool.invoke({"name": "missing"})

    prompt = render_system_prompt(skill_catalog=consumer.render_catalog())
    assert "load_skill" in prompt and "- alpha: A skill" in prompt
    assert "ALPHA INSTRUCTIONS" not in prompt
    print("  ✅ Consumer：目录注入 / load_skill 按需加载 / 能力门拒绝")


def check_http_provider() -> None:
    payload = json.dumps({
        "skills": [{
            "name": "remote_demo",
            "description": "远程技能",
            "instructions": "REMOTE INSTRUCTIONS",
            "tools": ["read_file"],
        }],
    }, ensure_ascii=False).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args) -> None:  # noqa: ANN002
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/skills.json"
        skills = HttpSkillProvider(url, priority=30).discover()
    finally:
        server.shutdown()
        thread.join(timeout=5)
    assert len(skills) == 1
    skill = skills[0]
    assert skill.name == "remote_demo" and skill.source == "remote"
    assert skill.priority == 30 and skill.instructions == "REMOTE INSTRUCTIONS"
    print("  ✅ HttpProvider：远程 JSON 清单解析")


async def check_runtime_consumer() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        rt = build_runtime(
            agent_log_path=root / "agent.jsonl",
            session_flush=lambda: None,
            hitl_prune=lambda: None,
            scheduler_state_path=root / "sched.json",
            model_settings=ModelSettings(
                config_path=root / "model.json",
                env_path=root / ".env",
            ),
            skills_dir=root / "skills",
        )
        await rt.start()
        try:
            tool_names = [
                "read_file", "list_dir", "write_file", "run_shell",
                "web_fetch", "add", "multiply", "load_skill",
            ]
            catalog = rt.skill_catalog(tool_names)
            assert any(line.startswith("- file_read:") for line in catalog), catalog
            loaded = rt.load_skill_tool().invoke({"name": "file_read"})
            assert "read_file" in loaded
            providers = rt.status()["skill_providers"]
            assert {p["id"] for p in providers} >= {"builtin", "dir"}, providers
        finally:
            await rt.stop()
    print("  ✅ Runtime：目录注入 / load_skill 工具 / Provider 状态快照")


def main() -> None:
    print("== 技能三层验证 ==")
    check_providers_and_priority()
    check_registry_priority()
    check_consumer()
    check_http_provider()
    asyncio.run(check_runtime_consumer())
    print("ALL PASS")


if __name__ == "__main__":
    main()
