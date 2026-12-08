# -*- coding: utf-8 -*-
"""
checkpointer.py —— 断点续跑的检查点

LangGraph 用 checkpointer 保存图在每个节点的状态，配合 thread_id 实现：
  - 中断 / 恢复
  - 断电 / 超时后从最近 checkpoint 续跑

提供两种：
  - sqlite_saver(db)      : 跨进程持久化（推荐，杀掉进程也能续跑）
  - memory_saver()        : 内存（进程内断点，测试用）
"""
from __future__ import annotations
import asyncio
import sqlite3
from typing import Any


from langgraph.checkpoint.sqlite import SqliteSaver


class ThreadedSqliteSaver(SqliteSaver):
    """把同步 SqliteSaver 包装成可在 asyncio 图里使用（无需 aiosqlite）。

    langgraph 的异步路径（graph.astream / aget_state）会调用 aget_tuple / aput 等
    异步方法，而 SqliteSaver 的异步方法会直接抛 NotImplementedError。
    这里用 asyncio.to_thread 转到线程里执行同步实现；SqliteSaver 内部已有
    threading.Lock 串行化连接访问，连接也以 check_same_thread=False 打开。
    """

    async def aget_tuple(self, config: Any) -> Any:
        return await asyncio.to_thread(self.get_tuple, config)

    async def alist(self, config: Any, *, filter: Any = None,
                    before: Any = None, limit: Any = None):
        items = await asyncio.to_thread(
            lambda: list(self.list(config, filter=filter, before=before, limit=limit))
        )
        for item in items:
            yield item

    async def aput(self, config: Any, checkpoint: Any, metadata: Any,
                   new_versions: Any) -> Any:
        return await asyncio.to_thread(
            self.put, config, checkpoint, metadata, new_versions
        )

    async def aput_writes(self, config: Any, writes: Any, task_id: str,
                          task_path: str = "") -> None:
        await asyncio.to_thread(
            self.put_writes, config, writes, task_id, task_path
        )

    async def adelete_thread(self, thread_id: str) -> None:
        await asyncio.to_thread(self.delete_thread, thread_id)

    async def aget_delta_channel_history(self, *, config: Any, channels: Any) -> Any:
        return await asyncio.to_thread(
            self.get_delta_channel_history, config=config, channels=channels
        )


def sqlite_saver(db_path: str = "./checkpoints.sqlite") -> Any:
    """返回一个 SQLite 检查点（异步可用，不依赖 aiosqlite）。"""
    conn = sqlite3.connect(db_path, check_same_thread=False)
    saver = ThreadedSqliteSaver(conn)
    saver.setup()
    return saver


def memory_saver() -> Any:
    """返回一个内存检查点（进程内，测试用）。"""
    from langgraph.checkpoint.memory import MemorySaver

    return MemorySaver()


def make_checkpointer(kind: str = "memory", **kw: Any) -> Any:
    """按名称创建检查点。kind 取 'sqlite' 或 'memory'。"""
    if kind == "sqlite":
        return sqlite_saver(kw.get("db_path", "./checkpoints.sqlite"))
    return memory_saver()
