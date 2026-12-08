# -*- coding: utf-8 -*-
"""scheduler.py —— 定时/周期任务调度器

在 asyncio 事件循环里调度后台任务：
  - interval 任务：每 N 秒触发一次（周期）
  - at 任务      ：指定时刻触发一次（一次性）
  - cron 任务    ：按 5 段 cron 表达式触发（分 时 日 月 周）

任务定义可持久化到 JSON（state_path）：重启后按 name 恢复
last_run / times / last_bucket，再由 register_handler 重新绑定函数。
触发失败只记录，不中断调度循环。
"""
from __future__ import annotations

import asyncio
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple


# --------------------------------------------------------------------------- #
# cron 解析（5 段：minute hour day-of-month month day-of-week）
# --------------------------------------------------------------------------- #

# 星期允许 0-7：标准 cron 里 0 和 7 都表示周日，解析后统一归一化成 0。
_CRON_RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def _parse_cron_field(field_text: str, lo: int, hi: int) -> Tuple[FrozenSet[int], bool]:
    """解析单个 cron 字段，返回 (允许值集合, 是否为通配)。"""
    field_text = field_text.strip()
    if not field_text:
        raise ValueError("cron 字段不能为空")
    if field_text in ("*", "?"):
        return frozenset(range(lo, hi + 1)), True

    values: set[int] = set()
    for part in field_text.split(","):
        part = part.strip()
        if not part:
            raise ValueError(f"cron 字段含空项: {field_text}")
        step = 1
        if "/" in part:
            part, step_text = part.split("/", 1)
            step = int(step_text)
            if step <= 0:
                raise ValueError(f"cron 步长必须大于 0: {field_text}")
        if part in ("*", "?"):
            start, end = lo, hi
        elif "-" in part:
            start_text, end_text = part.split("-", 1)
            start, end = int(start_text), int(end_text)
        else:
            start = end = int(part)
        if start < lo or end > hi or start > end:
            raise ValueError(f"cron 字段越界: {part}（允许 {lo}-{hi}）")
        values.update(range(start, end + 1, step))
    if not values:
        raise ValueError(f"cron 字段没有有效值: {field_text}")
    return frozenset(values), False


@dataclass(frozen=True)
class CronSpec:
    """解析后的 cron 表达式。"""

    minutes: FrozenSet[int]
    hours: FrozenSet[int]
    doms: FrozenSet[int]
    months: FrozenSet[int]
    dows: FrozenSet[int]
    dom_any: bool
    dow_any: bool

    @classmethod
    def parse(cls, expression: str) -> "CronSpec":
        parts = (expression or "").split()
        if len(parts) != 5:
            raise ValueError(
                f"cron 需要 5 段（分 时 日 月 周），收到 {len(parts)} 段: {expression!r}"
            )
        minutes, minutes_any = _parse_cron_field(parts[0], *_CRON_RANGES[0])
        hours, hours_any = _parse_cron_field(parts[1], *_CRON_RANGES[1])
        doms, dom_any = _parse_cron_field(parts[2], *_CRON_RANGES[2])
        months, months_any = _parse_cron_field(parts[3], *_CRON_RANGES[3])
        dows, dow_any = _parse_cron_field(parts[4], *_CRON_RANGES[4])
        # 标准 cron 允许 7 表示周日；统一归一化成 0。
        if 7 in dows:
            dows = frozenset(0 if value == 7 else value for value in dows)
        _ = (minutes_any, hours_any, months_any)
        return cls(minutes, hours, doms, months, dows, dom_any, dow_any)

    def matches(self, tm: time.struct_time) -> bool:
        """判断某个本地时间是否命中。"""
        if tm.tm_min not in self.minutes:
            return False
        if tm.tm_hour not in self.hours:
            return False
        if tm.tm_mon not in self.months:
            return False
        # Python: 周一=0；标准 cron: 周日=0。
        dow = (tm.tm_wday + 1) % 7
        dom_ok = tm.tm_mday in self.doms
        dow_ok = dow in self.dows
        if self.dom_any and self.dow_any:
            return True
        if self.dom_any:
            return dow_ok
        if self.dow_any:
            return dom_ok
        # 两者都限定时，标准 cron 取 OR。
        return dom_ok or dow_ok

    def _day_matches(self, day: datetime) -> bool:
        """判断某一天（忽略时分）是否命中日/周条件。"""
        dom_ok = day.day in self.doms
        dow = (day.weekday() + 1) % 7
        dow_ok = dow in self.dows
        if self.dom_any and self.dow_any:
            return True
        if self.dom_any:
            return dow_ok
        if self.dow_any:
            return dom_ok
        return dom_ok or dow_ok

    def next_after(self, timestamp: float, *, limit_days: int = 366 * 5) -> Optional[float]:
        """返回严格晚于 timestamp 的下一个命中时刻（epoch 秒）。

        按天跳跃而不是逐分钟扫描：稀疏表达式（如每年 2 月 29 日）也不会
        在状态查询里阻塞事件循环。
        """
        start = datetime.fromtimestamp(timestamp).replace(
            second=0, microsecond=0
        ) + timedelta(minutes=1)
        day = start.replace(hour=0, minute=0)
        end_day = day + timedelta(days=limit_days)
        hours = sorted(self.hours)
        minutes = sorted(self.minutes)
        while day < end_day:
            if day.month not in self.months:
                # 跳到下个月 1 号
                if day.month == 12:
                    day = day.replace(year=day.year + 1, month=1, day=1)
                else:
                    day = day.replace(month=day.month + 1, day=1)
                continue
            if not self._day_matches(day):
                day += timedelta(days=1)
                continue
            for hour in hours:
                for minute in minutes:
                    candidate = day.replace(hour=hour, minute=minute)
                    if candidate >= start:
                        return candidate.timestamp()
            day += timedelta(days=1)
        return None


@dataclass
class Job:
    """一个调度任务。"""

    name: str
    fn: Optional[Callable[[], Any]] = None
    interval: float = 0.0                 # 周期（秒）；0 表示非 interval 任务
    at: float = 0.0                       # 一次性任务的目标时刻（time.time 秒）
    cron: str = ""                        # 5 段 cron 表达式
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    last_run: float = 0.0
    times: int = 0                        # 已触发次数
    enabled: bool = True
    last_bucket: int = 0                  # cron 去重：上次触发的分钟桶
    cron_spec: Optional[CronSpec] = field(default=None, repr=False, compare=False)


class Scheduler:
    """asyncio 后台调度器（支持持久化与 cron）。"""

    def __init__(self, state_path: str | Path | None = None, *,
                 clock: Callable[[], float] = time.time) -> None:
        self._jobs: Dict[str, Job] = {}
        self._handlers: Dict[str, Callable[[], Any]] = {}
        self._task: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()
        self._state_path = Path(state_path) if state_path else None
        self._clock = clock
        self._lock = threading.RLock()
        self._last_save = 0.0
        if self._state_path is not None:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
        self._load_state()

    # ---- 注册 / 绑定 ----
    def register_handler(self, name: str, fn: Callable[[], Any]) -> None:
        """为持久化恢复的任务绑定执行函数。"""
        with self._lock:
            self._handlers[name] = fn
            job = self._find_by_name(name)
            if job is not None and job.fn is None:
                job.fn = fn

    def interval(self, name: str, seconds: float,
                 fn: Callable[[], Any]) -> Job:
        """注册/更新一个周期任务（按 name 幂等，重启后保留计数）。"""
        return self._upsert(name, fn=fn, interval=float(seconds), at=0.0, cron="")

    def at(self, name: str, epoch_seconds: float,
           fn: Callable[[], Any]) -> Job:
        """注册/更新一个一次性任务（按 name 幂等）。"""
        return self._upsert(name, fn=fn, interval=0.0, at=float(epoch_seconds), cron="")

    def cron(self, name: str, expression: str,
             fn: Callable[[], Any]) -> Job:
        """注册/更新一个 cron 任务（5 段：分 时 日 月 周）。"""
        spec = CronSpec.parse(expression)
        job = self._upsert(name, fn=fn, interval=0.0, at=0.0, cron=expression)
        job.cron_spec = spec
        return job

    def _upsert(self, name: str, *, fn: Callable[[], Any],
                interval: float, at: float, cron: str) -> Job:
        if not name:
            raise ValueError("任务名不能为空")
        with self._lock:
            job = self._find_by_name(name)
            if job is None:
                job = Job(name=name, fn=fn, interval=interval, at=at, cron=cron)
                self._jobs[job.id] = job
            else:
                job.fn = fn
                job.interval = interval
                job.at = at
                job.cron = cron
                job.enabled = True
                job.cron_spec = CronSpec.parse(cron) if cron else None
            self._save_state(force=True)
            return job

    def _find_by_name(self, name: str) -> Optional[Job]:
        for job in self._jobs.values():
            if job.name == name:
                return job
        return None

    def remove(self, job_id: str) -> None:
        with self._lock:
            self._jobs.pop(job_id, None)
            self._save_state(force=True)

    def remove_name(self, name: str) -> None:
        with self._lock:
            job = self._find_by_name(name)
            if job is not None:
                self._jobs.pop(job.id, None)
                self._save_state(force=True)

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def jobs(self) -> List[Job]:
        return list(self._jobs.values())

    def next_run(self, job: Job, now: float | None = None) -> Optional[float]:
        """估算下一次触发时刻（状态展示用）。"""
        now = self._clock() if now is None else now
        if not job.enabled:
            return None
        if job.cron:
            spec = job.cron_spec or CronSpec.parse(job.cron)
            return spec.next_after(now)
        if job.interval > 0:
            return now if job.last_run <= 0 else job.last_run + job.interval
        if job.at and job.times == 0:
            return job.at
        return None

    # ---- 运行 ----
    def start(self) -> None:
        with self._lock:
            for job in self._jobs.values():
                if job.fn is None and job.name in self._handlers:
                    job.fn = self._handlers[job.name]
        if self._task is None or self._task.done():
            self._stop.clear()
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=3)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                self._task.cancel()
        self._save_state(force=True)

    def _is_due(self, job: Job, now: float) -> bool:
        if job.interval > 0:
            return now - job.last_run >= job.interval
        if job.cron:
            spec = job.cron_spec or CronSpec.parse(job.cron)
            job.cron_spec = spec
            bucket = int(now // 60)
            if job.last_bucket == bucket:
                return False
            if spec.matches(time.localtime(now)):
                job.last_bucket = bucket
                return True
            return False
        if job.at:
            return job.times == 0 and now >= job.at
        return False

    async def _loop(self) -> None:
        while not self._stop.is_set():
            now = self._clock()
            for job in list(self._jobs.values()):
                if not job.enabled or job.fn is None:
                    continue
                if self._is_due(job, now):
                    await self._fire(job, now)
            await asyncio.sleep(0.2)

    async def _fire(self, job: Job, now: float | None = None) -> None:
        now = self._clock() if now is None else now
        job.last_run = now
        job.times += 1
        try:
            result = job.fn()
            if asyncio.iscoroutine(result):
                await result
        except Exception as exc:  # noqa: BLE001
            # 单任务失败不中断调度循环
            print(f"[scheduler] 任务 {job.name} 失败: {exc}")
        finally:
            self._save_state()

    # ---- 持久化 ----
    def _load_state(self) -> None:
        if self._state_path is None or not self._state_path.exists():
            return
        try:
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[scheduler] 读取状态失败: {exc}")
            return
        if isinstance(data, dict):
            data = data.get("jobs", [])
        if not isinstance(data, list):
            return
        for item in data:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            try:
                job = Job(
                    name=str(item["name"]),
                    fn=None,
                    interval=float(item.get("interval", 0.0)),
                    at=float(item.get("at", 0.0)),
                    cron=str(item.get("cron", "")),
                    id=str(item.get("id") or uuid.uuid4().hex[:8]),
                    last_run=float(item.get("last_run", 0.0)),
                    times=int(item.get("times", 0)),
                    enabled=bool(item.get("enabled", True)),
                    last_bucket=int(item.get("last_bucket", 0)),
                )
            except (TypeError, ValueError):
                continue
            self._jobs[job.id] = job

    def _save_state(self, force: bool = False) -> None:
        if self._state_path is None:
            return
        # 高频任务（如 2s 一次的 session-flush）不必每次都落盘；
        # 结构性变更和 stop 用 force=True 立即写。
        now = time.monotonic()
        if not force and now - self._last_save < 5.0:
            return
        with self._lock:
            self._last_save = now
            data = [
                {
                    "name": job.name,
                    "interval": job.interval,
                    "at": job.at,
                    "cron": job.cron,
                    "id": job.id,
                    "last_run": job.last_run,
                    "times": job.times,
                    "enabled": job.enabled,
                    "last_bucket": job.last_bucket,
                }
                for job in self._jobs.values()
            ]
            try:
                tmp = self._state_path.with_suffix(self._state_path.suffix + ".tmp")
                tmp.write_text(
                    json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                os.replace(tmp, self._state_path)
            except OSError as exc:
                print(f"[scheduler] 写入状态失败: {exc}")

    def __repr__(self) -> str:
        return f"<Scheduler jobs={[j.name for j in self._jobs.values()]} running={self.running}>"
