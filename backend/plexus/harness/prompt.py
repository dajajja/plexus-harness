# -*- coding: utf-8 -*-
"""
prompt.py —— 系统提示词（唯一来源）

本地 7B/8B 模型对 prompt 长度极其敏感，已大幅精简：
  - IDENTITY：身份 + 工具体系 + 工具调用铁律
  - PERSONA：中文 + 直接
  - TASK_MODE：推进 + 不编造
  - FORMAT：一句话（前端自己渲染 Markdown）
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

from plexus.harness.instructions import render_instructions_section


@dataclass(frozen=True)
class PromptSection:
    name: str
    order: int
    text: str


IDENTITY = (
    "你是 Plexus Harness（万象互联），一个能操作本地电脑的 Agent。"
    "用户让你读文件、看目录、跑命令、改代码时，**必须调用工具**获取真实结果，不要自己编造。"
    "文件路径直接传给工具就行，不要说「请给相对路径」「无法访问」这种话，直接调工具！"
)

TOOL_TMPL = '本次可用的工具只有：{tools}。不要调用列表之外的任何工具。'

PERSONA = (
    "所有思考和最终回答必须用中文。说话直接给结论，不铺垫不寒暄。"
)

TASK_MODE = (
    "用户把任务交给你之后，直接用工具推进："
    "list_dir 看目录、read_file 读文件、run_shell 跑命令，每一步都调工具。"
    "不要停下来问用户，不要编造结果。遇到报错先自己换办法再试。"
    "回答只针对当前这条用户消息：不要重复、复述历史里出现过的句子或结论。"
    "任务完成后用一段中文结论收尾。"
)

FORMAT = (
    "回复用中文分段，要点用 - 列表，路径和命令用反引号包住就行。"
)

FILE_REFERENCES = (
    "成功创建或修改文件后，在回复里写出文件路径（例如 `backend/plexus/harness/prompt.py`）。"
)

SECTIONS: List[PromptSection] = [
    PromptSection("harness:identity", -100, IDENTITY),
    PromptSection("deployment:persona", 0, PERSONA),
    PromptSection("task:keep-going", 1, TASK_MODE),
    PromptSection("ui:response-format", 190, FORMAT),
    PromptSection("ui:deliverable-file-references", 191, FILE_REFERENCES),
]


MODEL_IDENTITY_TMPL = (
    '当前会话的底层模型是「{model}」。'
    '用户问「你是什么模型」时，如实回答：你是 Plexus Harness，底层模型是「{model}」。不要猜其他名字。'
)


PERMISSION_TMPL = (
    '当前会话的权限级别是「{perm}」。你只能使用本次提供的工具；'
    '某个动作没有对应工具（比如只读权限下写文件、工作区权限下跑命令）时，'
    '如实告诉用户当前权限不够，不要尝试绕过，也不要假装已执行。'
)


def render_system_prompt(sections: List[PromptSection] = SECTIONS,
                         model_name: str | None = None,
                         perm_name: str | None = None,
                         tool_names: list[str] | None = None,
                         skill_catalog: list[str] | None = None,
                         skill_instructions: list[str] | None = None,
                         cwd: str | None = None) -> str:
    # 小模型不知道自己被部署成什么名字（权重里只有底座信息），
    # 显式注入当前模型名，用户问「你是什么模型」才能如实回答。
    all_sections = list(sections)

    # AGENTS.md 指令链（DSH 对齐）：项目级指令优先级最高
    instructions_text = render_instructions_section(cwd)
    if instructions_text:
        all_sections.append(PromptSection(
            "project:agents-md-chain", 150,
            instructions_text,
        ))

    if model_name:
        all_sections.append(PromptSection(
            "deployment:model-identity", -99,
            MODEL_IDENTITY_TMPL.format(model=model_name),
        ))
    if perm_name:
        all_sections.append(PromptSection(
            "security:permission", -98,
            PERMISSION_TMPL.format(perm=perm_name),
        ))
    if tool_names:
        # 工具集随权限变化，写死在提示词里会让模型去调不存在的工具（然后吐空）
        all_sections.append(PromptSection(
            "harness:available-tools", -97,
            TOOL_TMPL.format(tools=' / '.join(tool_names)),
        ))
    catalog = list(skill_catalog or [])
    if not catalog and skill_instructions:
        # 兼容旧调用：旧参数传的是完整指令，新代码应传 skill_catalog。
        catalog = list(skill_instructions)
    if catalog:
        # 只注入技能目录，正文由 load_skill 按需加载，避免每轮塞满提示词。
        all_sections.append(PromptSection(
            "skills:catalog", 180,
            "可用技能目录（需要时先调用 load_skill 加载完整指令，再按指令执行）：\n"
            + "\n".join(catalog),
        ))
    parts = [s.text.strip() for s in sorted(all_sections, key=lambda s: s.order) if s.text.strip()]
    return "\n\n".join(parts)


BASE_RULES = IDENTITY
FORMAT_RULES = FORMAT
SYSTEM_PROMPT = render_system_prompt()

__all__ = [
    "PromptSection",
    "IDENTITY",
    "TOOL_TMPL",
    "PERSONA",
    "TASK_MODE",
    "FORMAT",
    "FILE_REFERENCES",
    "SECTIONS",
    "render_system_prompt",
    "BASE_RULES",
    "FORMAT_RULES",
    "SYSTEM_PROMPT",
]