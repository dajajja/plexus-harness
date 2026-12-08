/**
 * stats.ts —— 底部状态栏的数据
 *
 * 对齐 DSH 的 StatsLine：按「轮次/步数 · 耗时 · 首 token · token 用量」分段，
 * **没有数据的组整组不显示**（不摆一排假的 0）。
 *
 * 数据全部从会话的事件日志现算：
 *   轮数 = 用户消息条数；步数 = 模型侧事件覆盖的「轮内 step」数
 *   LLM 耗时 = 各轮总跨度之和 − 工具耗时（模型侧净时间）
 *   工具耗时 = 每次 tool_call → tool_result 的时间差之和
 *   首 token = 最近一轮里第一条 thinking/assistant 与该轮用户消息的时间差
 *   用量：end 事件带 token 用量时显示 tok，没有（旧日志/供应商不返回）就退回字符数
 */
import type { RunEvent } from './types';

export interface SessionStats {
  turns: number;
  steps: number;
  /** 模型生成耗时合计（ms），无法计算为 null */
  llmMs: number | null;
  /** 工具执行耗时合计（ms），无法计算为 null */
  toolMs: number | null;
  /** 最近一轮的首 token 延迟（ms），无法计算为 null */
  firstTokenMs: number | null;
  inputChars: number;
  outputChars: number;
  /** 输入 token 总数；没有数据为 null */
  inputTokens: number | null;
  /** 输出 token 总数；没有数据为 null */
  outputTokens: number | null;
}

const MODEL_KINDS = new Set(['thinking', 'assistant']);

function timeOf(ev: RunEvent): number | null {
  return typeof ev.time === 'number' ? ev.time : null;
}

function tokenNum(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null;
}

/**
 * 从事件日志算出状态栏需要的数字。
 * @param events - 会话事件日志
 * @returns 各组的数值
 */
export function computeSessionStats(events: RunEvent[]): SessionStats {
  let turns = 0;
  let inputChars = 0;
  let outputChars = 0;
  // step 号只在"轮内"唯一（每轮都从 1 开始），所以按「轮:步」计数
  const steps = new Set<string>();
  let hasModelEvent = false;

  /** 有没有"模型侧且带时间戳"的事件：没有就谈不上耗时 */
  let hasModelTiming = false;
  // 每轮的时间跨度（用来推模型侧净耗时）
  const turnSpan = new Map<number, { first: number; last: number }>();
  let turnIndex = 0;   // 用户消息之前的事件算第 0 轮
  // 工具调用：callId/顺序配对
  let pendingToolAt: number | null = null;
  let toolMs = 0;
  let toolMeasured = false;

  // 最近一轮的用户消息时间与"首 token"
  let lastUserAt: number | null = null;
  let firstTokenAfterUser: number | null = null;
  let firstTokenMeasured = false;
  // token 用量：各轮 end 事件累加（同一轮里 usage 已经是各步之和）
  let inputTokens: number | null = null;
  let outputTokens: number | null = null;

  const markTurn = (at: number | null): void => {
    if (at === null) return;
    const span = turnSpan.get(turnIndex);
    if (span) span.last = at;
    else turnSpan.set(turnIndex, { first: at, last: at });
  };

  for (const ev of events) {
    const at = timeOf(ev);
    const step = ev.step ?? 0;
    switch (ev.kind) {
      case 'user':
        turns += 1;
        turnIndex += 1;
        inputChars += ev.text.length;
        lastUserAt = at;
        firstTokenAfterUser = null;
        firstTokenMeasured = false;
        break;
      case 'thinking':
      case 'assistant': {
        hasModelEvent = true;
        steps.add(`${turnIndex}:${step}`);
        if (ev.kind === 'assistant') outputChars += ev.text.length;
        if (at !== null) hasModelTiming = true;
        if (!firstTokenMeasured && at !== null && lastUserAt !== null) {
          firstTokenAfterUser = at - lastUserAt;
          firstTokenMeasured = true;
        }
        break;
      }
      case 'tool_call':
        steps.add(`${turnIndex}:${step}`);
        hasModelEvent = true;
        if (at !== null) hasModelTiming = true;
        pendingToolAt = at;
        break;
      case 'tool_result': {
        steps.add(`${turnIndex}:${step}`);
        hasModelEvent = true;
        if (at !== null) hasModelTiming = true;
        if (pendingToolAt !== null && at !== null) {
          toolMs += Math.max(0, at - pendingToolAt);
          toolMeasured = true;
        }
        pendingToolAt = null;
        break;
      }
      case 'end': {
        const usage = ev.usage;
        if (usage) {
          const inTok = tokenNum(usage.input_tokens ?? usage.prompt_tokens);
          const outTok = tokenNum(usage.output_tokens ?? usage.completion_tokens);
          if (inTok !== null) inputTokens = (inputTokens ?? 0) + inTok;
          if (outTok !== null) outputTokens = (outputTokens ?? 0) + outTok;
        }
        break;
      }
      default:
        break;
    }
    markTurn(at);
  }

  // 模型侧净耗时 = 各轮总跨度之和 − 工具耗时（用户消息之后到该轮结束的墙钟时间里，
  // 扣掉工具占用的部分，剩下的就是模型在生成）
  let spanTotal = 0;
  let spanMeasured = false;
  for (const span of turnSpan.values()) {
    if (span.last >= span.first) {
      spanTotal += span.last - span.first;
      spanMeasured = true;
    }
  }
  const measuredToolMs = toolMeasured ? toolMs : 0;
  const llmMs = spanMeasured && hasModelTiming ? Math.max(0, spanTotal - measuredToolMs) : null;

  return {
    turns: turns || (hasModelEvent ? 1 : 0),
    steps: steps.size,
    llmMs,
    toolMs: toolMeasured ? toolMs : null,
    firstTokenMs: firstTokenMeasured ? firstTokenAfterUser : null,
    inputChars,
    outputChars,
    inputTokens,
    outputTokens,
  };
}

/** 毫秒 → 人看的时长（不确定时给 —） */
export function formatDuration(ms: number | null): string {
  if (ms === null || !Number.isFinite(ms)) return '—';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`;
  const minutes = Math.floor(ms / 60_000);
  const seconds = Math.round((ms % 60_000) / 1000);
  return `${minutes}m${seconds}s`;
}

/**
 * 把统计渲染成状态栏的几段（没数据的段直接不出现）。
 * @param stats - computeSessionStats 的结果
 * @returns 每段的文案，按顺序显示
 */
export function formatStatsGroups(stats: SessionStats): string[] {
  const groups: string[] = [`${stats.turns} 轮 · ${stats.steps} 步`];
  const durations: string[] = [];
  if (stats.llmMs !== null) durations.push(`LLM ${formatDuration(stats.llmMs)}`);
  if (stats.toolMs !== null) durations.push(`工具 ${formatDuration(stats.toolMs)}`);
  if (durations.length) groups.push(durations.join(' · '));
  if (stats.firstTokenMs !== null) {
    groups.push(`首 token ${formatDuration(stats.firstTokenMs)}`);
  }
  if (stats.inputTokens !== null || stats.outputTokens !== null) {
    groups.push(`输入 ${stats.inputTokens ?? 0} tok · 输出 ${stats.outputTokens ?? 0} tok`);
  } else if (stats.inputChars > 0 || stats.outputChars > 0) {
    // 供应商没返回 usage（或旧日志）：如实写"字符"，不写 tok
    groups.push(`输入 ${stats.inputChars} 字 · 输出 ${stats.outputChars} 字`);
  }
  return groups;
}
