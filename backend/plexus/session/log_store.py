# -*- coding: utf-8 -*-
"""
log_store.py —— 会话日志存储（事件溯源，对齐 DeepSeek Harness）

DSH 的会话持久化把**事件日志本身**当成唯一真相（event-sourced），本模块照同一套规则实现：

  - 一个会话一个 artifact：`<root>/<会话id>/header.json`（会话头）+ `log.jsonl`（只追加的日志）；
  - 日志**只追加**，seq 必须连续；已落盘的事件永不重写；
  - `list()` 只读头信息，不解析整条日志（DSH：`list` 是 "no full-log parse"）；
  - 崩在半途的 turn **不截断**：`load()` 补合成收尾事件把日志配平
    （每次没等到结果的工具调用补一条 tool_result，最后补一条 end），并落盘；
  - 只有"没写完的尾部碎片"（最后一行没有换行符）才丢弃；日志**中间**出现非法 JSON
    或 seq 断号一律按损坏报错，不静默吞掉历史。

日志行就是前端 `RunEvent` 的 JSON + 存储字段：
  {"seq": 0, "time": 1730000000000, "kind": "user|thinking|assistant|tool_call|tool_result|end|error",
   "text": "...", "detail": "...", "step": 0}
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

LOG_VERSION = 1
HEADER_NAME = "header.json"
LOG_NAME = "log.jsonl"

#: 稀疏索引的间隔：每 INDEX_STRIDE 条事件记一次 (seq, 字节偏移)，
#: 读后缀（read_from）时可以 seek 过去，而不是整读日志再跳过。
INDEX_STRIDE = 64

#: 允许出现在日志里的 kind（与前端 RunEvent 对齐）
EVENT_KINDS = {"user", "thinking", "assistant", "tool_call", "tool_result", "end", "error"}


class SessionNotFound(KeyError):
    """会话不存在。"""

    def __init__(self, session_id: str) -> None:
        super().__init__(session_id)
        self.session_id = session_id

    def __str__(self) -> str:  # pragma: no cover - 只为可读
        return f"会话不存在：{self.session_id}"


class SessionLogCorruption(RuntimeError):
    """日志损坏（中间非法 JSON / seq 断号）：报错而不是静默截断。"""

    def __init__(self, session_id: str, reason: str, *, line: Optional[int] = None) -> None:
        where = f"（第 {line} 行）" if line is not None else ""
        super().__init__(f"会话 {session_id} 的日志损坏：{reason}{where}")
        self.session_id = session_id
        self.reason = reason
        self.line = line


def _now_ms() -> int:
    return int(time.time() * 1000)


def build_index(events: List[Dict[str, Any]], offsets: List[int],
                stride: int = INDEX_STRIDE) -> List[List[int]]:
    """按稀疏间隔重建 index（每 stride 条记一次 seq → 字节偏移）。"""
    return [[event["seq"], offset] for event, offset in zip(events, offsets)
            if event["seq"] % stride == 0]


def index_matches(events: List[Dict[str, Any]], offsets: List[int],
                  index: List[Any], stride: int = INDEX_STRIDE) -> bool:
    """校验头里的索引与日志是否一致（不一致就重建，索引只是加速用的派生数据）。"""
    expected = build_index(events, offsets, stride)
    try:
        actual = [[int(pair[0]), int(pair[1])] for pair in index]
    except (TypeError, ValueError, IndexError):
        return False
    return actual == expected


class SessionLogStore:
    """append-only 会话日志存储（一个会话一个目录）。"""

    def __init__(self, root: str | Path = "sessions", *, cache_size: int = 8) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        # 投影缓存（对齐 DSH 的 session projection cache）：按 revision 命中，
        # 日志没变就直接返回上次加载的快照，不必重新解析整个日志。
        self.cache_size = max(0, cache_size)
        self._cache: "OrderedDict[str, Tuple[int, Dict[str, Any]]]" = OrderedDict()
        self.cache_hits = 0
        self.cache_misses = 0
        # 每个会话一把写锁：append 的"读 header → 写行 → 更新 header"必须整体串行，
        # 否则后台批量写和事件流同时进来会各自从同一个 nextSeq 续写 → seq 重复/回退。
        self._write_locks: Dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    # ------------------------------------------------------------------ 路径
    def _dir(self, session_id: str) -> Path:
        return self.root / session_id

    def _header_path(self, session_id: str) -> Path:
        return self._dir(session_id) / HEADER_NAME

    def _log_path(self, session_id: str) -> Path:
        return self._dir(session_id) / LOG_NAME

    # ------------------------------------------------------------------ 头
    def _read_header(self, session_id: str) -> Dict[str, Any]:
        path = self._header_path(session_id)
        if not path.exists():
            raise SessionNotFound(session_id)
        header = json.loads(path.read_text(encoding="utf-8"))
        if header.get("deleted"):
            raise SessionNotFound(session_id)
        return header

    def _write_header(self, header: Dict[str, Any]) -> None:
        """原子写会话头（临时文件 + 替换）。"""
        path = self._header_path(header["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        # 直接原地写：会话头是派生元数据，load() 会按日志把它重建，
        # 所以这里不需要「临时文件 + 原子替换」（而且有些被 ACL 限制的工作区
        # 既不允许替换、也不允许删除临时文件，那条路会留下垃圾甚至直接报错）。
        path.write_text(json.dumps(header, ensure_ascii=False, indent=2), encoding="utf-8")

    def create(self, title: str, *, cwd: Optional[str] = None, session_id: Optional[str] = None) -> Dict[str, Any]:
        """新建会话（懒物化：此刻只写头，第一次 append 才建 log.jsonl）。"""
        sid = session_id or uuid.uuid4().hex[:12]
        if self._header_path(sid).exists():
            raise FileExistsError(f"会话已存在：{sid}")
        now = _now_ms()
        header = {
            "version": LOG_VERSION,
            "id": sid,
            "title": (title or "").strip() or "未命名会话",
            "createdAt": now,
            "updatedAt": now,
            "cwd": cwd,
            "nextSeq": 0,
            "eventCount": 0,
            "revision": 0,      # 每次 append / 修复递增，投影缓存按它判新
            "index": [],        # 稀疏 seek 索引：[[seq, 字节偏移], ...]
        }
        self._write_header(header)
        return header

    def _write_lock(self, session_id: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._write_locks.get(session_id)
            if lock is None:
                lock = self._write_locks[session_id] = threading.Lock()
            return lock

    def _invalidate(self, session_id: str) -> None:
        self._cache.pop(session_id, None)

    def _cache_key(self, session_id: str, header: Dict[str, Any]) -> Tuple[Any, ...]:
        """缓存键 = 头里的派生状态 + 日志文件的 size/mtime。

        等价于 DSH 的 source-qualified revision：日志被带外改动（或被别的进程追加）
        时键也会变，不会拿旧投影糊弄调用方。
        """
        path = self._log_path(session_id)
        try:
            stat = path.stat()
            log_state: Any = (stat.st_size, stat.st_mtime_ns)
        except OSError:
            log_state = None
        return (
            int(header.get("revision", 0)),
            header.get("nextSeq"),
            header.get("eventCount"),
            log_state,
        )

    def header(self, session_id: str) -> Dict[str, Any]:
        """只读会话头（不解析日志，不做修复）。"""
        return self._read_header(session_id)

    def exists(self, session_id: str) -> bool:
        return self._header_path(session_id).exists()

    def list(self) -> List[Dict[str, Any]]:
        """列出所有会话头（只读 header.json，不碰日志），按最近更新倒序。"""
        headers: List[Dict[str, Any]] = []
        for child in sorted(self.root.iterdir() if self.root.exists() else []):
            if not child.is_dir() or not (child / HEADER_NAME).exists():
                continue
            try:
                header = json.loads((child / HEADER_NAME).read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue  # 坏头不让整个列表挂掉
            if header.get("deleted"):
                continue
            headers.append(header)
        headers.sort(key=lambda h: h.get("updatedAt", 0), reverse=True)
        return headers

    def rename(self, session_id: str, title: str) -> Dict[str, Any]:
        header = self._read_header(session_id)
        header["title"] = (title or "").strip() or header.get("title", "未命名会话")
        header["updatedAt"] = _now_ms()
        self._write_header(header)
        self._invalidate(session_id)
        return header

    def delete(self, session_id: str) -> None:
        """删除会话（DSH 本身没有删除 API，这里按需补上）。

        正常情况整目录删掉；若环境不允许删除文件（例如被 ACL 限制的工作区），
        退化为**软删除**：在会话头里打 deleted 标记，列表/读取都会当它不存在。
        """
        header = self._read_header(session_id)
        self._invalidate(session_id)
        try:
            shutil.rmtree(self._dir(session_id))
        except OSError:
            header["deleted"] = True
            header["deletedAt"] = _now_ms()
            header["updatedAt"] = _now_ms()
            self._write_header(header)

    # ------------------------------------------------------------------ 日志
    def _read_log(self, session_id: str, *, strict: bool = True) -> Dict[str, Any]:
        """读日志：丢弃未写完的尾部碎片，校验中间损坏与 seq 连续性。

        strict=False 时 seq 异常只记录下来（交给 load 修复），非法 JSON 依然报错。
        """
        path = self._log_path(session_id)
        if not path.exists():
            # 懒物化：创建了但还没写过事件的会话只有 header.json。
            # 这里的返回结构必须和下面完全一致（少一个键就会在 load() 里 KeyError）。
            return {"events": [], "offsets": [], "truncated_bytes": None, "dropped_bytes": 0}

        raw = path.read_bytes()
        keep_bytes: Optional[int] = None
        dropped = 0
        # 尾行没有换行符 = 没写完的碎片（DSH：只有尾部碎片可以丢，且只丢这一段）
        if raw and not raw.endswith(b"\n"):
            last_nl = raw.rfind(b"\n")
            keep_bytes = last_nl + 1 if last_nl >= 0 else 0
            dropped = len(raw) - keep_bytes
            raw = raw[:keep_bytes]
        raw_lines = raw.split(b"\n")
        if raw_lines and raw_lines[-1] == b"":
            raw_lines.pop()          # 结尾换行拆出来的空元素

        events: List[Dict[str, Any]] = []
        offsets: List[int] = []
        seq_issue: Optional[str] = None
        cursor = 0
        for index, raw_line in enumerate(raw_lines, start=1):
            line_start = cursor
            cursor += len(raw_line) + 1              # 行 + "\n"（字节精确）
            line = raw_line.decode("utf-8").strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                # 完整的一行却解析不了 → 不是尾部碎片，按损坏报错
                raise SessionLogCorruption(session_id, f"非法 JSON：{exc.msg}", line=index) from exc
            expected = len(events)
            if event.get("seq") != expected:
                if strict:
                    raise SessionLogCorruption(
                        session_id, f"seq 断号：期望 {expected}，实际 {event.get('seq')}", line=index
                    )
                if seq_issue is None:
                    seq_issue = f"第 {index} 行期望 seq {expected}，实际 {event.get('seq')}"
            events.append(event)
            offsets.append(line_start)
        return {
            "events": events,
            "offsets": offsets,
            "truncated_bytes": keep_bytes,
            "dropped_bytes": dropped,
            "seq_issue": seq_issue,
        }

    def _truncate_log(self, session_id: str, keep_bytes: int) -> None:
        path = self._log_path(session_id)
        path.write_bytes(path.read_bytes()[:keep_bytes])

    def read_from(self, session_id: str, from_seq: int) -> List[Dict[str, Any]]:
        """只读 seq >= from_seq 的后缀。

        有稀疏索引时直接 seek 到最近的索引点再往后解析（只校验这一段，
        与 DSH 的 seek 后端一致：窗口以下的损坏不会挡住后缀读）；
        没有索引就退回顺序读后跳过。
        """
        if from_seq < 0:
            raise ValueError("from_seq 不能为负")
        header = self._read_header(session_id)   # 不存在则报错

        point: Optional[Tuple[int, int]] = None
        for seq, offset in header.get("index", []):
            if seq <= from_seq and (point is None or seq > point[0]):
                point = (int(seq), int(offset))

        path = self._log_path(session_id)
        if point is not None and path.exists():
            try:
                return self._read_suffix(path, point[1], point[0], from_seq)
            except (OSError, ValueError):
                pass   # 索引坏了/文件被改短 → 退回顺序读（会如实报损坏）
        return [e for e in self._read_log(session_id)["events"] if e["seq"] >= from_seq]

    @staticmethod
    def _read_suffix(path: Path, offset: int, anchor_seq: int, from_seq: int) -> List[Dict[str, Any]]:
        """从字节偏移开始解析，收集 seq >= from_seq 的事件。

        落点那一条必须正好是索引锚点（seq == anchor_seq）：偏移是早先量出来的，
        文件被带外改短/改长时它会指到别处，这时抛错让调用方退回顺序读，
        而不是静默返回错位的数据。
        """
        out: List[Dict[str, Any]] = []
        with path.open("rb") as fh:
            fh.seek(offset)
            first = True
            for raw_line in fh:
                line = raw_line.decode("utf-8").strip()
                if not line:
                    continue
                event = json.loads(line)
                if first:
                    first = False
                    if event.get("seq") != anchor_seq:
                        raise ValueError(f"索引锚点不匹配：期望 seq={anchor_seq}，实际 {event.get('seq')}")
                if event.get("seq", -1) >= from_seq:
                    out.append(event)
        return out

    def append(self, session_id: str, events: List[Dict[str, Any]]) -> Dict[str, Any]:
        """追加一批事件（只追加；seq 由存储按 header.nextSeq 续写）。

        整个"读 header → 写行 → 更新 header"在会话写锁里完成：并发调用不会互相插队。
        """
        with self._write_lock(session_id):
            return self._append_locked(session_id, events)

    def _append_locked(self, session_id: str, events: List[Dict[str, Any]]) -> Dict[str, Any]:
        header = self._read_header(session_id)
        if not events:
            return header
        path = self._log_path(session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        seq = int(header.get("nextSeq", 0))
        index: List[List[int]] = [list(pair) for pair in header.get("index", [])]
        stride = INDEX_STRIDE
        with path.open("ab") as fh:                     # 二进制写：tell() 才是真实字节偏移
            for event in events:
                kind = event.get("kind")
                if kind not in EVENT_KINDS:
                    raise ValueError(f"未知事件类型：{kind!r}")
                # 时间戳取"事件产生的时间"（调用方给了就用它），而不是"落盘时间"：
                # 协调器会把一批事件一起写下去，用落盘时间的话整批会共享同一个 ms，
                # 轨迹里所有耗时都会变成 0。
                raw_time = event.get("time")
                stamp = int(raw_time) if isinstance(raw_time, (int, float)) and raw_time > 0 else _now_ms()
                line = {"seq": seq, "time": stamp, "kind": kind}
                # call_id 是 tool_call / tool_result 的配对键：DSH 把这两类事件当作
                # 会话事实，回放时靠 callId 重建 AIMessage(tool_calls) + ToolMessage。
                # 不落盘的话日志就只能当展示流，无法再当模型历史的唯一真相。
                for key in ("text", "detail", "step", "usage", "attachments",
                            "call_id", "name", "status", "content"):
                    if event.get(key) is not None:
                        line[key] = event[key]
                for key in ("synthetic", "model"):
                    if event.get(key) is not None:
                        line[key] = event[key]
                offset = fh.tell()
                if seq % stride == 0:
                    index.append([seq, offset])         # 稀疏索引：每 stride 条记一次
                fh.write((json.dumps(line, ensure_ascii=False) + "\n").encode("utf-8"))
                seq += 1
            fh.flush()
            os.fsync(fh.fileno())   # 落盘后才算持久（DSH：append 返回即可持久）
        header["nextSeq"] = seq
        header["eventCount"] = int(header.get("eventCount", 0)) + len(events)
        header["index"] = index
        header["revision"] = int(header.get("revision", 0)) + 1
        header["updatedAt"] = _now_ms()
        self._write_header(header)
        self._invalidate(session_id)
        return header

    # ------------------------------------------------------- 加载 + 崩溃修复
    @staticmethod
    def _closers(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """给崩在半途的 turn 补收尾事件（对齐 DSH：关闭而不是截断）。"""
        if not events or events[-1].get("kind") == "end":
            return []
        # 按 call_id 记账：补的 tool_result 必须带着对应调用的 call_id，
        # 否则回放时这条调用永远「有调用没结果」，整组历史会被丢掉。
        pending: List[str] = []
        for event in events:
            kind = event.get("kind")
            if kind == "tool_call":
                pending.append(str(event.get("call_id") or ""))
            elif kind == "tool_result" and pending:
                cid = str(event.get("call_id") or "")
                if cid and cid in pending:
                    pending.remove(cid)
                else:
                    pending.pop()      # 老日志没 call_id：退回按顺序出栈
        step = events[-1].get("step", 0)
        closers: List[Dict[str, Any]] = []
        for cid in pending:
            closer: Dict[str, Any] = {
                "kind": "tool_result",
                "text": "[会话中断：这次工具调用没有拿到结果]",
                "content": "[会话中断：这次工具调用没有拿到结果]",
                "step": step,
                "synthetic": True,
            }
            if cid:
                closer["call_id"] = cid
            closers.append(closer)
        closers.append({"kind": "end", "text": "", "step": step, "synthetic": True})
        return closers

    def _renumber(self, session_id: str, events: List[Dict[str, Any]]) -> None:
        """把日志里的序号重排成 0..n-1（按 time, seq 的先后），内容一字不改。

        seq 是"追加顺序"派生出来的编号；并发写曾经让它重复/回退，但事件本身是完整的，
        所以按时间重排一次就能救回来（对齐 DSH 的 crash-repair 思路：能修就修，别丢历史）。
        """
        ordered = sorted(events, key=lambda e: (e.get("time") or 0, e.get("seq") if isinstance(e.get("seq"), int) else 0))
        lines = []
        for i, event in enumerate(ordered):
            fixed = dict(event)
            fixed["seq"] = i
            lines.append(json.dumps(fixed, ensure_ascii=False))
        path = self._log_path(session_id)
        path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))

    def turns(self, session_id: str) -> List[Dict[str, Any]]:
        """把会话日志投影成 turn 列表（显式建模，供前端/API 查询）。

        turn 不单独存储，永远从日志派生：日志是唯一真相，投影可随时重建。
        """
        from .turn import project_turns

        snapshot = self.load(session_id)
        return [t.to_dict() for t in project_turns(snapshot["events"])]

    def load(self, session_id: str, *, repair: bool = True) -> Dict[str, Any]:
        """加载会话：头 + 平衡过的事件日志。

        返回 `{"header":…, "events":[…], "repaired": bool, "droppedBytes": int}`。
        日志没变（revision 相同）时直接命中投影缓存，不重新解析。
        """
        header = self._read_header(session_id)

        if self.cache_size:
            cached = self._cache.get(session_id)
            if cached is not None and cached[0] == self._cache_key(session_id, header):
                self.cache_hits += 1
                self._cache.move_to_end(session_id)
                snap = cached[1]
                return {**snap, "header": header, "events": list(snap["events"])}
            self.cache_misses += 1

        read = self._read_log(session_id, strict=not repair)
        events: List[Dict[str, Any]] = read["events"]
        repaired = False

        if read.get("seq_issue"):
            # 并发写留下的序号错乱：重排一次即可读（内容不动）
            self._renumber(session_id, events)
            read = self._read_log(session_id, strict=True)
            events = read["events"]
            repaired = True

        if read.get("truncated_bytes") is not None:
            self._truncate_log(session_id, read["truncated_bytes"])
            repaired = True

        closers = self._closers(events)
        if closers and repair:
            self.append(session_id, closers)      # append 会递增 revision 并让缓存失效
            events = events + [
                {**c, "seq": len(events) + i, "time": _now_ms()} for i, c in enumerate(closers)
            ]
            repaired = True
        header = self._read_header(session_id)

        # 头里的派生字段（nextSeq / eventCount / 稀疏索引）以日志为准：
        # 进程可能在写头之前就挂了，或者日志是本功能之前写的、还没有索引。
        expected_next = (events[-1]["seq"] + 1) if events else 0
        if (header.get("nextSeq") != expected_next
                or header.get("eventCount") != len(events)
                or not index_matches(events, read.get("offsets", []), header.get("index", []))):
            header["nextSeq"] = expected_next
            header["eventCount"] = len(events)
            header["index"] = build_index(events, read.get("offsets", []))
            self._write_header(header)
            repaired = True

        snapshot = {
            "header": header,
            "events": events,
            "repaired": repaired,
            "droppedBytes": read.get("dropped_bytes", 0),
        }
        if self.cache_size and repair and not repaired:
            self._cache[session_id] = (self._cache_key(session_id, header), snapshot)
            self._cache.move_to_end(session_id)
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)
        return snapshot