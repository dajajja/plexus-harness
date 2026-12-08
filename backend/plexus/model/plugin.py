# -*- coding: utf-8 -*-
"""模型模块的内核插件。

模型接入本身由 ModelSettings 负责；这个插件只做三件事：
  - 把模型配置纳入 Kernel 生命周期 / 配置中心
  - 启动时把配置应用到进程环境
  - 向 /api/kernel/status 暴露模型模块快照
"""
from __future__ import annotations

import time
from typing import Any, Dict, Optional

from ..kernel import Plugin, PluginContext
from .settings import ModelSettings


class ModelPlugin(Plugin):
    name = "model"
    version = "0.1.0"
    capabilities = ["model.access"]

    def __init__(self, settings: Optional[ModelSettings] = None) -> None:
        self.settings = settings or ModelSettings()
        self.config_defaults = self.settings.load()
        self.started_at: Optional[float] = None

    async def start(self, ctx: PluginContext) -> None:
        cfg = {
            key: value
            for key, value in (ctx.config or {}).items()
            if key in (
                "provider",
                "ollama_base_url",
                "ollama_model",
                "openai_base_url",
                "openai_models",
                "anthropic_base_url",
                "anthropic_models",
            )
        }
        if cfg:
            self.settings.apply(cfg)
        self.started_at = time.time()
        status = self.settings.status()
        ctx.log(
            f"模型模块已启用（provider={status['provider']}, "
            f"model={status['model']}）"
        )

    async def stop(self, ctx: PluginContext) -> None:
        self.started_at = None
        ctx.log("模型模块已停止")

    def snapshot(self) -> Dict[str, Any]:
        status = self.settings.status()
        status["started_at"] = self.started_at
        return status


__all__ = ["ModelPlugin"]
