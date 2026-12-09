# -*- coding: utf-8 -*-
"""runtime/builder.py —— 把微内核、能力包、调度器、可观测性接成一个运行时

api/app.py 启动时构建一次，负责：
  - Kernel 插件生命周期（harness_core / skills / scheduler / observability）
  - SkillRegistry 的能力门：按本次实际可用的工具集自动 enable/disable
  - Scheduler 的真实后台任务（会话批量落盘、审批历史清理）
  - AgentLogger 的结构化事件落盘

这些能力此前都是独立模块，没有被主循环使用；本模块是唯一的接线点，
保持 api 层只做 HTTP/SSE 适配，不重复实现业务。
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..kernel import Kernel, Plugin, PluginContext
from ..model import ModelPlugin, ModelSettings
from ..observability import AgentLogger
from ..scheduler import Job, Scheduler
from ..skills import Skill, SkillRegistry
 

# --------------------------------------------------------------------------- #
# 内置能力包（能力门默认关，由 Runtime.sync_skills 按工具可用性显式开启）
# --------------------------------------------------------------------------- #

def builtin_skills() -> List[Skill]:
    return [
        Skill(
            name="file_read",
            description="读取工作区文件、列目录",
            instructions="读文件/看目录用 read_file / list_dir，路径直接传给工具，不要先问用户。",
            tools=["read_file", "list_dir"],
        ),
        Skill(
            name="file_write",
            description="在工作区内写文件",
            instructions="改文件用 write_file；成功后把文件路径写进回复。",
            tools=["write_file"],
            deps=["file_read"],
        ),
        Skill(
            name="shell_ops",
            description="执行本地命令",
            instructions="跑命令用 run_shell；失败先看 stderr 再换办法。",
            tools=["run_shell"],
        ),
        Skill(
            name="web_research",
            description="抓取网页内容",
            instructions="联网取内容用 web_fetch；引用来源 URL。",
            tools=["web_fetch"],
        ),
    ]


# --------------------------------------------------------------------------- #
# 插件：每个子系统一个，由 Kernel 负责依赖顺序与生命周期
# --------------------------------------------------------------------------- #

class ObservabilityPlugin(Plugin):
    name = "observability"
    version = "0.1.0"
    capabilities = ["observability.events"]

    def __init__(self, logger: AgentLogger) -> None:
        self.logger = logger

    async def start(self, ctx: PluginContext) -> None:
        self.logger.log("runtime", {"event": "observability.start"}, 0)
        ctx.log(f"可观测性已启用: {self.logger.file}")


class HarnessCorePlugin(Plugin):
    name = "harness_core"
    version = "0.1.0"
    capabilities = ["harness.loop"]
    config_defaults = {"max_steps": 200}

    def __init__(self, max_steps: int = 200) -> None:
        self.max_steps = max_steps
        self.started_at: Optional[float] = None
        self.config_defaults = {"max_steps": max_steps}

    async def start(self, ctx: PluginContext) -> None:
        self.started_at = time.time()
        self.max_steps = int(ctx.config.get("max_steps", self.max_steps))
        ctx.log(f"主循环已启用（max_steps={self.max_steps}）")

    async def stop(self, ctx: PluginContext) -> None:
        ctx.log("主循环已停止")


class SkillsPlugin(Plugin):
    name = "skills"
    version = "0.1.0"
    deps = ["harness_core"]
    capabilities = ["skills.registry"]

    def __init__(self, registry: SkillRegistry) -> None:
        self.registry = registry

    async def install(self, ctx: PluginContext) -> None:
        for skill in builtin_skills():
            if self.registry.find(skill.name) is None:
                self.registry.register(skill)

    async def start(self, ctx: PluginContext) -> None:
        ctx.log(f"能力包已登记: {self.registry.list()}")


class SchedulerPlugin(Plugin):
    name = "scheduler"
    version = "0.1.0"
    deps = ["harness_core"]
    capabilities = ["scheduler"]

    def __init__(
        self,
        scheduler: Scheduler,
        *,
        session_flush: Callable[[], Any],
        hitl_prune: Callable[[], Any],
        flush_interval: float = 2.0,
        prune_interval: float = 60.0,
    ) -> None:
        self.scheduler = scheduler
        self.session_flush = session_flush
        self.hitl_prune = hitl_prune
        self.flush_interval = flush_interval
        self.prune_interval = prune_interval
        self.config_defaults = {
            "flush_interval": flush_interval,
            "prune_interval": prune_interval,
        }

    async def start(self, ctx: PluginContext) -> None:
        self.flush_interval = float(
            ctx.config.get("flush_interval", self.flush_interval)
        )
        self.prune_interval = float(
            ctx.config.get("prune_interval", self.prune_interval)
        )
        self.scheduler.interval("session-flush", self.flush_interval, self.session_flush)
        self.scheduler.interval("hitl-prune", self.prune_interval, self.hitl_prune)
        self.scheduler.start()
        ctx.log(
            f"调度器已启动（flush={self.flush_interval}s, prune={self.prune_interval}s）"
        )

    async def stop(self, ctx: PluginContext) -> None:
        await self.scheduler.stop()
        ctx.log("调度器已停止")


# --------------------------------------------------------------------------- #
# Runtime
# --------------------------------------------------------------------------- #

@dataclass
class Runtime:
    kernel: Kernel
    skills: SkillRegistry
    scheduler: Scheduler
    agent_log: AgentLogger
    model_settings: ModelSettings
    plugins: Dict[str, Plugin]

    async def start(self) -> None:
        # 能力门默认关：显式授予各插件声明的能力
        self.kernel.grant(
            "observability.events", "harness.loop",
            "skills.registry", "scheduler", "model.access",
        )
        await self.kernel.bootstrap()

    async def stop(self) -> None:
        await self.kernel.shutdown()

    # ---- 能力包：按本次实际可用工具开启，缺工具的能力自动关闭 ----
    def sync_skills(self, tool_names: List[str]) -> List[Skill]:
        available = set(tool_names)
        for name in self.skills.list():
            skill = self.skills.find(name)
            if skill is None:
                continue
            if skill.tools and set(skill.tools) <= available:
                try:
                    self.skills.enable(name)
                except (KeyError, RuntimeError):
                    # 依赖未启用：保持关闭，等下一轮工具齐全再开
                    self.skills.disable(name)
            else:
                self.skills.disable(name)
        return [
            s for s in (self.skills.find(n) for n in self.skills.list())
            if s is not None and s.enabled
        ]

    def skill_instructions(self, tool_names: List[str]) -> List[str]:
        return [s.instructions for s in self.sync_skills(tool_names) if s.instructions]

    # ---- 状态快照（/api/kernel/status 与测试用） ----
    def status(self) -> Dict[str, Any]:
        return {
            "kernel": {
                "plugins": self.kernel.plugins,
                "started": self.kernel.started,
                "capabilities": sorted(self.kernel.capabilities()),
            },
            "skills": [
                {
                    "name": s.name,
                    "enabled": s.enabled,
                    "tools": list(s.tools),
                    "deps": list(s.deps),
                }
                for s in (self.skills.find(n) for n in self.skills.list())
                if s is not None
            ],
            "scheduler": {
                "running": self.scheduler.running,
                "jobs": [
                    {
                        "name": j.name,
                        "times": j.times,
                        "interval": j.interval,
                        "at": j.at,
                        "cron": j.cron,
                        "enabled": j.enabled,
                        "last_run": j.last_run,
                        "next_run": self.scheduler.next_run(j),
                    }
                    for j in self.scheduler.jobs
                ],
            },
            "observability": {
                "log_file": str(self.agent_log.file) if self.agent_log.file else None,
                "events": len(self.agent_log.export()),
            },
            "model": self.plugins["model"].snapshot(),
        }


def build_runtime(
    *,
    agent_log_path: str | Path | None,
    session_flush: Callable[[], Any],
    hitl_prune: Callable[[], Any],
    max_steps: int = 200,
    flush_interval: float = 2.0,
    prune_interval: float = 60.0,
    scheduler_state_path: str | Path | None = None,
    kernel_config: Dict[str, dict] | None = None,
    model_settings: ModelSettings | None = None,
) -> Runtime:
    log = AgentLogger(agent_log_path)
    skills = SkillRegistry()
    if scheduler_state_path is None:
        scheduler_state_path = os.getenv("PLEXUS_SCHEDULER_STATE") or (
            Path(__file__).resolve().parents[2] / "data" / "scheduler.json"
        )
    scheduler = Scheduler(state_path=scheduler_state_path)
    model_settings = model_settings or ModelSettings()
    kernel = Kernel()
    plugins: Dict[str, Plugin] = {
        "model": ModelPlugin(model_settings),
        "observability": ObservabilityPlugin(log),
        "harness_core": HarnessCorePlugin(max_steps=max_steps),
        "skills": SkillsPlugin(skills),
        "scheduler": SchedulerPlugin(
            scheduler,
            session_flush=session_flush,
            hitl_prune=hitl_prune,
            flush_interval=flush_interval,
            prune_interval=prune_interval,
        ),
    }
    overrides = kernel_config or {}
    for plugin in plugins.values():
        kernel.register(plugin, config=overrides.get(plugin.name))
    return Runtime(
        kernel=kernel,
        skills=skills,
        scheduler=scheduler,
        agent_log=log,
        model_settings=model_settings,
        plugins=plugins,
    )


__all__ = [
    "Runtime",
    "build_runtime",
    "builtin_skills",
    "ObservabilityPlugin",
    "HarnessCorePlugin",
    "SkillsPlugin",
    "SchedulerPlugin",
    "ModelPlugin",
]
