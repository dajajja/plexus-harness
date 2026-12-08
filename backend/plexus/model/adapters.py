# -*- coding: utf-8 -*-
"""
adapters.py —— 模型适配器工厂（多供应商快速接入）

每个函数返回一个可直接交给 LangChainModel 的 BaseChatModel 实例。
"""
from __future__ import annotations
from typing import Optional

from langchain_core.language_models.chat_models import BaseChatModel


def openai_compatible(model: str, api_key: Optional[str] = None,
                      base_url: Optional[str] = None, temperature: float = 0.2) -> BaseChatModel:
    """OpenAI 兼容接口（几乎所有云厂商都支持该协议）。"""
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=model, api_key=api_key,
                      base_url=base_url, temperature=temperature)


def deepseek(model: str = "deepseek-chat", api_key: Optional[str] = None,
             temperature: float = 0.2) -> BaseChatModel:
    """DeepSeek（走 OpenAI 兼容协议）。"""
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=model, api_key=api_key,
                      base_url="https://api.deepseek.com/v1", temperature=temperature)


def anthropic_compatible(model: str, api_key: Optional[str] = None,
                         base_url: Optional[str] = None,
                         temperature: float = 0.2,
                         max_tokens: int = 4096) -> BaseChatModel:
    """Anthropic Messages API（Claude / 兼容 Anthropic 协议的网关）。

    注意：Anthropic 不走 OpenAI /chat/completions 协议，这里用
    langchain-anthropic 的 ChatAnthropic，而不是用 ChatOpenAI 冒充。
    base_url 可指向兼容 Anthropic 协议的第三方网关。
    """
    from langchain_anthropic import ChatAnthropic
    return ChatAnthropic(
        model=model,
        api_key=api_key,
        base_url=(base_url or None),
        temperature=temperature,
        max_tokens=max_tokens,
    )


def ollama(model: str = "qwen2.5:7b", base_url: str = "http://localhost:11434",
           temperature: float = 0.2) -> BaseChatModel:
    """本地 Ollama（免费，离线可用）。"""
    from langchain_ollama import ChatOllama
    return ChatOllama(model=model, base_url=base_url, temperature=temperature)
