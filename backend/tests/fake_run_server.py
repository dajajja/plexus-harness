# -*- coding: utf-8 -*-
"""
fake_run_server.py —— 用假模型起一个真后端，端到端验证 /api/run 的落盘行为

不联网、不花钱：把 plexus.api.app.build_llm 换成按剧本返回的假模型，
然后用真 uvicorn + 真 HTTP 打 /api/run，检查它有没有按事件溯源的方式
把 user / thinking / tool_call / tool_result / assistant / end 写进会话日志。

用法：python tests/fake_run_server.py <port>

默认把会话写到系统临时目录：冒烟测试不该往真实的 backend/sessions 里塞垃圾
（要指定就自己设 PLEXUS_SESSIONS_DIR）。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Any, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ.setdefault("PLEXUS_SESSIONS_DIR", tempfile.mkdtemp(prefix="plexus-e2e-"))

import uvicorn  # noqa: E402
from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402

import plexus.api.app as server  # noqa: E402


#: PLEXUS_FAKE_MODE=always-tool 时永远只回工具调用（用来验证"步数保险丝"那条路径）
ALWAYS_TOOL = os.getenv("PLEXUS_FAKE_MODE") == "always-tool"


class ScriptedLLM(BaseChatModel):
    """第一次回工具调用，第二次回最终答案（和 demo_p2 的假模型同一套路）。"""

    idx: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    @property
    def supports_tool_calling(self) -> bool:
        return True

    def bind_tools(self, tools: List[Any], **kwargs: Any) -> Any:
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.idx += 1
        if ALWAYS_TOOL:
            # 只调工具、不给任何文字 → 逼出 final_node 的兜底与 max_steps 说明
            return ChatResult(generations=[ChatGeneration(message=AIMessage(
                content="",
                tool_calls=[{"name": "list_dir", "args": {"path": "."},
                             "id": f"call_{self.idx}", "type": "tool_call"}],
            ))])
        if self.idx == 1:
            msg = AIMessage(
                content="我先看看目录。",
                tool_calls=[{"name": "list_dir", "args": {"path": "."}, "id": "call_1", "type": "tool_call"}],
            )
        else:
            msg = AIMessage(content="## 结果\n\n- 目录里有 3 项\n")
        return ChatResult(generations=[ChatGeneration(message=msg)])


#: 覆盖真实模型工厂：run() 里是全局查找，这里换掉即可
server.build_llm = lambda: ScriptedLLM()

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8014
    print(f"会话目录（临时）: {server._SESSIONS.root}")
    uvicorn.run(server.app, host="127.0.0.1", port=port, log_level="warning")
