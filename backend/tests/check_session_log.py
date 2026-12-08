# -*- coding: utf-8 -*-
"""
check_session_log.py —— 会话日志存储（事件溯源）自检

不依赖 pytest：直接 `python tests/check_session_log.py` 跑，
覆盖：懒物化 / 只追加 / seq 连续 / list 只读头 / 尾部碎片丢弃 /
中间损坏报错 / 崩溃修复（补收尾事件）/ 头字段自愈 / 改名 / 删除 / 后缀读。
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plexus.session.log_store import (  # noqa: E402
    SessionLogCorruption,
    SessionLogStore,
    SessionNotFound,
)

FAILED = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global FAILED
    if not ok:
        FAILED += 1
    print(("  OK   " if ok else "  FAIL ") + name + (f"   [{extra}]" if extra else ""))


def expect_raise(name: str, exc: type, fn) -> None:
    try:
        fn()
    except exc as err:
        check(name, True, type(err).__name__)
    except Exception as err:  # noqa: BLE001
        check(name, False, f"抛了 {type(err).__name__}: {err}")
    else:
        check(name, False, "没有抛异常")


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="plexus-log-"))
    store = SessionLogStore(root)
    try:
        print("----- 新建 / 懒物化 -----")
        header = store.create("Redis 作业")
        sid = header["id"]
        check("header.json 已写", (root / sid / "header.json").exists())
        check("log.jsonl 还没建（懒物化）", not (root / sid / "log.jsonl").exists())
        check("头字段完整", all(k in header for k in ("version", "id", "title", "createdAt", "nextSeq", "eventCount")))

        print("----- 懒物化：还没写过事件的会话也能读（曾经的 500） -----")
        lazy = store.load(sid)
        check("只有 header、没有 log.jsonl 时 load 不报错", lazy["events"] == [] and lazy["repaired"] is False)
        check("底层读返回结构里有 offsets（少了它就会 KeyError）", "offsets" in store._read_log(sid))
        check("空会话后缀读也是空", store.read_from(sid, 0) == [])
        check("空会话也能列出来", any(h["id"] == sid for h in store.list()))

        print("----- 只追加 + seq 连续 -----")
        store.append(sid, [{"kind": "user", "text": "扫一遍目录"}])
        store.append(sid, [
            {"kind": "thinking", "text": "先看看"},
            {"kind": "tool_call", "text": "调用 list_dir", "detail": "{'path': '.'}"},
        ])
        loaded = store.load(sid, repair=False)   # 这个 turn 还没收尾，先不开修复
        check("事件按 seq 0,1,2 落盘", [e["seq"] for e in loaded["events"]] == [0, 1, 2])
        check("每行带 time", all(isinstance(e.get("time"), int) for e in loaded["events"]))
        check("头里 nextSeq/eventCount 跟着走", loaded["header"]["nextSeq"] == 3 and loaded["header"]["eventCount"] == 3)

        print("----- 时间戳：用调用方给的产生时间，不是落盘时间 -----")
        ts = store.create("时间戳")["id"]
        base = 1_700_000_000_000
        store.append(ts, [{"kind": "user", "text": "a", "time": base},
                          {"kind": "assistant", "text": "b", "time": base + 120},
                          {"kind": "end", "text": "", "time": base + 900}])
        stamps = [e["time"] for e in store.load(ts)["events"]]
        check("显式时间戳原样落盘（一批也不会共享同一个 ms）", stamps == [base, base + 120, base + 900], str(stamps))
        store.append(ts, [{"kind": "assistant", "text": "c"}])
        auto = store.load(ts)["events"][-1]["time"]
        check("没给时间戳就自动盖一个", isinstance(auto, int) and auto > base)
        store.delete(ts)

        print("----- list() 只读头 -----")
        log_path = root / sid / "log.jsonl"
        intact = log_path.read_text(encoding="utf-8")
        log_path.write_text("{不是 JSON}\n", encoding="utf-8")  # 日志弄坏
        listed = store.list()
        check("日志坏了 list() 依然可用（没解析日志）", len(listed) == 1 and listed[0]["title"] == "Redis 作业")
        log_path.write_text(intact, encoding="utf-8")  # 原样还原
        store.append(sid, [
            {"kind": "tool_result", "text": "README.md docs/"},
            {"kind": "assistant", "text": "## 结果\n\n- 3 项\n"},
            {"kind": "end", "text": ""},
        ])
        settled = store.load(sid)
        check("补齐收尾后 seq 继续到 5", [e["seq"] for e in settled["events"]] == [0, 1, 2, 3, 4, 5])
        check("turn 已收尾 → 无需修复", settled["repaired"] is False)

        print("----- 后缀读 read_from -----")
        tail = store.read_from(sid, 4)
        check("只回 seq>=4 的事件", [e["seq"] for e in tail] == [4, 5])

        print("----- 尾部碎片：丢 -----")
        with (root / sid / "log.jsonl").open("a", encoding="utf-8") as fh:
            fh.write('{"seq": 6, "kind": "assist')  # 没写完、没换行
        first = store.load(sid)
        check("碎片被识别为修复", first["repaired"] is True, f"droppedBytes={first['droppedBytes']}")
        check("碎片没进事件列表", [e["seq"] for e in first["events"]] == [0, 1, 2, 3, 4, 5])
        check("碎片已从文件里截掉", not (root / sid / "log.jsonl").read_text(encoding="utf-8").endswith("assist"))

        print("----- 中间损坏：报错，不静默吞 -----")
        lines = log_path.read_text(encoding="utf-8").splitlines()
        broken = lines[:2] + ["{坏行}"] + lines[3:]
        log_path.write_text("\n".join(broken) + "\n", encoding="utf-8")
        expect_raise("非法 JSON → SessionLogCorruption", SessionLogCorruption,
                     lambda: store.load(sid, repair=False))
        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        gap = lines[:2] + [json.dumps({"seq": 99, "kind": "assistant", "text": "x"})] + lines[2:]
        log_path.write_text("\n".join(gap) + "\n", encoding="utf-8")
        expect_raise("seq 断号 → 严格读报错（默认会重排修复）", SessionLogCorruption,
                     lambda: store.load(sid, repair=False))
        log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        print("----- 崩溃修复：半途 turn 配平 -----")
        crash = store.create("跑到一半")
        csid = crash["id"]
        store.append(csid, [
            {"kind": "user", "text": "帮我扫目录"},
            {"kind": "thinking", "text": "开始扫"},
            {"kind": "tool_call", "text": "调用 list_dir", "detail": "{'path': '.'}", "step": 1},
            {"kind": "tool_result", "text": "README.md", "step": 1},
            {"kind": "tool_call", "text": "调用 read_file", "detail": "{'path': 'a.txt'}", "step": 2},
            {"kind": "assistant", "text": "正在读…", "step": 2},
        ])
        repaired = store.load(csid)
        kinds = [e["kind"] for e in repaired["events"]]
        check("补了没收结果的 tool_result + end", kinds[-2:] == ["tool_result", "end"], " → ".join(kinds[-4:]))
        check("补的事件标了 synthetic", repaired["events"][-1].get("synthetic") is True)
        check("收尾事件已落盘（头里 eventCount 跟着涨）", store.load(csid)["header"]["eventCount"] == 8)
        again = store.load(csid)
        check("再次 load 幂等（不再补）", again["repaired"] is False)

        print("----- 头字段自愈 -----")
        hp = root / csid / "header.json"
        bad_header = json.loads(hp.read_text(encoding="utf-8"))
        bad_header["nextSeq"] = 0
        bad_header["eventCount"] = 0
        hp.write_text(json.dumps(bad_header, ensure_ascii=False), encoding="utf-8")
        healed = store.load(csid)
        check("按日志重建 nextSeq/eventCount", healed["header"]["nextSeq"] == 8 and healed["header"]["eventCount"] == 8)
        check("标记为已修复", healed["repaired"] is True)

        print("----- 稀疏索引 + seek 读 -----")
        kid = store.create("索引测试")["id"]
        # 151 条且 turn 收尾（最后一条 end），这样后面不会掺进"崩溃修复"补的事件
        store.append(kid, [{"kind": "assistant", "text": f"line {i}"} for i in range(150)]
                          + [{"kind": "end", "text": ""}])
        head = store.header(kid)
        check("头里有稀疏索引（每 64 条一个点）",
              [pair[0] for pair in head["index"]] == [0, 64, 128], str([pair[0] for pair in head["index"]]))
        tail = store.read_from(kid, 100)
        check("read_from 返回 seq>=100 的后缀", [e["seq"] for e in tail] == list(range(100, 151)))

        kid_log = root / kid / "log.jsonl"
        intact_bytes = kid_log.read_bytes()
        intact_lines = intact_bytes.decode("utf-8").splitlines()
        # 造一个"字节长度完全相同"的坏行：这样后面各行的偏移不变，
        # 正好用来验证 seek 读只校验自己那一段（DSH 文档里的 seek 语义）
        first_bytes = intact_lines[0].encode("utf-8")
        corrupt_bytes = b"{" + b" " * (len(first_bytes) - 2) + b"}"
        kid_log.write_bytes(corrupt_bytes + b"\n"
                            + b"\n".join(l.encode("utf-8") for l in intact_lines[1:]) + b"\n")
        expect_raise("坏区在开头 → 严格读必须报错", SessionLogCorruption,
                     lambda: store.load(kid, repair=False))
        suffix = store.read_from(kid, 100)
        check("seek 读只校验后缀，跳过坏区", [e["seq"] for e in suffix] == list(range(100, 151)))
        kid_log.write_bytes(intact_bytes)   # 按字节原样还原（CRLF 翻译会让索引"看起来"变了）

        print("----- 投影缓存（source-qualified revision 命中）-----")
        store.cache_hits = 0
        store.cache_misses = 0
        first = store.load(kid)
        second = store.load(kid)
        check("turn 已收尾 → 首次读不用修复", first["repaired"] is False)
        check("第二次读命中投影缓存", store.cache_hits == 1 and store.cache_misses == 1,
              f"hits={store.cache_hits} misses={store.cache_misses}")
        check("命中时内容一致", [e["seq"] for e in first["events"]] == [e["seq"] for e in second["events"]])

        store.append(kid, [{"kind": "assistant", "text": "追加后的事件"}, {"kind": "end", "text": ""}])
        third = store.load(kid)
        check("追加后缓存失效（读到新事件）",
              any(e.get("text") == "追加后的事件" for e in third["events"]))

        out_of_band_seq = store.header(kid)["nextSeq"]
        with kid_log.open("ab") as fh:   # 带外写入：别的进程可能直接追加日志
            fh.write((json.dumps({"seq": out_of_band_seq, "time": 1, "kind": "end", "text": ""},
                                 ensure_ascii=False) + "\n").encode("utf-8"))
        fourth = store.load(kid)
        check("带外改动也被察觉（size/mtime 进了缓存键）",
              fourth["header"]["nextSeq"] == out_of_band_seq + 1, f"nextSeq={fourth['header']['nextSeq']}")

        kid_header_path = root / kid / "header.json"
        broken_header = json.loads(kid_header_path.read_text(encoding="utf-8"))
        broken_header["index"] = [[0, 999999]]
        kid_header_path.write_text(json.dumps(broken_header, ensure_ascii=False), encoding="utf-8")
        healed = store.load(kid)
        check("索引被改坏 → 按日志重建", healed["repaired"] is True and healed["header"]["index"][0][1] == 0)
        store.delete(kid)

        print("----- 并发 append：序号不能乱（曾经的 409 根因）-----")
        conc = store.create("并发写")["id"]
        conc_log = root / conc / "log.jsonl"

        def hammer(n: int) -> None:
            for i in range(40):
                store.append(conc, [{"kind": "assistant", "text": f"w{n}-{i}"}])

        threads = [threading.Thread(target=hammer, args=(n,)) for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        snap = store.load(conc, repair=False)          # repair=False 会严格校验 seq
        texts = [e["text"] for e in snap["events"]]
        check("seq 连续（4 线程 × 40 条）",
              [e["seq"] for e in snap["events"]] == list(range(160)), str(len(snap["events"])))
        check("事件不重不漏", len(texts) == 160 and len(set(texts)) == 160,
              f"{len(texts)} 条 / 去重 {len(set(texts))}")

        print("----- seq 错乱：load 会重排修复（内容不动）-----")
        bad = store.create("错乱")["id"]
        bad_log = root / bad / "log.jsonl"
        store.append(bad, [{"kind": "assistant", "text": f"e{i}", "time": 1_700_000_000_000 + i} for i in range(4)])
        rows = [json.loads(l) for l in bad_log.read_text(encoding="utf-8").splitlines()]
        rows[2]["seq"] = 1                              # 制造重复 + 回退
        bad_log.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        expect_raise("严格读仍然报错（不放过）", SessionLogCorruption, lambda: store.load(bad, repair=False))
        fixed = store.load(bad)
        check("修复后 seq 连续", [e["seq"] for e in fixed["events"]] == list(range(len(fixed["events"]))),
              str([e["seq"] for e in fixed["events"]]))
        check("内容一条没丢", sorted(e["text"] for e in fixed["events"] if e["kind"] == "assistant")
              == ["e0", "e1", "e2", "e3"])
        check("标记为已修复", fixed["repaired"] is True)
        check("再读一次已经干净", store.load(bad, repair=False)["events"][0]["seq"] == 0)
        store.delete(conc)
        store.delete(bad)

        print("----- 改名 / 删除 -----")
        store.rename(sid, "Redis 作业（改）")
        check("改名生效", store.list() and {h["id"]: h for h in store.list()}[sid]["title"] == "Redis 作业（改）")
        store.delete(sid)
        check("删除后不在列表里", all(h["id"] != sid for h in store.list()))
        check("目录已移除", not (root / sid).exists())
        expect_raise("删不存在的会话 → SessionNotFound", SessionNotFound, lambda: store.delete(sid))
        expect_raise("读不存在的会话 → SessionNotFound", SessionNotFound, lambda: store.load("nope"))

        print()
        print("ALL PASS" if FAILED == 0 else f"{FAILED} FAILED")
        return 1 if FAILED else 0
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
