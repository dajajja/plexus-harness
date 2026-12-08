# -*- coding: utf-8 -*-
"""
tokenizer.py —— Token 估算（不依赖 tiktoken）

生产环境可用 tiktoken 精确计数；这里给一个轻量近似，
足够做上下文窗口裁剪的预算判断。
中文按 1.5 token/字、英文按 ~0.35 token/字符估算。
"""
from __future__ import annotations


def estimate_tokens(text) -> int:
    """粗略估算一段文本的 token 数。"""
    if not text:
        return 0
    # 多模态消息的 content 可能是 list（[{type:text},{type:image_url}]），
    # 直接迭代会拿 dict 去和字符串比较而抛 TypeError；统一转成文本再估。
    if not isinstance(text, str):
        text = str(text)
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")   # 中文
    other = len(text) - cjk
    return int(cjk * 1.5 + other * 0.35) + 1                     # +1 兜底


def estimate_messages_tokens(messages) -> int:
    """估算一列消息的总 token 数（消息自带 role 开销）。"""
    total = 0
    for m in messages:
        total += estimate_tokens(getattr(m, "content", str(m))) + 4  # role/分隔开销
    return total
