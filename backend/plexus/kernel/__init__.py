# -*- coding: utf-8 -*-
"""P1 微内核：插件注册 / 生命周期 / 依赖注入 / 事件总线 / 配置 / 能力门。"""

from .config import ConfigCenter
from .events import Event, EventBus
from .kernel import (
    Kernel,
    KernelError,
    CircularDependencyError,
    MissingDependencyError,
    MissingCapabilityError,
)
from .plugin import Plugin, PluginContext

__all__ = [
    "Kernel", "KernelError", "CircularDependencyError",
    "MissingDependencyError", "MissingCapabilityError",
    "Plugin", "PluginContext", "EventBus", "Event", "ConfigCenter",
]