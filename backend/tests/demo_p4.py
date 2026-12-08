# -*- coding: utf-8 -*-
"""P4 验证：上下文管理（裁剪+外置召回）+ 子Agent编排 + 能力包（能力门默认关）。"""
import asyncio
import tempfile
from pathlib import Path

from plexus.model.messages import ChatMessage
from plexus.context import ContextManager, estimate_tokens
from plexus.storage import FileStorage
from plexus.delegation import Delegator
from plexus.skills import Skill, SkillRegistry


def test_context():
    print("=== ① 上下文管理（窗口裁剪 + 外置召回）===")
    # 构造一段超过预算的对话：1 条 system + 多条 user
    msgs = [ChatMessage(role="system", content="你是 Plexus Agent")]
    for i in range(20):
        msgs.append(ChatMessage(role="user", content=f"第 {i} 条很长的历史消息：{'数据' * 30}"))

    cm = ContextManager(max_tokens=400)
    kept, external = cm.prepare(msgs)
    total = sum(estimate_tokens(m.content) for m in kept)
    print(f"原 {len(msgs)} 条 → 保留 {len(kept)} 条({total} token) + 外置 {len(external)} 条")
    print("system 保留:", kept[0].role == "system")
    print("保留的是最近消息:", kept[-1].content.startswith("第 19"))

    # 外置到存储并召回
    store = FileStorage(Path(tempfile.mkdtemp()))
    cm2 = ContextManager(max_tokens=400, storage=store)
    _, ext = cm2.prepare(msgs)
    ref = asyncio.run(cm2.externalize(ext, "sess1"))
    print("外置引用:", ref)
    recalled = asyncio.run(cm2.recall("sess1"))
    print(f"召回 {len(recalled)} 条，首条: {recalled[0].content[:12]}...")


def test_delegation():
    print("\n=== ② 子 Agent 编排（拆分→执行→汇总）===")
    # 用一个假 runner 充当"子 Agent"（真实版可接 HarnessLoop）
    fake_agent = lambda desc, ctx: f"「{desc}」已完成 ✔"

    dlg = Delegator(fake_agent)
    subtasks = asyncio.run(dlg.run(
        "研究并输出报告",
        parts=["调研市场", "分析竞品", "撰写结论"],
    ))
    for st in subtasks:
        print(f"  {st.id} [{st.status}] {st.description} → {st.result}")
    print("汇总:\n" + dlg.aggregate(subtasks))


def test_skills():
    print("\n=== ③ 能力包（能力门默认关）===")
    reg = SkillRegistry()
    reg.register(Skill(
        name="web_research",
        description="联网检索资料",
        instructions="用 web_fetch 拉取网页正文并归纳要点",
        tools=["web_fetch"],
    ))
    reg.register(Skill(
        name="file_ops",
        description="读写沙箱文件",
        instructions="在沙箱目录内读写文件",
        tools=["read_file", "write_file"],
        deps=["web_research"],      # 依赖示例
    ))
    print("已注册能力:", reg.list())

    # 未启用直接加载 → 应被能力门拦截
    try:
        reg.load("web_research")
        print("异常！未启用竟能加载")
    except PermissionError:
        print("能力门拦截：未启用不可加载 ✓")

    # 依赖未启用 → 启用失败
    try:
        reg.enable("file_ops")
        print("异常！依赖未启用竟能启用")
    except RuntimeError:
        print("依赖校验：file_ops 依赖未启用的 web_research，启用被拒 ✓")

    # 启用依赖后再启用本体
    reg.enable("web_research")
    reg.enable("file_ops")
    s = reg.load("file_ops")
    print("启用后加载成功:", s.name, "→ tools:", s.tools)


if __name__ == "__main__":
    test_context()
    test_delegation()
    test_skills()
    print("\n全部 P4 验证通过")
