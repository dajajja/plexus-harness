/**
 * store.ts —— 会话与记录的本地持久化
 *
 * 对齐 DeepSeek Harness 的会话持久化模型（packages/session/session-persistence）：
 *  - **持久化的单元就是事件日志本身**（event-sourced：the log is the single source of truth），
 *    不另存一份"消息列表"，避免两套真相漂移；
 *  - 日志**只追加**：已写下的历史不重写（所以刷新后"我问过什么 + 模型回了什么"顺序一致）；
 *  - 会话头（id / 昵称 / 创建时间）与日志分开放，列表只读头信息；
 *  - 下一次启动 = 读头 + **重放日志**重建视图（DSH 用 projection 缓存，这里直接重放 console）。
 *
 * 介质：DSH 用每会话一个 JSONL/SQLite；浏览器里用 localStorage 够用且不需要后端在线。
 * 要跨设备 / 多客户端共享，把这两个函数换成后端 `plexus.session.store.SessionStore` 即可
 * （P3 已经写好文件系统实现，api/app.py 目前没用它）。
 */

import type { RunEvent, RunRecord } from './types';

const LS_KEY = 'plexus.state.v1';

/** 落盘的会话：头信息 + 事件日志 */
export interface PersistedSession {
  id: string;
  title: string;
  /** 创建时间（ms），列表排序/显示用 */
  at?: number;
  /** 只追加的事件日志（含用户消息） */
  events: RunEvent[];
}

/** 落盘的整体状态 */
export interface PersistedState {
  /** 格式版本：将来结构变了可以据此迁移或丢弃 */
  version: 1;
  /** 上次选中的会话 */
  activeId: string | null;
  sessions: PersistedSession[];
  records: RunRecord[];
}

/**
 * 读取本地状态。数据损坏/版本不符时返回 null，让调用方走"全新开始"，
 * 不因为一条坏记录导致整页起不来。
 */
export function loadAppState(): PersistedState | null {
  try {
    const raw = localStorage.getItem(LS_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<PersistedState>;
    if (parsed?.version !== 1 || !Array.isArray(parsed.sessions)) return null;
    const sessions = parsed.sessions
      .filter((s): s is PersistedSession => !!s && typeof s.id === 'string' && typeof s.title === 'string' && Array.isArray(s.events))
      .map((s) => ({ ...s, events: s.events.filter((e) => !!e && typeof e.kind === 'string') }));
    return {
      version: 1,
      activeId: typeof parsed.activeId === 'string' ? parsed.activeId : null,
      sessions,
      records: Array.isArray(parsed.records) ? parsed.records : [],
    };
  } catch {
    return null;
  }
}

/**
 * 写回本地状态。
 * @returns 是否写入成功；配额满或存储被禁用时返回 false（调用方提示，但不打断当前会话）
 */
export function saveAppState(state: Omit<PersistedState, 'version'>): boolean {
  try {
    localStorage.setItem(LS_KEY, JSON.stringify({ version: 1, ...state }));
    return true;
  } catch {
    return false;
  }
}

/** 清空本地状态（「清空全部会话」之类入口用） */
export function clearAppState(): void {
  try {
    localStorage.removeItem(LS_KEY);
  } catch {
    /* 存储不可用时忽略 */
  }
}
