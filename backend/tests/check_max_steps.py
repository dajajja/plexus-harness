import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402
from langchain_core.tools import tool  # noqa: E402

from plexus.harness.graph import HarnessLoop, create_harness  # noqa: E402
from plexus.model.provider import LangChainModel  # noqa: E402

FAILED = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global FAILED
    if not ok:
        FAILED += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"   [{extra}]" if extra else ""))


@tool
def ping(where: str) -> str:
    """Ping a location and return a status line."""
    return f"pong from {where}"


class AlwaysToolLLM(BaseChatModel):
    """永远只回工具调用、从不给文字结论的假模型 —— 用来逼出"步数用尽强制收尾"。"""

    n: int = 0

    @property
    def _llm_type(self) -> str:
        return "always-tool"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001, ANN003
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001, ANN003
        self.n += 1
        return ChatResult(generations=[ChatGeneration(message=AIMessage(
            content="",
            tool_calls=[{"name": "ping", "args": {"where": f"step-{self.n}"},
                         "id": f"call_{self.n}", "type": "tool_call"}],
        ))])


class EmptyLLM(BaseChatModel):
    """既没有文字也没有工具调用：也要给出兜底文案。"""

    @property
    def _llm_type(self) -> str:
        return "empty"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001, ANN003
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001, ANN003
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=""))])


async def run_case(llm: BaseChatModel, max_steps: int) -> list:
    graph = create_harness(LangChainModel(llm), [ping], max_steps=max_steps)
    events = []
    async for ev in HarnessLoop(graph, max_steps=max_steps).run("一直调工具"):
        events.append(ev)
    return events


def main() -> int:
    print("----- 步数用尽：不能什么都收尾不出来 -----")
    events = asyncio.run(run_case(AlwaysToolLLM(), max_steps=2))
    kinds = [e.kind for e in events]
    last = events[-1]
    check("最后还是发了 end", last.kind == "end", kinds[-1])
    check("end 里带 status=max_steps（告诉上层是被强制收尾的）",
          last.payload.get("status") == "max_steps", str(last.payload.get("status")))
    check("收尾文本非空（前端才有东西可显示）", bool((last.payload.get("text") or "").strip()),
          repr(last.payload.get("text")))
    check("标记了这是兜底文案（前端据此决定呈现方式）", last.payload.get("fallback") is True,
          str(last.payload.get("fallback")))
    check("收尾文本说明了原因和最后一次工具调用",
          "最大步数" in (last.payload.get("text") or "") and "ping" in (last.payload.get("text") or ""),
          last.payload.get("text"))
    check("工具确实跑了（有 tool_call/tool_result）",
          "tool_call" in kinds and "tool_result" in kinds)
    check("没有出现空的 assistant 结论", all(str(e.payload.get("text") or "").strip() for e in events if e.kind == "assistant"))

    print("----- 模型什么都不回：也给兜底 -----")
    events2 = asyncio.run(run_case(EmptyLLM(), max_steps=3))
    last2 = events2[-1]
    check("end 文本非空", bool((last2.payload.get("text") or "").strip()), repr(last2.payload.get("text")))
    check("是正常收尾（不是 max_steps）", last2.payload.get("status") == "final", str(last2.payload.get("status")))
    check("同样标了兜底", last2.payload.get("fallback") is True, str(last2.payload.get("fallback")))

    print()
    print("ALL PASS" if FAILED == 0 else f"{FAILED} FAILED")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
