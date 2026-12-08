# -*- coding: utf-8 -*-
"""
config.py —— 配置中心

每个插件有自己的配置。优先级：用户覆盖 > 默认值。
"""
from __future__ import annotations
from typing import Any, Dict


class ConfigCenter:
    """插件级配置管理。"""

    def __init__(self) -> None:
        self._configs: Dict[str, Dict[str, Any]] = {}

    def register(self, plugin_name: str, defaults: dict | None = None,
                 overrides: dict | None = None) -> None:
        """为插件登记配置：默认值 + 用户覆盖合并。"""
        merged: Dict[str, Any] = dict(defaults or {})
        if overrides:
            merged.update(overrides)  # 覆盖默认值
        self._configs[plugin_name] = merged

    def get(self, plugin_name: str, key: str, default: Any = None) -> Any:
        """读取插件某配置项，缺失时返回 default。"""
        return self._configs.get(plugin_name, {}).get(key, default)

    def all(self, plugin_name: str) -> Dict[str, Any]:
        """返回插件的完整合并配置。"""
        return dict(self._configs.get(plugin_name, {}))

    def update(self, plugin_name: str, overrides: dict | None = None) -> Dict[str, Any]:
        """运行时合并更新插件配置，返回更新后的完整配置。"""
        current = self._configs.setdefault(plugin_name, {})
        if overrides:
            current.update(overrides)
        return dict(current)

    def unregister(self, plugin_name: str) -> None:
        """插件卸载时清理其配置。"""
        self._configs.pop(plugin_name, None)

    def __repr__(self) -> str:
        return f"<ConfigCenter plugins={list(self._configs)}>"
