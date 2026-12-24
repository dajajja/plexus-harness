/** Plexus 前端共享类型与常量 */

/** 会话（左侧栏） */
export interface Session {
  id: string;
  title: string;
  active: boolean;
  /** 创建时间（ms） */
  at?: number;
  /** 只追加的事件日志（含用户消息） */
  events: RunEvent[];
}

/**
 * 事件类型：既包含模型侧事件，也包含用户消息（user）。
 * 会话按 DSH 的做法做事件溯源：日志里同时记 user/message 与模型侧事件，
 * 刷新后重放日志就能连"我问过什么"一起恢复。
 */
export type RunEventKind =
  | 'user' | 'thinking' | 'assistant' | 'tool_call' | 'tool_result' | 'end' | 'error'
  /** 工具执行前的审批请求：只在 SSE 里瞬时出现，不落会话日志 */
  | 'approval_request';

/** 模型返回的 token 用量（不同供应商字段名不同，前端做兼容） */
export interface TokenUsage {
  input_tokens?: number;
  output_tokens?: number;
  total_tokens?: number;
  prompt_tokens?: number;
  completion_tokens?: number;
}

/** 一次运行中的事件（user / thinking / tool_call / tool_result / end） */
export interface RunEvent {
  kind: RunEventKind;
  /** 事件产生时间（ms）。服务端写日志时会盖，前端本地事件也盖，轨迹的耗时靠它 */
  time?: number;
  /** 事件在会话日志里的序号（服务端日志才有） */
  seq?: number;
  text: string;
  detail?: string;      // 附加信息（如工具名、参数）
  step?: number;
  /** 审批请求对应的审批 id（kind=approval_request 时才有） */
  approval_id?: string;
  /** 本轮的 token 用量（end 事件才有） */
  usage?: TokenUsage;
  /** 用户消息附带的附件（user 事件才有；只含路径元数据，不含内容） */
  attachments?: Attachment[];
}

/** 上传后的附件元数据（后端 /api/upload 返回） */
export interface Attachment {
  path: string;
  name: string;
  size?: number;
  /** image / text / binary：前端据此显示图标，后端据此决定展开方式 */
  kind?: 'image' | 'text' | 'binary';
}

/** 后端 /api/approvals 返回的一条待审批 / 历史审批 */
export interface ApprovalItem {
  id: string;
  question: string;
  tool?: string;
  args?: Record<string, unknown>;
  options?: string[];
  session_id?: string;
  /** pending / decided / interrupted（历史接口才有） */
  status?: string;
  decision?: string;
  created_at?: number;
  decided_at?: number | null;
}

/** 一次构建记录（会话内可回看） */
export interface RunRecord {
  id: string;
  input: string;
  model: string;
  status: 'running' | 'done' | 'stopped' | 'error';
  events: RunEvent[];
  at: number;
}

/** 应用设置（localStorage 持久化） */
export interface Settings {
  apiBase: string;       // FastAPI 后端地址
  apiToken?: string;     // 后端鉴权 token（后端配了 PLEXUS_AUTH_TOKEN 时必填）
  defaultModel: string;
  defaultPerm: string;   // Read Only / Workspace Write / Full access
  theme: 'light' | 'dark';
  // 模型接入（真正生效在后端 model_config.json，这里只缓存表单状态）
  provider?: 'ollama' | 'openai' | 'anthropic';
  ollamaBaseUrl?: string;
  ollamaModel?: string;
  openaiBaseUrl?: string;
  openaiApiKey?: string;       // 掩码展示，明文只在后端
  openaiModels?: string[];     // 多个模型名，输入框旁下拉可切
  anthropicBaseUrl?: string;
  anthropicModels?: string[];
  // 桌宠（蜘蛛）：纯前端装饰，localStorage 持久化
  pet?: {
    enabled?: boolean;
    /** 蜘蛛身体基准尺寸（px），80–220 */
    size?: number;
  };
}

/** 命令菜单项（输入 `/` 触发） */
export interface CommandItem {
  name: string;          // 例如 plan
  label: string;         // 显示名
  desc: string;          // 说明
  icon: string;          // 图标名
}

/** 后端拉不到模型列表时的兜底（后端在线时以 /api/models 的真实模型为准） */
export const FALLBACK_MODELS = ['Plexus-Main', 'Plexus-V4 Flash', 'Plexus-Research Pro'] as const;

/** 后端返回的真实可用模型（app 启动时填充） */
let availableModels: string[] = [];

export function setAvailableModels(models: string[]): void {
  availableModels = models;
}

export function getModels(): string[] {
  return availableModels.length ? availableModels : [...FALLBACK_MODELS];
}

export const MODES = ['标准模式', '专家模式'] as const;

export const PERMS = ['Read Only', 'Workspace Write', 'Full access'] as const;

/** 推理等级（对齐 DeepSeek / OpenAI o 系列 reasoning_effort）：Low / Medium / High */
export const REASONING_LEVELS = ['Low', 'Medium', 'High'] as const;
export type ReasoningLevel = (typeof REASONING_LEVELS)[number];
export const DEFAULT_REASONING: ReasoningLevel = 'High';

export const DEFAULT_SETTINGS: Settings = {
  apiBase: 'http://localhost:8001',
  defaultModel: 'Plexus-Main',
  defaultPerm: 'Workspace Write',
  theme: 'light',
  provider: 'ollama',
  ollamaBaseUrl: 'http://localhost:11434',
  openaiBaseUrl: 'https://api.deepseek.com/v1',
  openaiModels: ['deepseek-chat'],
  anthropicBaseUrl: 'https://api.anthropic.com',
  anthropicModels: ['claude-sonnet-4-5'],
  pet: { enabled: true, size: 120 },
};
