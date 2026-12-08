"""
    plugin.py —— 插件契约
    [ 一切皆插件 ] : 模型、工具、技能、存储、主循环....全部继承Plugin
    内核负责插件注册、依赖解析、生命周期管理，业务能力全部外置
"""

from __future__ import annotations
from abc import ABC
from dataclasses import dataclass, field
from typing import TYPE_CHECKING,Any,Callable,List


if TYPE_CHECKING:
    from .kernel import Kernel


@dataclass
class PluginContext:
    """插件上下文： 内核把能用的东西统一封装后交给插件"""
    kernel: "Kernel"
    config: dict[str,Any] = field(default_factory=dict)
    log: Callable[[str],None] = staticmethod(lambda msg:print(f"[plugin]{msg}"))


class Plugin(ABC):
    """插件基类：所有能力模块的公共父类"""
    name: str = "unnamed"           #全局唯一插件名
    version: str = '0.0.1'
    deps: list[str] = []            #依赖的其他插件名
    capabilities: list[str] = []    #运行所需能力
    config_defaults: dict = {}      #默认配置

    async def install(self,ctx:PluginContext) -> None:
        """准备阶段：分配资源、加载配置、自检"""

    async def start(self,ctx:PluginContext) -> None:
        """启用阶段：真正开始工作，内核保证依赖先被start"""

    async def stop(self,ctx:PluginContext) -> None:
        """停止阶段：释放资源，按依赖逆序调用"""

    async def uninstall(self,ctx:PluginContext) -> None:
        """卸载阶段：清理持久化痕迹"""

    def __repr__(self) -> str:
        return f"<Plugin: {self.name} v{self.version}>"
