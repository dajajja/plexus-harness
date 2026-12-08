# -*- coding: utf-8 -*-
"""
kernel.py —— 微内核（P1 核心）

职责（只做这些，不做业务）：
  - 插件注册 / 注销
  - 依赖解析（拓扑排序，检测循环依赖）
  - 生命周期管理：bootstrap(install→start) / shutdown(stop)
  - 依赖注入：resolve(name)
  - 事件总线、配置中心的持有与转发
  - 能力门：capabilities / grant（安全默认关）
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional, Set

from .config import ConfigCenter
from .events import EventBus
from .plugin import Plugin, PluginContext


class KernelError(Exception):
    """内核相关异常的基类。"""


class CircularDependencyError(KernelError):
    """依赖图中存在环。"""


class MissingDependencyError(KernelError):
    """插件声明了不存在的依赖。"""


class MissingCapabilityError(KernelError):
    """插件所需能力未授予。"""


class Kernel:
    """微内核实例。

    典型用法：
        kernel = Kernel()
        kernel.register(pluginA)
        kernel.register(pluginB)          # 依赖 pluginA
        await kernel.bootstrap()          # 按拓扑序 install + start
        p = kernel.resolve("pluginA")     # 依赖注入
        kernel.emit("some:event", {...})  # 事件
        await kernel.shutdown()           # 逆序 stop
    """

    def __init__(self) -> None:
        self.bus = EventBus()                # 事件总线
        self.config = ConfigCenter()         # 配置中心
        self._plugins: Dict[str, Plugin] = {}  # name -> 已注册插件
        self._started: List[str] = []          # 已 start 的插件名（有序）
        self._capabilities: Set[str] = set()   # 已授予的能力集合

    # ============ 注册 / 注销 ============

    def register(self, plugin: Plugin, config: dict | None = None) -> None:
        """注册一个插件。config 为可选的用户覆盖配置。"""
        name = plugin.name
        if name in self._plugins:
            raise KernelError(f"插件已注册: {name}")
        self._plugins[name] = plugin
        self.config.register(name, plugin.config_defaults, config)

    def unregister(self, name: str) -> None:
        """注销插件（需先 shutdown）。"""
        if name in self._started:
            raise KernelError(f"插件 {name} 仍在运行，请先 shutdown")
        self._plugins.pop(name, None)
        self.config.unregister(name)

    # ============ 依赖解析（拓扑排序） ============

    def _topo_order(self) -> List[str]:
        """按依赖关系返回插件启动顺序（依赖在前）。DFS+三色标记检测环。"""
        order: List[str] = []
        state: Dict[str, int] = {n: 0 for n in self._plugins}  # 0未访问/1访问中/2完成

        def visit(name: str, stack: List[str]) -> None:
            if state[name] == 2:          # 已完成
                return
            if state[name] == 1:          # 访问中 -> 环
                cycle = " -> ".join(stack + [name])
                raise CircularDependencyError(f"检测到循环依赖: {cycle}")
            state[name] = 1
            for dep in self._plugins[name].deps:
                if dep not in self._plugins:
                    raise MissingDependencyError(f"插件 {name} 依赖的 {dep} 未注册")
                visit(dep, stack + [name])
            state[name] = 2
            order.append(name)

        for n in self._plugins:
            visit(n, [])
        return order

    # ============ 生命周期 ============

    async def bootstrap(self) -> None:
        """按依赖顺序启动所有插件：install -> start，并收集能力。"""
        order = self._topo_order()
        # 1) 先全部 install
        for name in order:
            plugin = self._plugins[name]
            ctx = PluginContext(kernel=self, config=self.config.all(name))
            await plugin.install(ctx)
        # 2) 再按序 start，并授予插件声明的能力
        for name in order:
            plugin = self._plugins[name]
            missing = [c for c in plugin.capabilities if c not in self._capabilities]
            if missing:
                raise MissingCapabilityError(f"插件 {name} 需要未授予的能力: {missing}")
            ctx = PluginContext(kernel=self, config=self.config.all(name))
            await plugin.start(ctx)
            self._started.append(name)

    async def shutdown(self) -> None:
        """按依赖逆序停止所有插件（后启动的先停止）。"""
        for name in reversed(self._started):
            plugin = self._plugins[name]
            ctx = PluginContext(kernel=self, config=self.config.all(name))
            await plugin.stop(ctx)
        self._started.clear()

    # ============ 运行时热更新 ============

    async def reconfigure(self, name: str, overrides: dict | None = None) -> Dict[str, Any]:
        """运行时合并插件配置（不重启插件）。"""
        if name not in self._plugins:
            raise KernelError(f"插件未注册: {name}")
        return self.config.update(name, overrides)

    async def restart(self, name: str) -> bool:
        """运行时重启单个插件：stop -> start，保持其在启动序列中的位置。

        未启动的插件不做任何事，返回 False。
        """
        plugin = self.resolve(name)
        if name not in self._started:
            return False
        index = self._started.index(name)
        await plugin.stop(PluginContext(kernel=self, config=self.config.all(name)))
        self._started.pop(index)
        await plugin.start(PluginContext(kernel=self, config=self.config.all(name)))
        self._started.insert(index, name)
        return True

    async def reload(self, name: str) -> bool:
        """运行时完整重载：stop -> uninstall -> install -> start。

        返回重载后是否处于启动状态（未启动的插件只重装，返回 False）。
        """
        plugin = self.resolve(name)
        was_started = name in self._started
        if was_started:
            index = self._started.index(name)
            await plugin.stop(PluginContext(kernel=self, config=self.config.all(name)))
            self._started.pop(index)
        await plugin.uninstall(PluginContext(kernel=self, config=self.config.all(name)))
        await plugin.install(PluginContext(kernel=self, config=self.config.all(name)))
        if not was_started:
            return False
        await plugin.start(PluginContext(kernel=self, config=self.config.all(name)))
        self._started.insert(index, name)
        return True

    # ============ 依赖注入 / 事件 / 能力 ============

    def resolve(self, name: str) -> Plugin:
        """依赖注入：按插件名取出插件实例。"""
        try:
            return self._plugins[name]
        except KeyError as exc:
            raise KernelError(f"插件未注册: {name}") from exc

    def emit(self, event_type: str, payload: Any = None, source: str = "") -> None:
        """对外暴露事件总线。"""
        self.bus.emit(event_type, payload, source)

    def capabilities(self) -> Set[str]:
        """返回当前已授予的能力集合（安全门查询）。"""
        return set(self._capabilities)

    @property
    def plugins(self) -> List[str]:
        """已注册插件名（只读快照，供状态查询/测试用）。"""
        return list(self._plugins)

    @property
    def started(self) -> List[str]:
        """已启动插件名（按启动顺序，只读快照）。"""
        return list(self._started)

    def grant(self, *capabilities: str) -> None:
        """授予能力（默认安全：任何能力都需显式授予才能使用）。"""
        self._capabilities.update(capabilities)

    def revoke(self, *capabilities: str) -> None:
        """回收能力。"""
        self._capabilities.difference_update(capabilities)

    def __repr__(self) -> str:
        return (f"<Kernel plugins={list(self._plugins)} "
                f"started={self._started} caps={sorted(self._capabilities)}>")
