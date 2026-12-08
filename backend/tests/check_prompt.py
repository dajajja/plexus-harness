# -*- coding: utf-8 -*-
"""
check_prompt.py —— 系统提示词自检（不依赖 pytest）

提示词被改过很多次，这里把"必须有"的段落钉死：身份、工具约束、中文、
干活方式（任务没做完就继续做）、回复排版、交付物引用，以及段落顺序。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plexus.harness.prompt import (  # noqa: E402
    SECTIONS,
    SYSTEM_PROMPT,
    render_system_prompt,
)

FAILED = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global FAILED
    if not ok:
        FAILED += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"   [{extra}]" if extra else ""))


def main() -> int:
    ordered = sorted(SECTIONS, key=lambda s: s.order)
    print("----- 段落顺序（对齐 DSH：-100 身份 / 0 人设 / 正数各能力）-----")
    check("顺序是 identity → persona → keep-going → response-format → file-references",
          [s.name for s in ordered] == [
              "harness:identity", "deployment:persona", "task:keep-going",
              "ui:response-format", "ui:deliverable-file-references",
          ], str([s.name for s in ordered]))
    check("render_system_prompt 按 order 拼接（不随输入顺序变）",
          render_system_prompt(list(reversed(SECTIONS))) == SYSTEM_PROMPT)
    check("空段落会被丢掉", render_system_prompt([]) == "")

    text = SYSTEM_PROMPT
    print("----- 必须有内容 -----")
    musts = {
        "身份": "你是 Plexus Harness",
        "工具约束": "必须调用工具",
        "别编结果": "不要自己编造",
        "中文": "必须用中文",
        "干活方式：继续做": "直接用工具推进",
        "干活方式：别问要不要继续": "不要停下来问",
        "干活方式：报错先自救": "遇到报错先自己换办法再试",
        "排版：列表": "要点用 - 列表",
        "交付物引用": "写出文件路径",
    }
    for name, needle in musts.items():
        check(f"含「{name}」", needle in text, needle)

    print("----- 长度别失控 -----")
    check("提示词长度不超过 2000 字（小模型敏感）", 100 <= len(text) <= 2000, str(len(text)))
    check("没有重复拼接（同一句话只出现一次）",
          text.count("你是 Plexus Harness") == 1 and text.count("直接用工具推进") == 1)

    print()
    print("ALL PASS" if FAILED == 0 else f"{FAILED} FAILED")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
