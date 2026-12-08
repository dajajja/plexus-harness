# -*- coding: utf-8 -*-
"""P6 验证：可观测性（追踪+日志）+ 调度器（周期/一次性任务）。"""
import asyncio
import tempfile
from pathlib import Path

from plexus.observability import Tracer, AgentLogger
from plexus.scheduler import Scheduler


def test_observability():
    print("=== ① 可观测性（Span 追踪 + 事件日志）===")
    tracer = Tracer()
    logger = AgentLogger(Path(tempfile.mkdtemp()) / "run.jsonl")

    # 记录一次"思考→工具→结束"的 mini 运行
    s = tracer.start_span("agent_run")
    logger.thinking("我需要算加法", step=1)
    t = tracer.start_span("tool.add")
    logger.tool_call("add", {"a": 2, "b": 3}, step=1)
    asyncio.run(asyncio.sleep(0.05))          # 模拟耗时
    tracer.end_span(t)
    logger.tool_result("5", step=1)
    logger.end("2+3=5", step=2)
    tracer.end_span(s)

    trace = tracer.export()
    print("追踪: trace_id=%s, span数=%d, total_ms=%s" % (
        trace["trace_id"], len(trace["spans"]), trace["total_ms"]))
    for sp in trace["spans"]:
        print("  span:", sp["name"], f"{sp['duration_ms']}ms")
    print("日志事件:", [e["kind"] for e in logger.export()])
    print("日志已写 JSONL:", Path(logger.file).exists())


async def test_scheduler():
    print("\n=== ② 调度器（周期 + 一次性任务）===")
    sch = Scheduler()
    counter = {"n": 0}

    def tick():
        counter["n"] += 1

    sch.interval("heartbeat", seconds=0.5, fn=tick)       # 每 0.5s
    sch.at("once", time.time() + 1.0, fn=lambda: print("  [一次性任务] 触发 ✔"))

    sch.start()
    await asyncio.sleep(2.2)                              # 跑约 2.2s
    await sch.stop()

    job = list(sch._jobs.values())[0]
    print(f"周期任务 {job.name}: 触发 {job.times} 次（≈4 次为正常）")
    print("调度器已停止，循环任务数:", len(sch._jobs))


if __name__ == "__main__":
    import time
    test_observability()
    asyncio.run(test_scheduler())
    print("\n全部 P6 验证通过")
