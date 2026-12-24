/**
 * api.ts —— Plexus 后端 API 客户端
 *
 * 设计：探测 FastAPI 后端（GET /api/health）。
 *  - 在线：真实调用 POST /api/run（SSE 流式返回真实大模型事件），
 *    并用 /api/sessions 系列接口读写**服务端会话日志**；
 *  - 离线：不回退假数据，直接提示需要启动后端；会话退化为浏览器本地存储。
 *
 * 会话接口对应后端的事件溯源存储（header.json + 只追加的 log.jsonl）：
 *   列出 GET /api/sessions · 读 GET /api/sessions/{id} · 建 POST /api/sessions
 *   追加 POST /api/sessions/{id}/events · 改名 PATCH · 删除 DELETE
 */

import type { ApprovalItem, Attachment, RunEvent, Settings } from './types';

let cachedHealth: boolean | null = null;
/** 后端是不是旧版本（旧版没有会话日志接口，耗时会算成 0） */
let cachedStale: boolean | null = null;
/** 后端是否要求鉴权（来自 /api/health 的 auth_required） */
let cachedAuthRequired: boolean | null = null;

/** 当前后端鉴权 token（由 setAuthToken 同步，避免每个接口都传一遍 settings） */
let authToken = '';

/** 设置/清除后端鉴权 token；app 启动与保存设置时调用 */
export function setAuthToken(token?: string): void {
  authToken = (token || '').trim();
}

/** 后端要求鉴权时给请求补上 Authorization 头；没配 token 就原样返回。 */
export function withAuth(init: RequestInit = {}): RequestInit {
  if (!authToken) return init;
  const headers = new Headers(init.headers);
  headers.set('Authorization', `Bearer ${authToken}`);
  return { ...init, headers };
}

/** 后端是否要求鉴权（探测过一次后缓存） */
export function isAuthRequired(): boolean {
  return cachedAuthRequired === true;
}

/** 探测后端是否在线（带缓存）。顺带识别旧版本：健康检查里没有 sessions 字段就是旧的。 */
export async function isBackendUp(settings: Settings): Promise<boolean> {
  if (cachedHealth !== null) return cachedHealth;
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 1500);
    const res = await fetch(`${settings.apiBase}/api/health`, { signal: ctrl.signal });
    clearTimeout(timer);
    cachedHealth = res.ok;
    if (res.ok) {
      const body = (await res.json().catch(() => null)) as
        { sessions?: unknown; auth_required?: unknown } | null;
      cachedStale = body !== null && body.sessions === undefined;
      cachedAuthRequired = body?.auth_required === true;
    }
  } catch {
    cachedHealth = false;
    cachedStale = null;
    cachedAuthRequired = null;
  }
  return cachedHealth;
}

/** 后端是旧版本？（需要重启 backend 才能用上会话日志/准确耗时） */
export function isBackendStale(): boolean {
  return cachedStale === true;
}

export function resetHealth(): void {
  cachedHealth = null;
  cachedStale = null;
  cachedAuthRequired = null;
}

/**
 * 执行一次构建，产出流式 RunEvent（真实后端）。
 * 后端不在线时不跑假数据，直接给出连接错误事件。
 */
export async function* runBuild(
  input: string,
  model: string,
  settings: Settings,
  threadId: string,
  signal?: AbortSignal,
  perm?: string,
  reasoningEffort?: string,
  cwd?: string,
  attachments?: Attachment[],
): AsyncGenerator<RunEvent> {
  const up = await isBackendUp(settings);
  if (!up) {
    yield {
      kind: 'end',
      text: `未连接到后端（${settings.apiBase}）。请先启动 FastAPI 后端并在 backend/.env 配置 API key。`,
      step: 1,
    };
    return;
  }
  yield* runRemote(
    input, model, settings.apiBase, threadId, signal, perm,
    reasoningEffort, cwd, attachments,
  );
}

/** 拉取后端真实可用模型（Ollama 列出带 tools 能力的；云端返回 .env 配置的） */
export async function fetchModels(
  settings: Settings,
): Promise<{ models: string[]; default: string }> {
  const res = await fetch(`${settings.apiBase}/api/models`, withAuth());
  if (!res.ok) throw new Error(`后端返回 ${res.status}`);
  const body = (await res.json()) as { models?: string[]; default?: string };
  return { models: body.models ?? [], default: body.default ?? '' };
}

/** 模型接入配置（后端 model_config.json；api_key 以掩码形式回传） */
export interface ModelConfig {
  provider: 'ollama' | 'openai' | 'anthropic';
  ollama_base_url: string;
  ollama_model: string;
  openai_base_url: string;
  openai_api_key_masked: string;
  openai_models: string[];
  anthropic_base_url: string;
  anthropic_api_key_masked: string;
  anthropic_models: string[];
}

export async function fetchModelConfig(settings: Settings): Promise<ModelConfig> {
  const res = await fetch(`${settings.apiBase}/api/model-config`, withAuth());
  if (!res.ok) throw new Error(`后端返回 ${res.status}`);
  return (await res.json()) as ModelConfig;
}

export async function saveModelConfig(
  settings: Settings,
  cfg: {
    provider: 'ollama' | 'openai' | 'anthropic';
    ollama_base_url?: string;
    ollama_model?: string;
    openai_base_url?: string;
    openai_api_key?: string;
    openai_models?: string[];
    anthropic_base_url?: string;
    anthropic_api_key?: string;
    anthropic_models?: string[];
  },
): Promise<void> {
  const res = await fetch(`${settings.apiBase}/api/model-config`, withAuth({
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(cfg),
  }));
  if (!res.ok) throw new Error(`后端返回 ${res.status}`);
}

/** 用表单里刚填、可能还没保存的凭据，探测远端可用模型列表 */
export async function probeRemoteModels(
  settings: Settings,
  cfg: {
    provider: 'ollama' | 'openai' | 'anthropic';
    ollama_base_url?: string;
    openai_base_url?: string;
    openai_api_key?: string;
    anthropic_base_url?: string;
    anthropic_api_key?: string;
  },
): Promise<{ models: string[]; source: string }> {
  const res = await fetch(`${settings.apiBase}/api/model-config/probe-models`, withAuth({
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(cfg),
  }));
  if (!res.ok) {
    const detail = await res.text().catch(() => '');
    throw new Error(detail || `后端返回 ${res.status}`);
  }
  return (await res.json()) as { models: string[]; source: string };
}

/** 模型模块在内核里的状态（GET /api/kernel/status 的子集） */
export interface ModelModuleStatus {
  provider: 'ollama' | 'openai' | 'anthropic';
  mode: 'ollama' | 'openai' | 'anthropic';
  model: string;
  models: string[];
  has_api_key: boolean;
  config_file?: string;
  started_at?: number | null;
}

export interface KernelStatus {
  kernel: {
    plugins: string[];
    started: string[];
    capabilities: string[];
  };
  model?: ModelModuleStatus;
  mcp?: {
    connected: number;
    tool_count: number;
    servers: MCPServerInfo[];
  };
  skills?: SkillInfo[];
}

export async function fetchKernelStatus(settings: Settings): Promise<KernelStatus> {
  return reqJson<KernelStatus>(`${settings.apiBase}/api/kernel/status`);
}

/** 运行时重启单个内核插件（模型模块热重载用） */
export async function restartKernelPlugin(
  settings: Settings,
  name: string,
): Promise<{ ok: boolean; name: string; started: string[] }> {
  return reqJson(`${settings.apiBase}/api/kernel/plugins/${encodeURIComponent(name)}/restart`, {
    method: 'POST',
  });
}

/** 调用 FastAPI SSE 端点，逐 chunk 解析事件 */
async function* runRemote(
  input: string,
  model: string,
  base: string,
  threadId: string,
  signal?: AbortSignal,
  perm?: string,
  reasoningEffort?: string,
  cwd?: string,
  attachments?: Attachment[],
): AsyncGenerator<RunEvent> {
  const res = await fetch(`${base}/api/run`, withAuth({
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      input, model, perm, thread_id: threadId,
      reasoning_effort: reasoningEffort ?? null,
      cwd: cwd ?? null,
      attachments: attachments?.length ? attachments : null,
    }),
    ...(signal ? { signal } : {}),   // 点"停止"直接中断请求，不用等下一个 token
  }));
  if (!res.ok || !res.body) {
    throw new Error(`后端返回 ${res.status}`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    // SSE 行格式：data: {json}\n\n
    const parts = buf.split('\n\n');
    buf = parts.pop() ?? '';
    for (const chunk of parts) {
      const line = chunk.replace(/^data:\s*/, '').trim();
      if (!line) continue;
      try {
        const ev = JSON.parse(line) as RunEvent;
        yield ev;
      } catch {
        /* 忽略非 JSON 心跳行 */
      }
    }
  }
}

// --------------------------------------------------------------------------- //
// 会话接口（服务端事件日志）
// --------------------------------------------------------------------------- //

/** 会话头（后端 header.json 的字段） */
export interface SessionHeader {
  id: string;
  title: string;
  createdAt: number;
  updatedAt: number;
  cwd?: string | null;
  nextSeq: number;
  eventCount: number;
}

/** 读一个会话的返回：头 + 事件日志（repaired 表示这次读取顺带做了崩溃修复） */
export interface SessionSnapshot {
  header: SessionHeader;
  events: RunEvent[];
  repaired: boolean;
}

async function reqJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, withAuth(init));
  if (!res.ok) {
    const detail = await res.text().catch(() => '');
    throw new Error(`后端返回 ${res.status}${detail ? `：${detail.slice(0, 160)}` : ''}`);
  }
  return (await res.json()) as T;
}

/** 列出会话（只读会话头） */
export async function listSessions(settings: Settings): Promise<SessionHeader[]> {
  const data = await reqJson<{ sessions: SessionHeader[] }>(`${settings.apiBase}/api/sessions`);
  return data.sessions ?? [];
}

/** 新建会话；传 id 时沿用客户端 id（离线会话迁移用，thread_id 不变） */
export async function createSession(settings: Settings, title: string, id?: string): Promise<SessionHeader> {
  const data = await reqJson<{ session: SessionHeader }>(`${settings.apiBase}/api/sessions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(id ? { title, id } : { title }),
  });
  return data.session;
}

/** 读一个会话（后端会顺带把崩在半途的 turn 补收尾） */
export async function loadSession(settings: Settings, id: string): Promise<SessionSnapshot> {
  return reqJson<SessionSnapshot>(`${settings.apiBase}/api/sessions/${encodeURIComponent(id)}`);
}

/** 追加事件（只追加；离线模式下不会调用） */
export async function appendSessionEvents(settings: Settings, id: string, events: RunEvent[]): Promise<void> {
  if (!events.length) return;
  await reqJson(`${settings.apiBase}/api/sessions/${encodeURIComponent(id)}/events`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ events }),
  });
}

/** 改名 */
export async function renameSession(settings: Settings, id: string, title: string): Promise<void> {
  await reqJson(`${settings.apiBase}/api/sessions/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  });
}

/** 删除 */
export async function deleteSession(settings: Settings, id: string): Promise<void> {
  await reqJson(`${settings.apiBase}/api/sessions/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

/**
 * 给出一次工具执行的审批决定。
 * 工具侧正阻塞等待这个结果：allowed 才真正执行，denied 直接把"用户拒绝"回传给模型。
 */
export async function decideApproval(
  settings: Settings,
  id: string,
  decision: 'allowed' | 'denied',
): Promise<void> {
  await reqJson(`${settings.apiBase}/api/approvals/${encodeURIComponent(id)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ decision }),
  });
}

/** 列出某个会话当前待审批项（刷新页面 / 切换会话后恢复队列用） */
export async function listApprovals(
  settings: Settings,
  sessionId?: string,
): Promise<ApprovalItem[]> {
  const q = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : '';
  const data = await reqJson<{ approvals: ApprovalItem[] }>(
    `${settings.apiBase}/api/approvals${q}`,
  );
  return data.approvals ?? [];
}

// --------------------------------------------------------------------------- //
// MCP：server 配置 / 连接 / 工具
// --------------------------------------------------------------------------- //

export type MCPTransport = 'stdio' | 'sse' | 'streamable_http';
export type MCPPermission = 'read_only' | 'workspace_write' | 'full_access';

export interface MCPToolInfo {
  name: string;
  description?: string;
  input_schema?: Record<string, unknown>;
}

export interface MCPResourceInfo {
  uri: string;
  name: string;
  description?: string;
  mime_type?: string | null;
  size?: number | null;
}

export interface MCPResourceTemplateInfo {
  uri_template: string;
  name: string;
  description?: string;
  mime_type?: string | null;
}

export interface MCPResourcesPayload {
  server: string;
  supported: boolean;
  error?: string;
  resources: MCPResourceInfo[];
  templates: MCPResourceTemplateInfo[];
}

export interface MCPServerInfo {
  name: string;
  transport: MCPTransport;
  enabled: boolean;
  permission: MCPPermission;
  /** ready / connecting / stopped / error */
  status: string;
  error?: string;
  command?: string;
  args?: string[];
  env?: Record<string, string>;
  cwd?: string | null;
  url?: string;
  headers?: Record<string, string>;
  timeout?: number;
  tools?: MCPToolInfo[];
  resources_supported?: boolean;
  resources_error?: string;
  resources?: MCPResourceInfo[];
  resource_templates?: MCPResourceTemplateInfo[];
}

export interface MCPSummary {
  config_file: string;
  servers: MCPServerInfo[];
  connected: number;
  tool_count: number;
  resource_count?: number;
}

export interface MCPServerInput {
  transport: MCPTransport;
  command?: string;
  args?: string[];
  env?: Record<string, string>;
  cwd?: string | null;
  url?: string;
  headers?: Record<string, string>;
  enabled?: boolean;
  permission?: MCPPermission;
  timeout?: number;
}

export async function fetchMCPServers(settings: Settings): Promise<MCPSummary> {
  return reqJson<MCPSummary>(`${settings.apiBase}/api/mcp/servers`);
}

export async function saveMCPServer(
  settings: Settings,
  name: string,
  input: MCPServerInput,
): Promise<{ ok: boolean; server: MCPServerInfo; tools: unknown[] }> {
  return reqJson(`${settings.apiBase}/api/mcp/servers/${encodeURIComponent(name)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });
}

export async function deleteMCPServer(settings: Settings, name: string): Promise<void> {
  await reqJson(`${settings.apiBase}/api/mcp/servers/${encodeURIComponent(name)}`, {
    method: 'DELETE',
  });
}

export async function connectMCPServer(
  settings: Settings,
  name: string,
): Promise<{ ok: boolean; server: MCPServerInfo }> {
  return reqJson(`${settings.apiBase}/api/mcp/servers/${encodeURIComponent(name)}/connect`, {
    method: 'POST',
  });
}

export async function disconnectMCPServer(
  settings: Settings,
  name: string,
): Promise<{ ok: boolean; server: MCPServerInfo }> {
  return reqJson(`${settings.apiBase}/api/mcp/servers/${encodeURIComponent(name)}/disconnect`, {
    method: 'POST',
  });
}

export async function reloadMCP(settings: Settings): Promise<MCPSummary> {
  return reqJson<MCPSummary>(`${settings.apiBase}/api/mcp/reload`, { method: 'POST' });
}

export async function fetchMCPResources(
  settings: Settings,
  name: string,
): Promise<MCPResourcesPayload> {
  return reqJson<MCPResourcesPayload>(
    `${settings.apiBase}/api/mcp/servers/${encodeURIComponent(name)}/resources`,
  );
}

export async function readMCPResource(
  settings: Settings,
  name: string,
  uri: string,
): Promise<{ server: string; uri: string; content: string }> {
  return reqJson(`${settings.apiBase}/api/mcp/servers/${encodeURIComponent(name)}/resources/read`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ uri }),
  });
}

// --------------------------------------------------------------------------- //
// 技能（Skills）：目录技能 + 内置能力包
// --------------------------------------------------------------------------- //

export interface SkillInfo {
  name: string;
  description: string;
  enabled: boolean;
  tools: string[];
  deps: string[];
  /** builtin / dir / remote */
  source: string;
  /** 来源优先级：高优先级同名技能覆盖低优先级 */
  priority: number;
  manual_disabled: boolean;
}

/** 技能来源（Provider）的运行状态 */
export interface SkillProviderInfo {
  id: string;
  priority: number;
  /** 目录来源的扫描路径 */
  path?: string;
  /** 远程来源的清单地址 */
  url?: string;
  /** 本轮发现失败的原因 */
  error?: string | null;
}

export interface SkillList {
  skills: SkillInfo[];
  dir?: string | null;
  providers?: SkillProviderInfo[];
}

export async function fetchSkills(settings: Settings): Promise<SkillList> {
  return reqJson<SkillList>(`${settings.apiBase}/api/skills`);
}

export async function reloadSkills(settings: Settings): Promise<SkillList & { loaded: string[] }> {
  return reqJson(`${settings.apiBase}/api/skills/reload`, { method: 'POST' });
}

export async function enableSkill(settings: Settings, name: string): Promise<SkillList> {
  return reqJson(`${settings.apiBase}/api/skills/${encodeURIComponent(name)}/enable`, {
    method: 'POST',
  });
}

export async function disableSkill(settings: Settings, name: string): Promise<SkillList> {
  return reqJson(`${settings.apiBase}/api/skills/${encodeURIComponent(name)}/disable`, {
    method: 'POST',
  });
}
