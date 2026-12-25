# -*- coding: utf-8 -*-
"""
api/app.py —— Plexus Harness HTTP / SSE 接口层

职责：
  1. GET    /api/health            健康检查（返回当前模型与是否已配置 API key）
  2. POST   /api/run               接收前端任务，流式调用【真实大模型】并以 SSE 推回前端
  3. GET    /api/sessions          列出会话（只读会话头，不解析日志）
  4. POST   /api/sessions          新建会话
  5. GET    /api/sessions/{id}     读一个会话（头 + 事件日志，含崩溃修复）
  6. POST   /api/sessions/{id}/events  追加事件（只追加）
  7. PATCH  /api/sessions/{id}     改名
  8. DELETE /api/sessions/{id}     删除

会话按「事件溯源」落盘（对齐 DeepSeek Harness 的 session-persistence）：
每个会话一个目录，header.json 存会话头、log.jsonl 存只追加的事件日志。
目录用 PLEXUS_SESSIONS_DIR 配置，默认 backend/sessions。

前端契约（src/api.ts）：
  SSE 每条事件格式 ->  data: {"kind":"thinking|tool_call|tool_result|end","text":..., "detail":..., "step":N}\n\n

配置：
  在 backend/ 目录下建 .env 文件（或直接设系统环境变量）：
      PLEXUS_MODEL=deepseek-chat
      DEEPSEEK_API_KEY=sk-xxxxxxxx
      OPENAI_BASE_URL=https://api.deepseek.com/v1     # 可选；用别的 OpenAI 兼容服务时改这里
      PLEXUS_MAX_STEPS=200                            # 可选；单轮步数保险丝（防失控，正常不用调）
  启动：python main.py            （在 backend/ 目录下）
"""
from __future__ import annotations

import asyncio
import hmac
import json
import os
import sys
import time
import uuid
from pathlib import Path

# 直接用 `python plexus/api/app.py` 跑时，sys.path[0] 是 api/ 而不是 backend/，
# 这里把 backend/ 补进去，省得 import plexus 失败（`python -m plexus.api.app` 不受影响）。
if __package__ in (None, "") and str(Path(__file__).resolve().parents[2]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel


# --------------------------------------------------------------------------- #
# 模型模块：.env 加载、配置读写、环境切换、模型工厂全部收拢到
# plexus.model.settings。api 层只保留 HTTP 适配与向后兼容的薄封装。
# --------------------------------------------------------------------------- #
from plexus.model.settings import (  # noqa: E402
    ModelSettings,
    ModelSettingsError,
    read_env_file,
)


def _load_env_file() -> None:
    # API key 以 .env 为准覆盖进程环境：否则 shell / IDE 里残留的旧 key 会让
    # setdefault 静默失效，启动后仍然拿旧 key 去请求（表现为 401 invalid_api_key）。
    # 其他配置保留显式进程环境优先，方便测试/多实例覆盖（如 PLEXUS_SESSIONS_DIR）。
    key_vars = {"DEEPSEEK_API_KEY", "OPENAI_API_KEY"}
    env_path = Path(__file__).resolve().parents[2] / ".env"
    for key, value in read_env_file(env_path).items():
        if key in key_vars:
            os.environ[key] = value
        else:
            os.environ.setdefault(key, value)


_load_env_file()

_MODEL = ModelSettings()
_MODEL.apply()


# 测试里的 monkeypatch 入口（例如 tests/check_history_replay.py
# 会直接替换 plexus.api.app.build_llm）。
def _load_runtime_config() -> Dict[str, Any]:
    return _MODEL.load()


def _reload_env_key_if_changed() -> bool:
    return _MODEL.reload_env_key_if_changed()


# --------------------------------------------------------------------------- #
# 会话日志存储（事件溯源：header.json + 只追加的 log.jsonl）
# --------------------------------------------------------------------------- #
from contextlib import asynccontextmanager  # noqa: E402

from plexus.session.coordinator import SessionWriteCoordinator  # noqa: E402
from plexus.session.log_store import (  # noqa: E402
    SessionLogCorruption,
    SessionLogStore,
    SessionNotFound,
)
from plexus.hitl.manager import HITLManager  # noqa: E402
from plexus.observability.tracer import Tracer  # noqa: E402

# 默认会话目录锚在 backend/ 下（绝对路径）：相对路径会跟着"启动时的工作目录"跑，
# 从 IDE 直接跑脚本时会落到 backend/plexus/sessions，非常难找。
_DEFAULT_SESSIONS_DIR = Path(__file__).resolve().parents[2] / "sessions"
_SESSIONS = SessionLogStore(os.getenv("PLEXUS_SESSIONS_DIR") or _DEFAULT_SESSIONS_DIR)
# 写协调器：事件先进缓冲，由固定窗口批量落盘；turn 边界用 flush() 做屏障。
_COORDINATOR = SessionWriteCoordinator(
    _SESSIONS,
    max_delay_ms=int(os.getenv("PLEXUS_WRITE_BATCH_MS", "200")),
    max_pending=int(os.getenv("PLEXUS_WRITE_MAX_PENDING", "4096")),
)

# 长对话外置：被上下文预算裁掉的历史落到 backend/data/context/，可按 key 召回。
from plexus.storage import FileStorage  # noqa: E402

_DEFAULT_CONTEXT_DIR = Path(__file__).resolve().parents[2] / "data" / "context"
_CONTEXT_STORAGE = FileStorage(os.getenv("PLEXUS_CONTEXT_DIR") or _DEFAULT_CONTEXT_DIR)

# 全局唯一的 LangGraph checkpointer：同一服务进程内，
# 同一 thread_id 的多次 /api/run 会共享对话历史（list_dir 返回的路径、
# read_file 的结果都会被模型看到）。服务重启后清空 — 符合预期。
from plexus.storage.memory import build_checkpointer
_CHECKPOINTER = build_checkpointer()


# --------------------------------------------------------------------------- #
# 会话级并发锁
#   同一 thread_id 同时跑两个 /api/run 会抢同一个 LangGraph checkpoint：
#   A 的 checkpoint 被 B 覆盖、日志里两条 user 事件交错、工具调用配对错乱。
#   这里按会话分桶加锁：同会话串行、不同会话并行；拿不到锁立即返回 session_busy，
#   而不是让用户在 SSE 上干等（前端可据此提示"该会话正在运行"）。
# --------------------------------------------------------------------------- #
class SessionRunLocks:
    """按 session_id 分桶的 asyncio 锁池。"""

    def __init__(self) -> None:
        self._locks: Dict[str, asyncio.Lock] = {}
        self._guard = asyncio.Lock()

    async def acquire(self, session_id: str) -> Optional[asyncio.Lock]:
        """非阻塞尝试获取会话锁；成功返回锁对象（释放时用），已在运行则返回 None。"""
        async with self._guard:
            lock = self._locks.get(session_id)
            if lock is None:
                lock = self._locks[session_id] = asyncio.Lock()
        if lock.locked():
            return None
        await lock.acquire()
        return lock

    def release(self, session_id: str, lock: asyncio.Lock) -> None:
        """释放会话锁；空闲时顺手清掉桶，避免会话多了以后无限堆积。"""
        if lock.locked():
            lock.release()
        if not lock.locked() and self._locks.get(session_id) is lock:
            self._locks.pop(session_id, None)


_RUN_LOCKS = SessionRunLocks()


class LockedStreamingResponse(StreamingResponse):
    """SSE 流响应：流结束/异常/客户端在首个事件前断开，都保证释放会话锁。

    生成器里的 finally 只在迭代开始后才执行；客户端连上就断（一个事件都没消费）
    时生成器根本没启动，靠这层 __call__ 的 finally 兜底，避免会话被永久锁死。
    release 是幂等的，和生成器里的释放重复调用没有副作用。
    """

    def __init__(self, content, *, session_id: str, run_lock: asyncio.Lock, **kwargs: Any) -> None:
        super().__init__(content, **kwargs)
        self._lock_session_id = session_id
        self._run_lock = run_lock

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[override]
        try:
            await super().__call__(scope, receive, send)
        finally:
            _RUN_LOCKS.release(self._lock_session_id, self._run_lock)

# 全局审批队列：/api/run 里挂到图上，前端通过 /api/approvals/{id} 给出决定。
# 落盘到 backend/data/approvals.json：审批历史可审计；服务重启时上一进程遗留的
# pending 会被标记为 interrupted（那一轮运行已经随进程结束，不会再有僵尸审批）。
_DEFAULT_APPROVALS_PATH = Path(__file__).resolve().parents[2] / "data" / "approvals.json"
_HITL = HITLManager(os.getenv("PLEXUS_APPROVALS_PATH") or _DEFAULT_APPROVALS_PATH)

# --------------------------------------------------------------------------- #
# 运行时：微内核 + 能力包 + 调度器 + AgentLogger
#   这些模块此前是独立实现，这里统一接进服务生命周期与 /api/run 主循环。
# --------------------------------------------------------------------------- #
from plexus.runtime import build_runtime  # noqa: E402
from plexus.mcp import MCPConnectionError  # noqa: E402

_DEFAULT_AGENT_LOG = Path(__file__).resolve().parents[2] / "data" / "agent_events.jsonl"
_DEFAULT_KERNEL_CONFIG = Path(__file__).resolve().parents[2] / "data" / "kernel_config.json"


def _kernel_config_path() -> Path:
    return Path(os.getenv("PLEXUS_KERNEL_CONFIG") or _DEFAULT_KERNEL_CONFIG)


def _load_kernel_config() -> Dict[str, Dict[str, Any]]:
    """读取插件配置覆盖（持久化在 data/kernel_config.json）。"""
    path = _kernel_config_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)}


def _save_kernel_config(cfg: Dict[str, Dict[str, Any]]) -> None:
    path = _kernel_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


_KERNEL_CONFIG = _load_kernel_config()

_RUNTIME = build_runtime(
    agent_log_path=os.getenv("PLEXUS_AGENT_LOG") or _DEFAULT_AGENT_LOG,
    session_flush=lambda: _COORDINATOR.flush(),
    hitl_prune=lambda: _HITL.prune(),
    max_steps=int(os.getenv("PLEXUS_MAX_STEPS", "200")),
    flush_interval=float(os.getenv("PLEXUS_FLUSH_INTERVAL", "2")),
    prune_interval=float(os.getenv("PLEXUS_PRUNE_INTERVAL", "60")),
    kernel_config=_KERNEL_CONFIG,
    model_settings=_MODEL,
)


def _history_from_session_log(session_id: str) -> List[Any]:
    """没有 checkpoint 时，用会话日志重建模型历史（对齐 DSH 的 deriveMessages）。

    DSH 里模型历史不单独存储，永远从事件日志**重新派生**：日志是唯一真相，
    回放就是重新派生。本函数照同一套规则做：

      - user 事件           -> HumanMessage
      - assistant 事件      -> AIMessage（连续分片拼回一条）
      - tool_call 事件      -> AIMessage(tool_calls=[...])，按 call_id 记账
      - tool_result 事件    -> ToolMessage(tool_call_id=call_id)，与上面的调用严格配对

    配对规则（缺一不可，否则供应商直接 400）：
      - 一条 AIMessage 里可以带多个 tool_calls，它们各自的 ToolMessage 必须
        紧跟其后、且 tool_call_id 逐一对应；
      - 有调用没结果的（进程崩在半途，或本轮还在跑）一律**整组丢弃**，
        而不是留下半截调用 —— 半截调用比丢历史更危险。
    """
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    try:
        snapshot = _SESSIONS.load(session_id)
    except Exception:  # noqa: BLE001 - 日志读不了就当作没有历史
        return []

    out: List[Any] = []
    buf: List[str] = []

    def flush_assistant() -> None:
        text = "".join(buf).strip()
        buf.clear()
        if text:
            out.append(AIMessage(content=text))

    # 只看最近一段：更早的历史在 agent_node 里也会被按预算裁掉，
    # 没必要把几万条旧事件全转成消息对象。
    for ev in (snapshot.get("events") or [])[-200:]:
        kind = ev.get("kind")
        if kind == "user":
            flush_assistant()
            text = str(ev.get("text") or "")
            atts = ev.get("attachments")
            if text or atts:
                out.append(HumanMessage(
                    content=text,
                    additional_kwargs=(
                        {"plexus_attachments": atts} if atts else {}
                    ),
                ))
        elif kind == "assistant":
            buf.append(str(ev.get("text") or ""))
        elif kind == "tool_call":
            # 一个 step 里的所有 tool_call 事件属于同一条 AIMessage。
            # 上一条已经是带 tool_calls 的 AIMessage 且还没收到结果 -> 继续挂在它上面。
            call_id = str(ev.get("call_id") or "")
            if not call_id:
                continue        # 老日志没有 call_id：无法配对，只能放弃这条调用
            call = {
                "name": str(ev.get("name") or ""),
                "args": {},
                "id": call_id,
            }
            # detail 里存的是参数文本；能解析就还原成 dict，解析不了就留空 args
            raw_detail = ev.get("detail")
            if isinstance(raw_detail, str) and raw_detail.strip():
                try:
                    import ast as _ast
                    parsed = _ast.literal_eval(raw_detail)
                    if isinstance(parsed, dict):
                        call["args"] = parsed
                except (ValueError, SyntaxError):
                    pass
            if not call["name"]:
                # 兜底：老日志没有 name 字段时，从 text（"调用 xxx"）里取
                text = str(ev.get("text") or "")
                if text.startswith("调用 "):
                    call["name"] = text[3:].strip()
            if not call["name"]:
                continue
            if out and isinstance(out[-1], AIMessage) and getattr(out[-1], "tool_calls", None):
                prev = out[-1]
                out[-1] = AIMessage(
                    content=prev.content,
                    tool_calls=list(prev.tool_calls) + [call],
                )
            else:
                flush_assistant()
                out.append(AIMessage(content="", tool_calls=[call]))
        elif kind == "tool_result":
            flush_assistant()
            call_id = str(ev.get("call_id") or "")
            if not call_id:
                continue
            # 优先用完整 content（会话事实）；老日志只有 text 预览，只能退回它。
            body = ev.get("content")
            if not isinstance(body, str) or not body:
                body = str(ev.get("text") or "")
            out.append(ToolMessage(content=body, tool_call_id=call_id))
        else:
            flush_assistant()
    flush_assistant()

    # 收尾校验：把「有调用没结果」的 AIMessage 整组丢弃。
    # 崩溃 / 打断 / 本轮还在跑的调用都会走到这里，留下半截会让模型 400。
    answered = {
        str(m.tool_call_id) for m in out
        if isinstance(m, ToolMessage) and getattr(m, "tool_call_id", None)
    }
    kept: List[Any] = []
    for m in out:
        if isinstance(m, AIMessage) and getattr(m, "tool_calls", None):
            ids = [str(c.get("id") or "") for c in m.tool_calls]
            if not all(cid in answered for cid in ids):
                continue        # 有调用缺结果：整条 AIMessage 丢弃
        kept.append(m)
    # 结果消息若其调用已被丢弃，也要一起丢（否则出现孤立 ToolMessage）
    kept_ids = {
        str(c.get("id") or "")
        for m in kept if isinstance(m, AIMessage)
        for c in (getattr(m, "tool_calls", None) or [])
    }
    final: List[Any] = []
    for m in kept:
        if isinstance(m, ToolMessage) and str(getattr(m, "tool_call_id", "") or "") not in kept_ids:
            continue
        final.append(m)
    return final


@asynccontextmanager
async def lifespan(_app: "FastAPI"):
    _COORDINATOR.start_background()
    # 微内核按依赖顺序启动插件；调度器同时开始跑后台任务
    await _RUNTIME.start()
    # ===== 启动诊断日志 =====
    from plexus.harness.prompt import SYSTEM_PROMPT
    from plexus.tools.builtin import builtin_tools
    workspace = os.getenv("PLEXUS_WORKSPACE", ".")
    tools = builtin_tools(workspace)
    mode = "Ollama(本地)" if _is_ollama_mode() else "云端"
    print(f"{'='*60}")
    print(f"🚀 Plexus Harness 启动")
    print(f"   模型: {mode} / {os.getenv('PLEXUS_MODEL', '?')}")
    print(f"   Ollama: {os.getenv('OLLAMA_BASE_URL', '(未配置)')}")
    print(f"   API Key: {'✅' if _has_api_key() else '❌'}")
    print(f"   鉴权: {'✅ Bearer token' if _AUTH_TOKEN else '❌ 未启用（PLEXUS_AUTH_TOKEN 为空）'}")
    print(f"   SYSTEM_PROMPT 字数: {len(SYSTEM_PROMPT)}")
    print(f"   工具: {[t.name for t in tools]}")
    print(f"   Workspace: {workspace}")
    from plexus.sandbox import probe_backends, resolve_mode
    _sb_mode = resolve_mode(None)
    print(f"   沙箱模式: {_sb_mode.value} | 后端探测: {probe_backends()}")
    print(f"   内核插件: {_RUNTIME.kernel.started}")
    print(f"   能力包: {_RUNTIME.skills.list()}")
    print(f"{'='*60}")
    try:
        yield
    finally:
        await _RUNTIME.stop()
        _COORDINATOR.close()


class SessionCreateRequest(BaseModel):
    title: str = ""
    cwd: Optional[str] = None
    # 允许客户端指定 id：把本地（离线时）建的会话迁到服务端时沿用同一个 id，
    # 这样 thread_id 不变，模型的会话记忆也跟着延续。
    id: Optional[str] = None


class SessionRenameRequest(BaseModel):
    title: str


class AppendEventsRequest(BaseModel):
    events: List[Dict[str, Any]]


class ApprovalDecisionRequest(BaseModel):
    decision: str        # allowed / denied


# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #
app = FastAPI(title="Plexus Harness", lifespan=lifespan)


# --------------------------------------------------------------------------- #
# 鉴权：可选的 Bearer token（PLEXUS_AUTH_TOKEN）
#   不配该环境变量时保持现状（本地开发免鉴权，向后兼容）；
#   配上以后，除 /api/health 外的所有 /api 接口都要求
#     Authorization: Bearer <token>
#   用 hmac.compare_digest 比较，避免逐字节比较带来的时序侧信道。
#   用纯 ASGI 中间件而不是 BaseHTTPMiddleware：后者会缓冲响应体，
#   把 /api/run 的 SSE 流变成"攒完再发"，实时性直接废掉。
# --------------------------------------------------------------------------- #
class BearerAuthMiddleware:
    def __init__(self, app_: Any, token: str, exempt: tuple = ("/api/health",)) -> None:
        self._app = app_
        self._token = token
        self._exempt = exempt

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self._app(scope, receive, send)
            return
        # 预检请求不带 Authorization，必须放行，否则浏览器连 CORS 都过不了
        if scope.get("method") == "OPTIONS":
            await self._app(scope, receive, send)
            return
        path = scope.get("path", "")
        if not path.startswith("/api") or path in self._exempt:
            await self._app(scope, receive, send)
            return

        header = ""
        for key, value in scope.get("headers") or []:
            if key == b"authorization":
                header = value.decode("latin-1")
                break
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        if token and hmac.compare_digest(token, self._token):
            await self._app(scope, receive, send)
            return

        body = json.dumps(
            {"detail": "未授权：请携带 Authorization: Bearer <token>"},
            ensure_ascii=False,
        ).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": 401,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode("latin-1")),
            ],
        })
        await send({"type": "http.response.body", "body": body})


_AUTH_TOKEN = (os.getenv("PLEXUS_AUTH_TOKEN") or "").strip()
if _AUTH_TOKEN:
    # 先于 CORS 注册：中间件后加者在外层，CORS 才会包住 401 响应
    app.add_middleware(BearerAuthMiddleware, token=_AUTH_TOKEN)

# CORS：默认只放行本地开发地址（前端 dev server 5173 与后端 8001）。
# 上线时用 PLEXUS_CORS_ORIGINS 显式列出域名，逗号分隔；不再用 "*"。
# 注意：开了鉴权（PLEXUS_AUTH_TOKEN）后仍要收窄 CORS —— 否则任意网站
# 都能带着用户浏览器里的凭据去调你的接口。
_DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8001",
    "http://127.0.0.1:8001",
]
_cors_origins = [
    o.strip()
    for o in (os.getenv("PLEXUS_CORS_ORIGINS") or "").split(",")
    if o.strip()
] or _DEFAULT_CORS_ORIGINS
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    # 鉴权走 Authorization 头（不是 Cookie），所以不需要带凭据跨域
    allow_credentials=False,
)


def _is_ollama_mode() -> bool:
    """判断是否走本地 Ollama（有 OLLAMA_BASE_URL 且没配云端 API key）。"""
    return _MODEL.is_ollama_mode()

def _has_api_key() -> bool:
    return _MODEL.has_api_key()


def _now_ms() -> int:
    return int(time.time() * 1000)


def _sse(obj: dict) -> str:
    """SSE 单条消息格式：data: <json>\\n\\n"""
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


def _classify_error(exc: BaseException) -> str:
    """把常见供应商错误翻译成用户能直接照做的提示。"""
    text = f"{type(exc).__name__}: {exc}"
    low = text.lower()
    if "401" in low or "invalid_api_key" in low or "unauthorized" in low:
        return ("API key 无效或已过期：请检查 backend/.env 里的 DEEPSEEK_API_KEY"
                "（已支持热加载，保存后无需重启后端）")
    if "429" in low or "rate limit" in low or "too many requests" in low:
        return "模型服务触发限流（429），请稍后再试"
    if "timeout" in low or "timed out" in low:
        return "模型请求超时，请检查网络或稍后重试"
    if "connection" in low or "connect" in low or "unreachable" in low:
        return "无法连接模型服务，请检查 base_url / 代理 / 网络"
    if any(k in low for k in ("image_url", "image", "vision", "multimodal", "content type")):
        return ("当前模型不接受图片/多模态输入：请换用支持视觉的模型，"
                "或先把图片内容转成文字再发送")
    return f"运行失败: {exc}"


def build_llm(model_override: str | None = None):
    """根据模型模块配置构建 BaseChatModel：Ollama / OpenAI 兼容自动切换。

    model_override：前端下拉框选中的模型名；为空时回落到 .env 的 PLEXUS_MODEL。
    """
    return _MODEL.build_llm(model_override)


class ModelConfigRequest(BaseModel):
    provider: str                       # ollama / openai / anthropic
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: Optional[str] = None
    openai_base_url: str = "https://api.deepseek.com/v1"
    openai_api_key: str = ""
    openai_models: List[str] = []       # 多个模型名，输入框旁边的下拉可切换
    # 兼容旧字段：单个 openai_model
    openai_model: Optional[str] = None
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_api_key: str = ""
    anthropic_models: List[str] = []
    # 兼容旧字段：单个 anthropic_model
    anthropic_model: Optional[str] = None


@app.get("/api/model-config")
def get_model_config():
    """返回当前模型配置（api_key 掩码，不回传明文）。"""
    return _MODEL.public_config()


@app.post("/api/model-config")
async def set_model_config(req: ModelConfigRequest):
    if req.provider.strip().lower() == "anthropic":
        # Anthropic 兼容：默认 claude-sonnet-4-5
        models = [m for m in (req.anthropic_models or []) if m.strip()]
        if not models and req.anthropic_model:
            models = [req.anthropic_model.strip()]
        if not models:
            models = ["claude-sonnet-4-5"]
        api_key = req.anthropic_api_key or ""
    else:
        # 兼容旧字段：只传了 openai_model 字符串时包装成列表
        models = [m for m in (req.openai_models or []) if m.strip()]
        if not models and req.openai_model:
            models = [req.openai_model.strip()]
        if not models:
            models = ["deepseek-chat"]
        api_key = req.openai_api_key or ""
    # 模型模块统一负责：key 写 .env、非敏感配置写 model_config.json、应用环境变量
    cfg = _MODEL.save({
        "provider": req.provider,
        "ollama_base_url": req.ollama_base_url,
        "ollama_model": req.ollama_model,
        "openai_base_url": req.openai_base_url,
        "openai_models": (
            req.openai_models if req.provider.strip().lower() == "anthropic"
            else models
        ),
        "anthropic_base_url": req.anthropic_base_url,
        "anthropic_models": (
            models if req.provider.strip().lower() == "anthropic"
            else req.anthropic_models
        ),
    }, api_key=api_key)
    # 同步到内核配置中心，并重启模型插件（让 /api/kernel/status 立即反映）
    _KERNEL_CONFIG.setdefault("model", {}).update(cfg)
    _save_kernel_config(_KERNEL_CONFIG)
    await _RUNTIME.kernel.reconfigure("model", cfg)
    await _RUNTIME.kernel.restart("model")
    return {
        "ok": True,
        "provider": cfg["provider"],
        "openai_models": cfg.get("openai_models") or [],
        "anthropic_models": cfg.get("anthropic_models") or [],
    }


class ProbeModelsRequest(BaseModel):
    provider: str                       # ollama / openai / anthropic
    ollama_base_url: Optional[str] = None
    openai_base_url: Optional[str] = None
    openai_api_key: Optional[str] = None
    anthropic_base_url: Optional[str] = None
    anthropic_api_key: Optional[str] = None


@app.post("/api/model-config/probe-models")
def probe_models(req: ProbeModelsRequest):
    """用表单里刚填、可能还没保存的凭据，探测远端可用模型列表。

    - Ollama：GET {base}/api/tags，返回 name
    - OpenAI 兼容：GET {base}/models，返回 data[].id
    前端「自动获取可用模型」按钮调这个接口。
    """
    try:
        return _MODEL.probe_models(
            req.provider,
            ollama_base_url=req.ollama_base_url,
            openai_base_url=req.openai_base_url,
            openai_api_key=req.openai_api_key,
            anthropic_base_url=req.anthropic_base_url,
            anthropic_api_key=req.anthropic_api_key,
        )
    except ModelSettingsError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/browse-dir")
def browse_dir(path: str = ""):
    """列出指定目录下的子目录（供前端目录选择器用）。"""
    from pathlib import Path as _P
    p = _P(path).expanduser() if path else _P.home()
    if not p.exists() or not p.is_dir():
        raise HTTPException(status_code=400, detail=f"目录不存在：{path}")
    try:
        entries = []
        for child in sorted(p.iterdir()):
            if child.is_dir() and not child.name.startswith("."):
                entries.append(child.name)
        # Windows 下列出盘符根
        drives = []
        if os.name == "nt" and (not path or path in ("/", "\\")):
            import string
            for letter in string.ascii_uppercase:
                d = f"{letter}:\\"
                if os.path.exists(d):
                    drives.append(d)
        return {"current": str(p.resolve()), "dirs": entries, "drives": drives}
    except PermissionError:
        raise HTTPException(status_code=403, detail="没有权限访问该目录")


@app.post("/api/upload")
async def upload_file(file: "UploadFile"):
    """前端「文件」按钮选的文件，上传到 workspace/uploads/，返回真实绝对路径。

    模型后续用 read_file 工具读这个路径即可（文本文件直接读；
    二进制图片当前模型读不出内容，需要多模态模型）。
    """
    import shutil
    upload_dir = Path(os.getenv("PLEXUS_WORKSPACE", ".")) / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    # 防路径穿越：只用文件名本身
    safe_name = Path(file.filename or "upload.bin").name.replace("..", "_")
    dest = upload_dir / safe_name
    # 重名加时间戳
    if dest.exists():
        stem, suffix = dest.stem, dest.suffix
        dest = upload_dir / f"{stem}_{int(time.time())}{suffix}"
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    from plexus.model.attachments import attachment_kind
    return {
        "path": str(dest),
        "name": dest.name,
        "size": dest.stat().st_size,
        "kind": attachment_kind(dest),
    }


class RunRequest(BaseModel):
    input: str
    model: str | None = None
    perm: str | None = None          # Read Only / Workspace Write / Full access
    thread_id: str = "default"
    # 会话工作目录：前端新建会话时选的目录；传了就用它作为 list_dir/read_file/write_file 的根
    cwd: str | None = None
    # 推理等级：Low / Medium / High（对齐 DeepSeek / OpenAI o 系列 reasoning_effort）。
    # 本地 Ollama 模型暂不消费此字段，先接收入日志，后续按模型能力透传。
    reasoning_effort: str | None = None
    # 本轮附件（上传接口返回的 path/name/kind/size）：图片直达多模态，文本内联，
    # 其他二进制只给路径。只传元数据，不传 base64。
    attachments: list[dict] | None = None


def _filter_tools_by_perm(all_tools, level):
    """按权限级别过滤工具。

    规则统一由 PermissionManager 决定：未登记工具默认按 FULL_ACCESS 处理，
    因此新增工具必须先登记，否则只读 / 工作区写不会放行它。
    内置工具用 preset_permissions 的静态表；MCP 工具由 Runtime 在注册时
    动态补进同一张表，所以这里统一取 _RUNTIME.permissions。
    """
    pm = _RUNTIME.permissions
    unknown = [t.name for t in all_tools if not pm.is_registered(t.name)]
    if unknown:
        print(f"   ⚠️ 未登记权限的工具（仅 Full access 可用）: {unknown}")
    return [t for t in all_tools if pm.can(t.name, level)]


@app.get("/api/health")
def health():
    # 运行中改了 .env 的 key：下次健康检查就生效，不需要重启或再保存一次设置
    _reload_env_key_if_changed()
    return {
        "status": "ok" if _has_api_key() else "no_key",
        "model": os.getenv("PLEXUS_MODEL", "deepseek-chat"),
        "has_api_key": _has_api_key(),
        # 前端据此决定是否必须带 token：本接口豁免鉴权，可匿名探测
        "auth_required": bool(_AUTH_TOKEN),
        "sessions": {
            "dir": str(_SESSIONS.root),
            "cache": {"hits": _SESSIONS.cache_hits, "misses": _SESSIONS.cache_misses},
            "writer": {"pending": _COORDINATOR.pending(), "batches": _COORDINATOR.batches_written},
        },
    }


@app.get("/api/kernel/status")
def kernel_status():
    """微内核/能力包/调度器/可观测性的运行时快照（排障与验收用）。"""
    return _RUNTIME.status()


@app.get("/api/kernel/config")
def get_kernel_config():
    """返回所有插件的合并配置（默认值 + 用户覆盖）。"""
    return {
        "plugins": {
            name: _RUNTIME.kernel.config.all(name)
            for name in _RUNTIME.kernel.plugins
        },
        "started": _RUNTIME.kernel.started,
    }


@app.put("/api/kernel/config/{name}")
async def update_kernel_config(
    name: str, payload: Dict[str, Any], restart: bool = False,
):
    """运行时更新插件配置并落盘；restart=true 时立即 stop→start 生效。"""
    if name not in _RUNTIME.kernel.plugins:
        raise HTTPException(status_code=404, detail=f"插件不存在：{name}")
    if name == "model":
        # 模型配置有独立文件与 .env key，统一走 ModelSettings，避免 key 落到
        # kernel_config.json；这里做一次合并以支持部分字段更新。
        payload = _MODEL.save({**_MODEL.load(), **payload})
    _KERNEL_CONFIG.setdefault(name, {}).update(payload)
    _save_kernel_config(_KERNEL_CONFIG)
    merged = await _RUNTIME.kernel.reconfigure(name, payload)
    restarted = await _RUNTIME.kernel.restart(name) if restart else False
    return {
        "ok": True,
        "name": name,
        "config": merged,
        "restarted": restarted,
        "started": _RUNTIME.kernel.started,
    }


@app.post("/api/kernel/plugins/{name}/restart")
async def restart_kernel_plugin(name: str):
    """运行时重启单个插件（stop → start），用于热更新。"""
    if name not in _RUNTIME.kernel.plugins:
        raise HTTPException(status_code=404, detail=f"插件不存在：{name}")
    restarted = await _RUNTIME.kernel.restart(name)
    return {
        "ok": restarted,
        "name": name,
        "started": _RUNTIME.kernel.started,
    }


@app.post("/api/kernel/plugins/{name}/reload")
async def reload_kernel_plugin(name: str):
    """运行时完整重载插件（stop → uninstall → install → start）。"""
    if name not in _RUNTIME.kernel.plugins:
        raise HTTPException(status_code=404, detail=f"插件不存在：{name}")
    started = await _RUNTIME.kernel.reload(name)
    return {
        "ok": True,
        "name": name,
        "started": started,
        "plugins": _RUNTIME.kernel.started,
    }


# --------------------------------------------------------------------------- #
# 技能（Skills）：列表 / 手动开关 / 目录热重载
# --------------------------------------------------------------------------- #

@app.get("/api/skills")
def list_skills():
    return {
        "skills": _RUNTIME.skills.snapshot(),
        "dir": str(_RUNTIME.skills_dir) if _RUNTIME.skills_dir else None,
        "providers": _RUNTIME.skill_manager.snapshot(),
    }


@app.post("/api/skills/reload")
def reload_skills():
    loaded = _RUNTIME.reload_skills()
    return {
        "ok": True,
        "loaded": [s.name for s in loaded],
        "skills": _RUNTIME.skills.snapshot(),
        "providers": _RUNTIME.skill_manager.snapshot(),
    }


@app.get("/api/skills/{name}")
def get_skill(name: str):
    skill = _RUNTIME.skills.find(name)
    if skill is None:
        raise HTTPException(status_code=404, detail=f"技能不存在：{name}")
    return {
        "skill": {
            "name": skill.name,
            "description": skill.description,
            "instructions": skill.instructions,
            "tools": list(skill.tools),
            "deps": list(skill.deps),
            "enabled": skill.enabled,
            "source": skill.source,
            "priority": skill.priority,
        },
    }


@app.post("/api/skills/{name}/enable")
def enable_skill(name: str):
    try:
        skill = _RUNTIME.skills.enable(name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "skill": skill.name, "skills": _RUNTIME.skills.snapshot()}


@app.post("/api/skills/{name}/disable")
def disable_skill(name: str):
    if _RUNTIME.skills.find(name) is None:
        raise HTTPException(status_code=404, detail=f"技能不存在：{name}")
    _RUNTIME.skills.disable(name, manual=True)
    return {"ok": True, "skill": name, "skills": _RUNTIME.skills.snapshot()}


# --------------------------------------------------------------------------- #
# MCP：server 配置 / 连接 / 工具
# --------------------------------------------------------------------------- #

class MCPServerRequest(BaseModel):
    transport: str = "stdio"
    command: str = ""
    args: List[str] = []
    env: Dict[str, str] = {}
    cwd: Optional[str] = None
    url: str = ""
    headers: Dict[str, str] = {}
    enabled: bool = True
    permission: str = "full_access"
    timeout: float = 60.0


class MCPResourceReadRequest(BaseModel):
    uri: str


@app.get("/api/mcp/servers")
def list_mcp_servers():
    return _RUNTIME.mcp.summary()


@app.put("/api/mcp/servers/{name}")
async def upsert_mcp_server(name: str, req: MCPServerRequest):
    try:
        server = await _RUNTIME.mcp.upsert(name, req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _RUNTIME.refresh_tool_permissions()
    return {"ok": server["status"] == "ready", "server": server,
            "tools": _RUNTIME.tools.snapshot()}


@app.delete("/api/mcp/servers/{name}")
async def delete_mcp_server(name: str):
    existed = await _RUNTIME.mcp.remove(name)
    if not existed:
        raise HTTPException(status_code=404, detail=f"MCP server 不存在：{name}")
    _RUNTIME.refresh_tool_permissions()
    return {"ok": True, "servers": _RUNTIME.mcp.snapshot()}


@app.post("/api/mcp/servers/{name}/connect")
async def connect_mcp_server(name: str):
    try:
        server = await _RUNTIME.mcp.connect(name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _RUNTIME.refresh_tool_permissions()
    return {"ok": server["status"] == "ready", "server": server,
            "tools": _RUNTIME.tools.snapshot()}


@app.post("/api/mcp/servers/{name}/disconnect")
async def disconnect_mcp_server(name: str):
    server = await _RUNTIME.mcp.disconnect(name)
    _RUNTIME.refresh_tool_permissions()
    return {"ok": True, "server": server}


@app.post("/api/mcp/reload")
async def reload_mcp():
    await _RUNTIME.mcp.reload()
    _RUNTIME.refresh_tool_permissions()
    return {"ok": True, **_RUNTIME.mcp.summary()}


@app.get("/api/mcp/tools")
def list_mcp_tools():
    return {"tools": _RUNTIME.tools.snapshot(), "servers": _RUNTIME.mcp.snapshot()}


@app.get("/api/mcp/servers/{name}/resources")
def list_mcp_server_resources(name: str):
    try:
        return _RUNTIME.mcp.resources.snapshot(name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except MCPConnectionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/mcp/servers/{name}/resources/read")
async def read_mcp_server_resource(name: str, req: MCPResourceReadRequest):
    uri = (req.uri or "").strip()
    if not uri:
        raise HTTPException(status_code=400, detail="uri 不能为空")
    try:
        content = await _RUNTIME.mcp.resources.read_resource(name, uri)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except MCPConnectionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"server": name, "uri": uri, "content": content}


@app.get("/api/models")
def list_models():
    """列出前端可选的真实模型。

    Ollama 模式：代理 Ollama /api/tags，只保留带 tools 能力的模型
    （Agent 主循环依赖工具调用，纯 embedding / 无 tools 的模型跑不了 harness）。
    云端模式：返回 .env 配置的那个模型。
    """
    try:
        return _MODEL.list_models()
    except ModelSettingsError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/sessions")
def list_sessions():
    """列出会话：只读会话头（不解析日志，日志坏了也能列）。"""
    return {"sessions": _SESSIONS.list(), "dir": str(_SESSIONS.root)}


@app.post("/api/sessions")
def create_session(req: SessionCreateRequest):
    try:
        header = _SESSIONS.create(req.title, cwd=req.cwd or os.getenv("PLEXUS_WORKSPACE"),
                                  session_id=req.id)
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"session": header}


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str):
    try:
        _COORDINATOR.flush(session_id)      # 读之前先把待写事件落盘，读到的才是最新
        return _SESSIONS.load(session_id)
    except SessionNotFound:
        raise HTTPException(status_code=404, detail=f"会话不存在：{session_id}") from None
    except SessionLogCorruption as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/sessions/{session_id}/turns")
def get_session_turns(session_id: str):
    """把会话投影成 turn 列表（显式建模：状态/步数/工具调用次数/耗时/用量）。"""
    try:
        _COORDINATOR.flush(session_id)
        return {"turns": _SESSIONS.turns(session_id)}
    except SessionNotFound:
        raise HTTPException(status_code=404, detail=f"会话不存在：{session_id}") from None
    except SessionLogCorruption as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/sessions/{session_id}/events")
def append_events(session_id: str, req: AppendEventsRequest):
    try:
        _COORDINATOR.enqueue(session_id, req.events)
        _COORDINATOR.flush(session_id)      # 这个接口的契约：返回时已落盘
        return {"session": _SESSIONS.header(session_id)}
    except SessionNotFound:
        raise HTTPException(status_code=404, detail=f"会话不存在：{session_id}") from None
    except (SessionLogCorruption, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.patch("/api/sessions/{session_id}")
def rename_session(session_id: str, req: SessionRenameRequest):
    try:
        return {"session": _SESSIONS.rename(session_id, req.title)}
    except SessionNotFound:
        raise HTTPException(status_code=404, detail=f"会话不存在：{session_id}") from None


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str):
    try:
        _COORDINATOR.discard(session_id)     # 别让后台把它又写回来
        _SESSIONS.delete(session_id)
    except SessionNotFound:
        raise HTTPException(status_code=404, detail=f"会话不存在：{session_id}") from None
    return {"ok": True}


@app.get("/api/approvals")
def list_approvals(session_id: Optional[str] = None):
    """列出待人工审批的动作；传 ?session_id= 时只看该会话的。"""
    return {"approvals": [
        {
            "id": a.id,
            "question": a.question,
            "tool": a.tool,
            "args": a.args,
            "options": a.options,
            "session_id": a.session_id,
            "status": a.status,
            "created_at": a.created_at,
        }
        for a in _HITL.pending(session_id)
    ]}


@app.get("/api/approvals/history")
def approval_history(session_id: Optional[str] = None, limit: int = 50):
    """审批历史（含已决定 / 进程重启时被标记为 interrupted 的记录）。"""
    limit = max(0, min(int(limit), 500))
    return {"approvals": [
        {
            "id": a.id,
            "question": a.question,
            "tool": a.tool,
            "args": a.args,
            "options": a.options,
            "session_id": a.session_id,
            "status": a.status,
            "decision": a.decision,
            "created_at": a.created_at,
            "decided_at": a.decided_at,
        }
        for a in _HITL.history(session_id=session_id, limit=limit)
    ]}


@app.post("/api/approvals/{approval_id}")
def decide_approval(approval_id: str, req: ApprovalDecisionRequest):
    """给出审批决定（allowed / denied）。决定后工具侧 await 立刻唤醒。"""
    approval = _HITL.get(approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail=f"审批不存在：{approval_id}")
    decision = (req.decision or "").strip().lower()
    if decision not in approval.options:
        raise HTTPException(
            status_code=400,
            detail=f"非法决定 {decision!r}，可选 {approval.options}",
        )
    if approval.status == "pending":
        _HITL.decide(approval_id, decision)
    # 重复提交按幂等处理：以第一次决定为准
    return {"ok": True, "id": approval_id, "decision": approval.decision}


async def _run_subagent_once(
    prompt: str,
    *,
    model_name: str,
    workspace: str,
    perm_level,
    perm_label: str,
    context: str = "",
    max_steps: int = 40,
) -> str:
    """用与 /api/run 相同的图/工具栈跑一个一次性子任务，返回最终文本。

    子 Agent 不共享父会话的 checkpoint，也不接 token 流（避免把子任务的
    中间 token 混进父会话的 SSE），只把最终结论回传给 Delegator。
    """
    from plexus.tools.builtin import builtin_tools
    from plexus.harness.graph import create_harness, HarnessLoop
    from plexus.model.provider import LangChainModel
    from plexus.harness.prompt import render_system_prompt

    llm = build_llm(model_name)
    model = LangChainModel(llm)
    _RUNTIME.refresh_tool_permissions()
    all_tools = builtin_tools(workspace, permission=perm_level) + _RUNTIME.dynamic_tools()
    all_tools.append(_RUNTIME.load_skill_tool())
    tools = _filter_tools_by_perm(all_tools, perm_level)
    system_prompt = render_system_prompt(
        model_name=model_name,
        perm_name=perm_label,
        tool_names=[t.name for t in tools],
        skill_catalog=_RUNTIME.skill_catalog([t.name for t in tools]),
        cwd=workspace,
    )
    graph = create_harness(
        model, tools, max_steps=max_steps,
        system_prompt=system_prompt,
        session_id=f"delegate-{uuid.uuid4().hex[:8]}",
        permission=perm_label,
    )
    loop = HarnessLoop(graph, max_steps=max_steps)
    sub_prompt = prompt if not context else f"{prompt}\n\n（父任务上下文：{context}）"
    chunks: List[str] = []
    async for ev in loop.run(sub_prompt, thread_id=f"delegate-{uuid.uuid4().hex[:8]}"):
        payload = ev.payload or {}
        if ev.kind == "assistant":
            chunks.append(str(payload.get("text") or ""))
        elif ev.kind == "error":
            raise RuntimeError(str(payload.get("text") or "子任务失败"))
    return "".join(chunks).strip()


def _make_delegate_tool(
    *, model_name: str, workspace: str, perm_level, perm_label: str,
):
    """把 Delegator 包装成模型可调用的工具（只在 FULL_ACCESS 下绑定）。"""
    from langchain_core.tools import StructuredTool
    from plexus.delegation import Delegator

    async def _delegate(task: str, parts: Optional[List[str]] = None) -> str:
        async def runner(description: str, context: str) -> str:
            return await _run_subagent_once(
                description,
                model_name=model_name,
                workspace=workspace,
                perm_level=perm_level,
                perm_label=perm_label,
                context=context,
            )

        delegator = Delegator(
            runner,
            max_subtasks=int(os.getenv("PLEXUS_MAX_SUBTASKS", "4")),
        )
        subtasks = await delegator.run(task, parts or [], parallel=False)
        _RUNTIME.agent_log.log(
            "delegate",
            {"task": task[:200], "subtasks": len(subtasks)},
            0,
        )
        return delegator.aggregate(subtasks)

    return StructuredTool.from_function(
        coroutine=_delegate,
        name="delegate_task",
        description=(
            "把大任务拆成多个子任务，交给子 Agent 分别执行后汇总。"
            "parts 为空时整体交给一个子 Agent。"
        ),
    )


class DelegateRequest(BaseModel):
    task: str
    parts: List[str] = []
    model: Optional[str] = None
    perm: Optional[str] = None
    cwd: Optional[str] = None
    parallel: bool = False
    max_subtasks: int = 4


def _delegate_context(req: DelegateRequest):
    """解析 delegate 请求，返回 (task, model_name, runner, max_subtasks)。"""
    task = req.task.strip()
    if not task:
        raise HTTPException(status_code=400, detail="task 不能为空")
    model_name = (req.model or "").strip() or os.getenv("PLEXUS_MODEL", "deepseek-chat")
    workspace = (req.cwd or "").strip() or os.getenv("PLEXUS_WORKSPACE", ".")
    from plexus.security.permissions import (
        permission_label,
        permission_level_from_label,
    )

    perm_level = permission_level_from_label(req.perm)
    perm_label = permission_label(perm_level)
    max_subtasks = max(1, min(int(req.max_subtasks), 8))

    async def runner(description: str, context: str) -> str:
        return await _run_subagent_once(
            description,
            model_name=model_name,
            workspace=workspace,
            perm_level=perm_level,
            perm_label=perm_label,
            context=context,
        )

    return task, model_name, runner, max_subtasks


@app.post("/api/delegate")
async def delegate(req: DelegateRequest):
    """显式调用 Delegator：把任务拆成子任务，各跑一个子 Agent 后汇总。"""
    task, model_name, runner, max_subtasks = _delegate_context(req)

    from plexus.delegation import Delegator

    delegator = Delegator(runner, max_subtasks=max_subtasks)
    subtasks = await delegator.run(
        task, req.parts or [task], parallel=req.parallel,
    )
    result = delegator.aggregate(subtasks)
    _RUNTIME.agent_log.log(
        "delegate",
        {"task": task[:200], "subtasks": len(subtasks), "parallel": req.parallel},
        0,
    )
    return {
        "task": task,
        "model": model_name,
        "subtasks": [
            {"id": st.id, "description": st.description,
             "status": st.status, "result": st.result}
            for st in subtasks
        ],
        "result": result,
    }


@app.post("/api/delegate/stream")
async def delegate_stream(req: DelegateRequest):
    """流式版 delegate：每个子任务开始/完成/失败都实时推 SSE。

    事件格式（data: {...}\\n\\n）：
      {"kind":"subtask_start","id","description"}
      {"kind":"subtask_done","id","description","status","result"}
      {"kind":"subtask_failed","id","description","status","result"}
      {"kind":"end","result","subtasks":[...]}
      {"kind":"error","message"}
    """
    task, model_name, runner, max_subtasks = _delegate_context(req)
    from plexus.delegation import Delegator

    queue: asyncio.Queue = asyncio.Queue()

    def on_event(kind: str, st) -> None:
        queue.put_nowait({
            "kind": kind,
            "id": st.id,
            "description": st.description,
            "status": st.status,
            "result": st.result,
        })

    delegator = Delegator(runner, max_subtasks=max_subtasks, on_event=on_event)

    async def run_all() -> None:
        try:
            subtasks = await delegator.run(
                task, req.parts or [task], parallel=req.parallel,
            )
            queue.put_nowait({
                "kind": "end",
                "result": delegator.aggregate(subtasks),
                "subtasks": [
                    {"id": st.id, "description": st.description,
                     "status": st.status, "result": st.result}
                    for st in subtasks
                ],
            })
        except Exception as exc:  # noqa: BLE001
            queue.put_nowait({"kind": "error", "message": str(exc)})
        finally:
            queue.put_nowait(None)

    async def event_gen():
        bg = asyncio.create_task(run_all())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield _sse(item)
        finally:
            if not bg.done():
                bg.cancel()
        _RUNTIME.agent_log.log(
            "delegate",
            {"task": task[:200], "parallel": req.parallel, "stream": True},
            0,
        )

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@app.post("/api/run")
async def run(req: RunRequest):
    # .env 里刚换的 key 在这里热加载：不用重启后端，也不用再去设置页点一次保存
    _reload_env_key_if_changed()
    # 没配 key：不跑假数据，直接返回明确错误事件
    if not _has_api_key():
        async def no_key():
            yield _sse({
                "kind": "end",
                "text": "未配置 API key：请在 backend/.env 填 DEEPSEEK_API_KEY（保存后自动生效，无需重启）",
                "step": 1,
            })
        return StreamingResponse(no_key(), media_type="text/event-stream")

    # 前端下拉框选的模型优先；没传（旧版前端）时用 .env 的 PLEXUS_MODEL
    resolved_model = (req.model or "").strip() or os.getenv("PLEXUS_MODEL", "deepseek-chat")
    session_id = req.thread_id or "default"

    # 会话级并发锁：同一会话同时只能有一个 /api/run 在跑。
    # 拿不到锁说明该会话已有一轮在运行，立刻返回 session_busy 事件，
    # 避免两个请求抢同一 checkpoint 互相覆盖。
    run_lock = await _RUN_LOCKS.acquire(session_id)
    if run_lock is None:
        async def busy():
            yield _sse({
                "kind": "error",
                "text": f"该会话正在运行中（{session_id}），请等当前这一轮结束再发送。",
                "step": 0,
                "code": "session_busy",
            })
        return StreamingResponse(busy(), media_type="text/event-stream")

    # 会话准备（建工具 / 建图 / 写 user 事件）全部在持锁区间内完成：
    # 任何异常都要先释放锁再抛出，否则这个会话会永远卡在"忙"上。
    try:
        llm = build_llm(resolved_model)

        # 关键：挂上真实工具，让模型能读写文件、跑命令
        from plexus.tools.builtin import builtin_tools
        from plexus.context import make_recall_tool
        from plexus.harness.graph import create_harness, HarnessLoop
        from plexus.model.provider import LangChainModel

        model = LangChainModel(llm)   # 包一层：把 BaseChatModel 适配成 ModelProvider
        # 工作目录：优先用会话选的 cwd，否则用 .env 里的 PLEXUS_WORKSPACE
        workspace = (req.cwd or "").strip() or os.getenv("PLEXUS_WORKSPACE", ".")
        # 附件：只接受允许根目录内、真实存在的文件；图片/文本在调模型前按需展开
        from plexus.model.attachments import validate_attachments
        attachments = validate_attachments(req.attachments, workspace)
        if attachments:
            print(f"   附件: {[a['name'] for a in attachments]}")
        # 前端权限下拉真实生效：超出级别的工具直接不绑定，模型想调也调不了
        from plexus.security.permissions import (
            permission_label,
            permission_level_from_label,
        )

        perm_level = permission_level_from_label(req.perm)
        perm_label = permission_label(perm_level)
        # 权限级别 -> 沙箱模式：read_only/workspace_write/full_access 三档一一对应
        all_tools = builtin_tools(workspace, permission=perm_level)
        # MCP / 插件动态工具：连接中的 server 工具一起参与本轮
        _RUNTIME.refresh_tool_permissions()
        all_tools.extend(_RUNTIME.dynamic_tools())
        all_tools.append(make_recall_tool(_CONTEXT_STORAGE, session_id))
        # 子 Agent 委派：登记为 FULL_ACCESS 工具，低权限下会被过滤掉
        all_tools.append(_make_delegate_tool(
            model_name=resolved_model, workspace=workspace,
            perm_level=perm_level, perm_label=perm_label,
        ))
        # 技能消费方：模型先看目录，再用 load_skill 按需加载正文
        all_tools.append(_RUNTIME.load_skill_tool())
        tools = _filter_tools_by_perm(all_tools, perm_level)
        enabled_skills = _RUNTIME.sync_skills([t.name for t in tools])
        print(f"   工作目录: {workspace}")
        print(f"   权限: {perm_label} | 工具: {[t.name for t in tools]}")
        print(f"   能力包: {[s.name for s in enabled_skills]}")
        # 加内存 checkpointer：同一会话有多轮对话记忆
        checkpointer = _CHECKPOINTER
        # 单轮步数上限只是"防失控"的保险丝，不是正常工作限制（DSH 本身没有这个上限，
        # 它的循环只在模型不再调用工具、或用户点停止时结束）。默认给得足够大，
        # 真被触发时会明确告诉前端为什么停。
        max_steps = int(os.getenv("PLEXUS_MAX_STEPS", "200"))
        # 把实际使用的模型名写进系统提示词：小模型对"我是谁"的回答只看这段，不看权重
        from plexus.harness.prompt import render_system_prompt
        from plexus.tools.executor import ToolExecutor
        graph = create_harness(
            model, tools, max_steps=max_steps, checkpointer=checkpointer,
            system_prompt=render_system_prompt(
                model_name=resolved_model, perm_name=perm_label,
                tool_names=[t.name for t in tools],
                skill_catalog=_RUNTIME.skill_consumer.render_catalog(),
                cwd=workspace,
            ),
            hitl=_HITL, session_id=session_id,
            context_storage=_CONTEXT_STORAGE,
            # 权限文案透传给 tools/pre-execute 策略层，便于按权限差异化决策
            permission=perm_label,
            # 工具执行水线：每次调用把耗时/重试/超时落到结构化事件日志，便于排障与计费分析
            tool_executor=ToolExecutor(
                on_metric=lambda m: _RUNTIME.agent_log.log("tool_metric", m),
            ),
        )
        # 模型流式 token 队列：节点执行期间 token 持续入队，HarnessLoop 边等图状态边推 SSE。
        # PLEXUS_STREAM=0 时 LangChainModel.chat 会忽略 token_sink，退回非流式。
        token_queue: asyncio.Queue = asyncio.Queue()
        model.token_sink = token_queue.put
        loop = HarnessLoop(graph, max_steps=max_steps, token_queue=token_queue)

        # 会话日志：没有就建（懒物化）；有日志但没有 checkpoint 时，用日志回灌历史。
        history: List[Any] = []
        if not _SESSIONS.exists(session_id):
            _SESSIONS.create(req.input[:24].strip() or "未命名会话",
                             cwd=workspace, session_id=session_id)
        else:
            # 首次跑 / 换机器 / checkpoint 库被清时，LangGraph 里没有历史；
            # 这时从会话日志回灌，保证"刷新页面/重启后端后接着聊"不会失忆。
            try:
                checkpoint_state = await _CHECKPOINTER.aget_tuple(
                    {"configurable": {"thread_id": session_id}}
                )
            except Exception:  # noqa: BLE001 - 读 checkpoint 失败就退回日志
                checkpoint_state = None
            if checkpoint_state is None:
                history = _history_from_session_log(session_id)
        user_event = {"kind": "user", "text": req.input, "time": _now_ms()}
        if attachments:
            # 只落路径元数据，不落 base64；刷新/重启后可据此重新展开图片
            user_event["attachments"] = attachments
        _COORDINATOR.enqueue(session_id, [user_event])
        _COORDINATOR.flush(session_id)
    except SessionLogCorruption as exc:
        async def corrupt():
            yield _sse({"kind": "error",
                        "text": f"这个会话的日志已损坏，无法继续追加：{exc}。请在左侧新建一个会话。",
                        "step": 0})
        return LockedStreamingResponse(
            corrupt(), session_id=session_id, run_lock=run_lock,
            media_type="text/event-stream")
    except Exception:
        # 建工具/建图等准备阶段出错：先释放锁再抛出，交给 FastAPI 返回 500
        _RUN_LOCKS.release(session_id, run_lock)
        raise

    async def event_stream():
        # 事件既推前端，也交给写协调器落盘：由固定窗口（默认 200ms）批量写，
        # turn 结束时 flush 做屏障 —— 对齐 DSH 的有界批量写。
        def record(kind: str, **fields: Any) -> Dict[str, Any]:
            # 时间戳在事件产生的那一刻盖：写盘是批量的，用落盘时间会让整批共享同一个 ms，
            # 轨迹里的耗时就没意义了。
            return {"kind": kind, "time": _now_ms(), **fields}

        last_kind = ""
        last_step = 0
        tracer = Tracer()
        _RUNTIME.agent_log.log(
            "turn_start",
            {
                "session": session_id,
                "model": resolved_model,
                "input": req.input[:200],
                "attachments": [a.get("name") for a in attachments],
            },
            0,
        )
        _RUNTIME.kernel.emit(
            "turn:start",
            {"session": session_id, "model": resolved_model},
            source="server",
        )
        # 根 span 覆盖整个 turn：Tracer.export() 的 total_ms 由它算出来，
        # 否则只有事件没有 span，total_ms 永远是 0。
        turn_span = tracer.start_span("turn", session=session_id, model=resolved_model)

        def flush() -> None:
            _COORDINATOR.flush(session_id)

        # 主循环可能停在 tools_node 里等人工审批（没有新事件），
        # 所以生产者和 SSE 消费者分开：后台 task 消费 loop.run，主协程边发事件边轮询审批。
        queue: asyncio.Queue = asyncio.Queue()

        async def produce() -> None:
            try:
                async for ev in loop.run(
                    req.input, thread_id=session_id, history=history,
                    attachments=attachments,
                ):
                    await queue.put(("event", ev))
            except Exception as exc:  # noqa: BLE001
                await queue.put(("error", exc))
            finally:
                await queue.put(("done", None))

        producer = asyncio.create_task(produce())
        announced: set[str] = set()

        def process(ev: Any) -> Optional[str]:
            """把一个 AgentEvent 落日志并转成 SSE 文本；没有可发的内容就返回 None。"""
            nonlocal last_kind, last_step
            kind = ev.kind
            payload = ev.payload or {}
            last_kind = kind
            last_step = ev.step
            tracer.add_event(kind, {
                "text": str(payload.get("text") or payload.get("content") or "")[:300],
                "step": ev.step,
            })
            if kind == "thinking":
                text = payload.get("text", "")
                _RUNTIME.agent_log.log("thinking", {"text": str(text)[:500]}, ev.step)
                _COORDINATOR.enqueue(session_id, [record(kind, text=text, step=ev.step)])
                return _sse({"kind": "thinking", "text": text, "step": ev.step})
            if kind == "assistant":
                text = payload.get("text", "")
                _COORDINATOR.enqueue(session_id, [record(kind, text=text, step=ev.step)])
                return _sse({"kind": "assistant", "text": text, "step": ev.step})
            if kind == "tool_call":
                text = f"调用 {payload.get('name')}"
                detail = str(payload.get("args"))
                _RUNTIME.agent_log.log(
                    "tool_call",
                    {"name": payload.get("name"), "args": detail[:500]},
                    ev.step,
                )
                _COORDINATOR.enqueue(session_id, [record(
                    kind, text=text, detail=detail, step=ev.step,
                    call_id=str(payload.get("call_id") or ""),
                    name=str(payload.get("name") or ""),
                )])
                return _sse({"kind": "tool_call", "text": text, "detail": detail, "step": ev.step})
            if kind == "tool_result":
                # text 是前端展示用的短预览；content 是模型可见的完整内容（会话事实）。
                # DSH 明确区分两者：tools/result 是运行时通知（可截断），
                # tool/result 是会话事实（保存模型可见 content，回放要一字不差）。
                full = str(payload.get("content") or "")
                text = full[:300]
                _RUNTIME.agent_log.log(
                    "tool_result", {"content": full[:500]}, ev.step,
                )
                _COORDINATOR.enqueue(session_id, [record(
                    kind, text=text, step=ev.step, content=full,
                    call_id=str(payload.get("call_id") or ""),
                    status=str(payload.get("status") or ""),
                )])
                return _sse({"kind": "tool_result", "text": text, "step": ev.step})
            if kind == "end":
                # 最终回复已经通过 assistant 事件逐段推完了，这里只发结束信号，不重复整段文本。
                # 但"被强制收尾"（步数用尽）要带上说明，否则前端只看到它自己停了。
                status = str(payload.get("status") or "final")
                notice = ""
                if status == "max_steps":
                    # 说明用固定措辞（不要把模型的叙述当成"说明"塞进这一行），
                    # 兜底文案（含最后一次工具调用）附在后面帮用户判断怎么继续
                    notice = f"已达单轮步数保险丝（{max_steps}），本轮强制收尾"
                    text = str(payload.get("text") or "")
                    if payload.get("fallback") and text:
                        # 兜底文案里"最后一次工具调用"这段是用户最需要的信息，
                        # 其余（原因）上面已经说了，别再重复一遍
                        tail = text[text.find("最后一次工具调用"):] if "最后一次工具调用" in text else text
                        notice += "；" + tail.strip("（）")
                    notice = notice.rstrip("；")
                elif payload.get("fallback"):
                    # 模型没给文字结论时的兜底文案必须显示，否则前端看到整轮空白
                    notice = str(payload.get("text") or "")
                usage = dict(payload.get("usage") or {})
                _RUNTIME.agent_log.log(
                    "end",
                    {"status": status, "detail": notice[:500], "usage": usage},
                    ev.step,
                )
                _RUNTIME.kernel.emit(
                    "turn:end",
                    {"session": session_id, "status": status, "usage": usage},
                    source="server",
                )
                _COORDINATOR.enqueue(session_id, [
                    record("end", text="", detail=notice or None,
                           step=ev.step, usage=usage or None)
                ])
                turn_span.meta["status"] = status
                flush()
                return _sse({"kind": "end", "text": "", "detail": notice,
                             "step": ev.step, "usage": usage})
            return None

        try:
            done = False
            while not done:
                # 1) 先把已经产生的事件全部发出去
                while not queue.empty():
                    tag, item = queue.get_nowait()
                    if tag == "done":
                        done = True
                        break
                    if tag == "error":
                        raise item
                    out = process(item)
                    if out:
                        yield out
                if done:
                    break

                # 2) 再报新出现的待审批项（工具侧此时正阻塞在 hitl.wait 上）
                for approval in _HITL.pending(session_id):
                    if approval.id in announced:
                        continue
                    announced.add(approval.id)
                    detail = json.dumps(approval.args, ensure_ascii=False)
                    tracer.add_event("approval_request", {
                        "approval_id": approval.id, "tool": approval.tool,
                    })
                    yield _sse({
                        "kind": "approval_request",
                        "text": approval.question,
                        "detail": detail,
                        "approval_id": approval.id,
                        "step": last_step,
                    })

                if producer.done() and queue.empty():
                    break
                await asyncio.sleep(0.05)
        except Exception as exc:  # noqa: BLE001
            message = _classify_error(exc)
            _RUNTIME.agent_log.log("error", {"message": message[:500]}, 0)
            _RUNTIME.kernel.emit(
                "turn:error", {"session": session_id, "message": message}, source="server",
            )
            turn_span.meta["status"] = "error"
            tracer.add_event("error", {"message": message})
            _COORDINATOR.enqueue(session_id, [record("error", text=message, step=0)])
            flush()
            last_kind = "error"
            yield _sse({"kind": "error", "text": message, "step": 0})
        finally:
            # 客户端断开 / 本轮异常：停掉后台消费，并把还没决定的审批按拒绝收掉，
            # 否则工具侧会一直挂着，会话也永远不结束。
            if not producer.done():
                producer.cancel()
            try:
                await producer
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            for approval in _HITL.pending(session_id):
                _HITL.cancel(approval.id)
            _HITL.prune()

            # 兜底：这个 turn 在日志里必须是收尾的（DSH：崩在半途的 turn 关闭，不留半截）
            if last_kind != "end":
                try:
                    _COORDINATOR.enqueue(session_id, [record("end", text="", step=0)])
                except Exception:  # noqa: BLE001
                    pass
            try:
                flush()
            except Exception:  # noqa: BLE001
                # 收尾阶段落盘失败就不再往 SSE 里塞事件了（流已经结束），
                # 缓冲仍留在协调器里，下次新事件或显式 flush 会重试。
                pass

            # trace 落盘：一次运行一份 JSON，失败不影响主流程
            try:
                tracer.end_span(turn_span)
                trace_dir = Path(__file__).resolve().parents[2] / "data" / "traces"
                trace_dir.mkdir(parents=True, exist_ok=True)
                path = trace_dir / f"{session_id}-{int(time.time() * 1000)}.json"
                path.write_text(
                    json.dumps(tracer.export(), ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except Exception:  # noqa: BLE001
                pass

            # 会话锁释放放在最后：trace 落盘、日志收尾都做完，这一轮才算真正结束。
            # 客户端断开也走这里，保证不会把会话永久锁死。
            _RUN_LOCKS.release(session_id, run_lock)

    return LockedStreamingResponse(
        event_stream(), session_id=session_id, run_lock=run_lock,
        media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8001)