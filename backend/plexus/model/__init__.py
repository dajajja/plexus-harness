# -*- coding: utf-8 -*-
"""P2 模型层：统一多模型接入（基于 LangChain BaseChatModel）。"""

from .adapters import anthropic_compatible, deepseek, ollama, openai_compatible
from .messages import ChatMessage, lc_to_message
from .plugin import ModelPlugin
from .provider import ChatResult, LangChainModel, ModelProvider
from .settings import ModelSettings, ModelSettingsError

__all__ = ["ChatMessage", "lc_to_message", "ChatResult",
           "ModelProvider", "LangChainModel",
           "openai_compatible", "deepseek", "anthropic_compatible", "ollama",
           "ModelSettings", "ModelSettingsError", "ModelPlugin"]
