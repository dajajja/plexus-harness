# -*- coding: utf-8 -*-
"""runtime/builder.py —— 把微内核、能力包、调度器、可观测性接成一个运行时

api/app.py 启动时构建一次，负责：
  - Kernel 插件生命周期（harness_core / skills / scheduler / observability）
  - 技能三层：Provider 发现 → Registry 注册/去重/优先级 → Consumer 按需加载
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
from ..mcp import MCPManager
from ..model import ModelPlugin, ModelSettings
from ..observability import AgentLogger
from ..scheduler import Job, Scheduler
from ..security.permissions import PermissionLevel, PermissionManager, preset_permissions
from ..skills import (
    Skill,
    SkillConsumer,
    SkillManager,
    SkillRegistry,
    default_providers,
    default_skills_dir,
)
from ..tools import ToolRegistry
 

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

    def __init__(self, manager: SkillManager) -> None:
        self.manager = manager

    async def install(self, ctx: PluginContext) -> None:
        loaded = self.manager.reload()
        if loaded:
            ctx.log(f"技能已加载: {[s.name for s in loaded]}")
        for info in self.manager.snapshot():
            if info.get("error"):
                ctx.log(f"技能来源 {info['id']} 加载失败: {info['error']}")

    async def start(self, ctx: PluginContext) -> None:
        ctx.log(f"能力包已登记: {self.manager.registry.list()}")

    def reload_from_dir(self) -> List[Skill]:
        """重新发现全部 Provider，返回其中来自目录的技能（兼容旧 API）。"""
        loaded = self.manager.reload()
        return [skill for skill in loaded if skill.source == "dir"]


class MCPPlugin(Plugin):
    name = "mcp"
    version = "0.1.0"
    deps = ["harness_core"]
    capabilities = ["mcp.tools"]

    def __init__(self, manager: MCPManager) -> None:
        self.manager = manager

    async def start(self, ctx: PluginContext) -> None:
        await self.manager.start()
        info = self.manager.summary()
        ctx.log(
            f"MCP 已连接 {info['connected']}/{len(info['servers'])} 个 server，"
            f"工具 {info['tool_count']} 个"
        )

    async def stop(self, ctx: PluginContext) -> None:
        await self.manager.stop()
        ctx.log("MCP 连接已关闭")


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
    skill_manager: SkillManager
    skill_consumer: SkillConsumer
    tools: ToolRegistry
    mcp: MCPManager
    permissions: PermissionManager
    scheduler: Scheduler
    agent_log: AgentLogger
    model_settings: ModelSettings
    plugins: Dict[str, Plugin]
    skills_dir: Optional[Path] = None

    async def start(self) -> None:
        # 能力门默认关：显式授予各插件声明的能力
        self.kernel.grant(
            "observability.events", "harness.loop",
            "skills.registry", "scheduler", "model.access", "mcp.tools",
        )
        await self.kernel.bootstrap()
        # MCP 工具是启动过程中登记的，bootstrap 后统一补权限表
        self.refresh_tool_permissions()

    async def stop(self) -> None:
        await self.kernel.shutdown()

    # ---- 动态工具（MCP）与权限 ----
    def refresh_tool_permissions(self) -> None:
        """把 ToolRegistry 里的工具权限声明同步进 PermissionManager。"""
        for name, level in self.tools.permission_map().items():
            try:
                self.permissions.require(name, PermissionLevel(level))
            except ValueError:
                self.permissions.require(name, PermissionLevel.FULL_ACCESS)

    def dynamic_tools(self) -> List[Any]:
        """运行时注册的工具（MCP 等），与内置工具合并后交给主循环。"""
        return self.tools.list()

    def reload_skills(self) -> List[Skill]:
        plugin = self.plugins.get("skills")
        if not isinstance(plugin, SkillsPlugin):
            return []
        return plugin.reload_from_dir()

    # ---- 能力包：按本次实际可用工具开启，缺工具的能力自动关闭 ----
    def sync_skills(self, tool_names: List[str]) -> List[Skill]:
        available = set(tool_names)
        for name in self.skills.list():
            skill = self.skills.find(name)
            if skill is None:
                continue
            # 用户在设置页手动关掉的技能，自动同步不再打开
            if self.skills.is_manual_disabled(name):
                self.skills.disable(name)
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
        """兼容旧调用：返回已启用技能的完整指令。新代码用 skill_catalog。"""
        return [s.instructions for s in self.sync_skills(tool_names) if s.instructions]

    def skill_catalog(self, tool_names: List[str]) -> List[str]:
        """按可用工具同步能力门，返回给模型的技能目录（不含正文）。"""
        self.sync_skills(tool_names)
        return self.skill_consumer.render_catalog()

    def load_skill_tool(self) -> Any:
        """构造本轮可用的 load_skill 工具。"""
        return self.skill_consumer.make_load_tool()

    # ---- 状态快照（/api/kernel/status 与测试用） ----
    def status(self) -> Dict[str, Any]:
        return {
            "kernel": {
                "plugins": self.kernel.plugins,
                "started": self.kernel.started,
                "capabilities": sorted(self.kernel.capabilities()),
            },
            "skills": self.skills.snapshot(),
            "skill_providers": self.skill_manager.snapshot(),
            "mcp": self.mcp.summary(),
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
    skills_dir: str | Path | None = None,
    mcp_config_path: str | Path | None = None,
) -> Runtime:
    log = AgentLogger(agent_log_path)
    skills = SkillRegistry()
    skills_path = Path(skills_dir) if skills_dir else default_skills_dir()
    skill_manager = SkillManager(
        skills,
        default_providers(builtin_skills(), skills_dir=skills_path),
    )
    skill_consumer = SkillConsumer(skills)
    tools = ToolRegistry()
    mcp = MCPManager(config_path=mcp_config_path, registry=tools)
    permissions = preset_permissions()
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
        "skills": SkillsPlugin(skill_manager),
        "mcp": MCPPlugin(mcp),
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
    runtime = Runtime(
        kernel=kernel,
        skills=skills,
        skill_manager=skill_manager,
        skill_consumer=skill_consumer,
        tools=tools,
        mcp=mcp,
        permissions=permissions,
        scheduler=scheduler,
        agent_log=log,
        model_settings=model_settings,
        plugins=plugins,
        skills_dir=skills_path,
    )
    # MCP 连接/断开时同步刷新权限表
    mcp.on_change = runtime.refresh_tool_permissions
    return runtime


__all__ = [
    "Runtime",
    "build_runtime",
    "builtin_skills",
    "ObservabilityPlugin",
    "HarnessCorePlugin",
    "SkillsPlugin",
    "MCPPlugin",
    "SchedulerPlugin",
    "ModelPlugin",
]
