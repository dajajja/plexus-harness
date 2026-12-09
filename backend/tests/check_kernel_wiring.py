# -*- coding: utf-8 -*-
"""check_kernel_wiring.py —— 验证 kernel / skills / scheduler / logger / delegation 接线。"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plexus.delegation import Delegator
from plexus.model import ModelSettings
from plexus.observability import AgentLogger
from plexus.runtime import build_runtime
from plexus.scheduler import CronSpec, Scheduler


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        log_path = Path(tmp) / "agent.jsonl"
        counters = {"flush": 0, "prune": 0}
        rt = build_runtime(
            agent_log_path=log_path,
            session_flush=lambda: counters.__setitem__("flush", counters["flush"] + 1),
            hitl_prune=lambda: counters.__setitem__("prune", counters["prune"] + 1),
            max_steps=123,
            flush_interval=0.05,
            prune_interval=0.05,
            scheduler_state_path=Path(tmp) / "scheduler.json",
            model_settings=ModelSettings(
                config_path=Path(tmp) / "model_config.json",
                env_path=Path(tmp) / ".env",
            ),
        )
        await rt.start()
        assert rt.kernel.started == [
            "model", "observability", "harness_core", "skills", "mcp", "scheduler",
        ], rt.kernel.started
        assert "harness.loop" in rt.kernel.capabilities()
        assert "model.access" in rt.kernel.capabilities()
        assert rt.scheduler.running
        assert {j.name for j in rt.scheduler.jobs} == {"session-flush", "hitl-prune"}

        await asyncio.sleep(0.3)
        assert counters["flush"] > 0 and counters["prune"] > 0, counters

        all_tools = [
            "read_file", "list_dir", "write_file", "run_shell",
            "web_fetch", "add", "multiply",
        ]
        assert {s.name for s in rt.sync_skills(all_tools)} == {
            "file_read", "file_write", "shell_ops", "web_research",
        }
        assert {s.name for s in rt.sync_skills(
            ["read_file", "list_dir", "web_fetch", "add"]
        )} == {"file_read", "web_research"}

        rt.agent_log.log("test_event", {"ok": True}, 7)
        lines = log_path.read_text(encoding="utf-8").splitlines()
        assert any(json.loads(line)["kind"] == "test_event" for line in lines)

        # AgentLogger 内存固定窗口，文件仍保留全量
        window_log = AgentLogger(Path(tmp) / "window.jsonl", max_events=2)
        for i in range(5):
            window_log.log("evt", {"i": i})
        assert len(window_log.export()) == 2
        assert len((Path(tmp) / "window.jsonl").read_text(encoding="utf-8").splitlines()) == 5

        # cron 匹配（含周日 7 归一化）
        weekdays = CronSpec.parse("30 2 * * 1-5")
        assert weekdays.matches(time.strptime("2026-12-03 02:30", "%Y-%m-%d %H:%M"))
        assert not weekdays.matches(time.strptime("2026-12-06 02:30", "%Y-%m-%d %H:%M"))
        sunday = CronSpec.parse("0 9 * * 7")
        assert sunday.matches(time.strptime("2026-12-06 09:00", "%Y-%m-%d %H:%M"))

        async def async_runner(desc: str, ctx: str) -> str:
            await asyncio.sleep(0)
            return f"{ctx}/{desc}"

        d = Delegator(async_runner, max_subtasks=4)
        assert [s.result for s in await d.run("root", ["a", "b"])] == ["root/a", "root/b"]
        assert [s.result for s in await d.run("root", ["c", "d"], parallel=True)] == [
            "root/c", "root/d",
        ]

        def sync_runner(desc: str, ctx: str) -> str:
            return f"{ctx}-{desc}"

        assert (await Delegator(sync_runner).run("root", ["e"]))[0].result == "root-e"

        # 子任务进度回调（供 /api/delegate/stream 转 SSE）
        events = []
        d2 = Delegator(
            async_runner,
            max_subtasks=4,
            on_event=lambda kind, st: events.append((kind, st.id)),
        )
        await d2.run("root", ["x", "y"])
        assert [kind for kind, _ in events] == [
            "subtask_start", "subtask_done",
            "subtask_start", "subtask_done",
        ], events

        status = rt.status()
        assert status["scheduler"]["running"] is True
        assert status["kernel"]["started"] == rt.kernel.started
        assert status["model"]["provider"] in ("ollama", "openai")
        assert "has_api_key" in status["model"]
        assert {"name", "cron", "next_run", "last_run"} <= set(
            status["scheduler"]["jobs"][0]
        )

        # cron 注册 + 状态快照
        rt.scheduler.cron("cron-check", "* * * * *", lambda: None)
        cron_job = next(j for j in rt.scheduler.jobs if j.name == "cron-check")
        assert cron_job.cron == "* * * * *" and cron_job.cron_spec is not None
        assert rt.scheduler.next_run(cron_job) is not None
        assert any(
            j["name"] == "cron-check" and j["cron"] == "* * * * *"
            for j in rt.status()["scheduler"]["jobs"]
        )

        # 持久化：同一 state 文件重建调度器，任务应恢复（fn 待重新绑定）
        state_file = Path(tmp) / "scheduler.json"
        assert state_file.exists()
        restored = Scheduler(state_path=state_file)
        restored_names = {j.name for j in restored.jobs}
        assert {"session-flush", "hitl-prune", "cron-check"} <= restored_names
        assert all(j.fn is None for j in restored.jobs if j.name == "cron-check")

        # 配置中心 + 运行时重启 / 重载
        merged = await rt.kernel.reconfigure("harness_core", {"max_steps": 77})
        assert merged["max_steps"] == 77
        assert rt.kernel.config.all("harness_core")["max_steps"] == 77
        assert await rt.kernel.restart("harness_core") is True
        assert rt.plugins["harness_core"].max_steps == 77
        assert await rt.kernel.restart("scheduler") is True
        assert rt.scheduler.running
        assert await rt.kernel.reload("scheduler") is True
        assert rt.scheduler.running

        await rt.stop()
        assert not rt.scheduler.running and rt.kernel.started == []

    print("ALL PASS")


if __name__ == "__main__":
    asyncio.run(main())
