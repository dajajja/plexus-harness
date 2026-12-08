/**
 * trajectory.ts —— 轨迹视图（对齐 DeepSeek Harness 的 ui-trajectory）
 *
 * DSH 的轨迹是"把会话摊平成一张密集表"：每一行是
 *    #序号 | 类型标签 | 单行摘要 | 耗时
 * 按 turn（轮次）分组、可整组折叠，配一条工具栏（轮次/调用的展开收起 + 搜索）；
 * 关键设计是**工具调用与它的结果合成同一条记录**（result + 失败状态），
 * 而 assistant 的流式碎片合并成一条 Message（否则一行一个 chunk 没法看）。
 *
 * 这里按同一套规则把 Plexus 的事件日志（RunEvent[]）折成记录：
 *   user      → 用户（开启新一轮）
 *   thinking  → Think（同一 step 内合并）
 *   assistant → 回答（同一 step 内合并，耗时=首尾 chunk 的间隔）
 *   tool_call → 工具（与紧随其后的 tool_result 合成一条，耗时=两者时间差）
 *   error     → 错误（标红）
 *   end       → 不产生行，只作为该轮的收尾时间
 */
import { escapeHtml } from '../markdown';
import type { RunEvent } from '../types';

export type TrajectoryKind = 'user' | 'think' | 'message' | 'tool' | 'error';

/** 一条轨迹记录 */
export interface TrajectoryRecord {
  /** 1-based 序号，显示成 #N */
  index: number;
  kind: TrajectoryKind;
  /** 类型标签文字 */
  label: string;
  step: number;
  /** 折叠时的一行摘要 */
  text: string;
  /** 展开后的完整内容 */
  detail: string;
  /** 工具名（tool 行才有） */
  name?: string;
  /** 工具参数（tool 行才有） */
  args?: string;
  /** 工具结果（与调用合成同一条） */
  result?: string;
  isError: boolean;
  /** 自身耗时（ms），未知为 null。工具行=结果-调用；其它=到下一行的间隔 */
  timeMs: number | null;
  /** 文本字符数（回答/Think 行显示用） */
  chars: number;
  /** 是否被搜索命中（渲染时标记） */
  matched?: boolean;
}

/** 一轮（从一条用户消息到下一个 end） */
export interface TrajectoryTurn {
  /** 1-based 轮次 */
  turn: number;
  /** 该轮覆盖的模型步骤范围；-1 表示这轮还没有模型步骤 */
  stepFrom: number;
  stepTo: number;
  /** 该轮总耗时（ms） */
  timeMs: number | null;
  records: TrajectoryRecord[];
}

/** 类型标签与顺序（和 DSH 的 System/User/Context/Message/Tool 一一对应） */
const LABELS: Record<TrajectoryKind, string> = {
  user: '用户',
  think: 'Think',
  message: '回答',
  tool: '工具',
  error: '错误',
};

/** 取事件时间戳（服务端写日志时会带 time；离线记录没有，用 null 表示未知） */
function timeOf(ev: RunEvent & { time?: number }): number | null {
  return typeof ev.time === 'number' ? ev.time : null;
}

function seqOf(ev: RunEvent & { seq?: number }): number | null {
  return typeof ev.seq === 'number' ? ev.seq : null;
}

/** 一行摘要：压成单行 + 截断 */
function summarize(text: string, limit = 140): string {
  const flat = text.replace(/\s+/g, ' ').trim();
  return flat.length > limit ? flat.slice(0, limit) + '…' : flat;
}

/**
 * 把事件日志折成"轮次 → 记录"的轨迹。
 * @param events - 会话事件日志（RunEvent 数组，可能带 seq/time）
 * @returns 按轮次分组的轨迹记录
 */
export function buildTrajectory(events: RunEvent[]): TrajectoryTurn[] {
  const turns: TrajectoryTurn[] = [];
  const spans: { start: number | null; end: number | null }[] = [];
  let current: TrajectoryTurn | null = null;
  let nextIndex = 1;
  /** 上一行的时间与它的记录引用（用来算"到下一行的间隔"） */
  let lastTimed: { record: TrajectoryRecord; time: number } | null = null;
  /** 每条记录开始的时间（合并流式碎片时算首尾间隔用） */
  const starts = new Map<TrajectoryRecord, number>();
  /** 闭包里赋值不会被控制流分析跟踪，统一从这里读（否则 TS 会把 lastTimed 窄化成 never） */
  const peekLast = (): { record: TrajectoryRecord; time: number } | null => lastTimed;

  const openTurn = (): TrajectoryTurn => {
    const turn: TrajectoryTurn = { turn: turns.length + 1, stepFrom: -1, stepTo: -1, timeMs: null, records: [] };
    turns.push(turn);
    spans.push({ start: null, end: null });
    current = turn;
    return turn;
  };
  const target = (): TrajectoryTurn => current ?? openTurn();

  /** 记录该轮的时间跨度（第一条事件到 end） */
  const mark = (at: number | null): void => {
    if (at === null) return;
    const span = spans[spans.length - 1];
    if (!span) return;
    if (span.start === null) span.start = at;
    span.end = at;
  };

  const push = (record: TrajectoryRecord, at: number | null): void => {
    const turn = target();
    const seen = peekLast();
    if (at !== null && seen && seen.record.timeMs === null) {
      seen.record.timeMs = Math.max(0, at - seen.time);   // 到下一行的间隔（近似自身耗时）
    }
    record.index = nextIndex++;
    if (record.kind !== 'user') {          // 用户消息不占模型步骤，只统计模型侧记录
      if (turn.stepTo < 0) {
        turn.stepFrom = record.step;
        turn.stepTo = record.step;
      } else {
        turn.stepFrom = Math.min(turn.stepFrom, record.step);
        turn.stepTo = Math.max(turn.stepTo, record.step);
      }
    }
    turn.records.push(record);
    if (at !== null) {
      starts.set(record, at);
      lastTimed = { record, time: at };
    }
  };

  for (const raw of events) {
    const ev = raw as RunEvent & { time?: number; seq?: number };
    const at = timeOf(ev);
    const step = ev.step ?? 0;
    if (ev.kind !== 'user') mark(at);   // 用户事件属于新的一轮，见下面的分支

    switch (ev.kind) {
      case 'user': {
        openTurn();
        lastTimed = null;
        mark(at);
        push({
          index: 0, kind: 'user', label: LABELS.user, step,
          text: summarize(ev.text), detail: ev.text, isError: false,
          timeMs: null, chars: ev.text.length,
        }, at);
        break;
      }
      case 'thinking': {
        const turn = target();
        // 同一 step 的 Think 合并成一条（对齐 DSH：一个 step 一条记录）
        const prev = turn.records[turn.records.length - 1];
        if (prev && prev.kind === 'think' && prev.step === step) {
          prev.detail += ev.text;
          prev.text = summarize(prev.detail);
          prev.chars = prev.detail.length;
          const seen = peekLast();
          if (at !== null && seen && seen.record === prev) {
            prev.timeMs = Math.max(0, at - (starts.get(prev) ?? at));   // 首尾事件间隔
            lastTimed = { record: prev, time: at };
          }
        } else {
          push({
            index: 0, kind: 'think', label: LABELS.think, step,
            text: summarize(ev.text), detail: ev.text, isError: false,
            timeMs: null, chars: ev.text.length,
          }, at);
        }
        break;
      }
      case 'assistant': {
        const turn = target();
        // 流式碎片拼回一条回答；耗时 = 首尾 chunk 的间隔
        const prev = turn.records[turn.records.length - 1];
        if (prev && prev.kind === 'message' && prev.step === step) {
          prev.detail += ev.text;
          prev.text = summarize(prev.detail);
          prev.chars = prev.detail.length;
          const seen = peekLast();
          if (at !== null && seen && seen.record === prev) {
            prev.timeMs = Math.max(0, at - (starts.get(prev) ?? at));   // 首尾 chunk 间隔
            lastTimed = { record: prev, time: at };
          }
        } else {
          push({
            index: 0, kind: 'message', label: LABELS.message, step,
            text: summarize(ev.text), detail: ev.text, isError: false,
            timeMs: null, chars: ev.text.length,
          }, at);
        }
        break;
      }
      case 'tool_call': {
        const name = (ev.text || '').replace(/^调用\s*/, '').trim() || 'tool';
        push({
          index: 0, kind: 'tool', label: LABELS.tool, step,
          text: summarize(ev.detail || ''), detail: ev.detail || '',
          name, args: ev.detail, isError: false, timeMs: null, chars: 0,
        }, at);
        break;
      }
      case 'tool_result': {
        // 与上面那条工具调用合成一条记录（DSH：call 与 result 同属一个 Tool 记录）
        const turn = target();
        const prev = [...turn.records].reverse().find((r) => r.kind === 'tool' && r.result === undefined);
        if (prev) {
          prev.result = ev.text;
          prev.isError = /^\s*(工具执行出错|命令执行失败|命令执行超时|Error|Traceback)/i.test(ev.text);
          const seen = peekLast();
          if (at !== null && seen && seen.record === prev) {
            prev.timeMs = Math.max(0, at - seen.time);   // 工具耗时 = 结果时间 - 调用时间
            lastTimed = { record: prev, time: at };
          }
        } else {
          push({
            index: 0, kind: 'tool', label: LABELS.tool, step,
            text: summarize(ev.text), detail: ev.text, result: ev.text,
            isError: true, timeMs: null, chars: 0,
          }, at);
        }
        break;
      }
      case 'error': {
        push({
          index: 0, kind: 'error', label: LABELS.error, step,
          text: summarize(ev.text), detail: ev.text, isError: true,
          timeMs: null, chars: ev.text.length,
        }, at);
        break;
      }
      default:
        // end：只作为该轮的收尾时间（mark 已经记下了）
        break;
    }
  }

  // 末行没有"下一行"可参照 → 耗时保持未知
  turns.forEach((turn, i) => {
    const span = spans[i];
    if (span && span.start !== null && span.end !== null) {
      turn.timeMs = Math.max(0, span.end - span.start);
    }
  });
  return turns;
}

/** 轨迹视图的渲染选项 */
export interface TrajectoryViewOptions {
  /** 会话名（显示在工具栏旁） */
  title?: string;
}

/**
 * 渲染轨迹视图（工具栏 + 轮次分组 + 记录行）。
 * @param events - 会话事件日志
 * @param options - 标题等可选信息
 * @returns 轨迹视图元素
 */
export function renderTrajectory(events: RunEvent[], options: TrajectoryViewOptions = {}): HTMLElement {
  const root = document.createElement('div');
  root.className = 'traj';
  const turns = buildTrajectory(events);
  const totalRecords = turns.reduce((n, t) => n + t.records.length, 0);

  root.innerHTML = `
    <div class="traj-bar" role="toolbar" aria-label="轨迹工具栏">
      <button class="tbar" type="button" data-act="turns" title="展开/收起所有轮次">⊟ 轮次</button>
      <button class="tbar" type="button" data-act="calls" title="展开/收起所有工具调用">⊟ 调用</button>
      <span class="traj-count" data-role="count">${turns.length} 轮 · ${totalRecords} 条记录</span>
      <span class="traj-search">
        <input type="search" class="traj-search-input" placeholder="搜索" aria-label="搜索轨迹" />
      </span>
    </div>
    <div class="traj-body"></div>`;

  const body = root.querySelector<HTMLElement>('.traj-body')!;
  const countEl = root.querySelector<HTMLElement>('[data-role="count"]')!;
  const searchInput = root.querySelector<HTMLInputElement>('.traj-search-input')!;

  /** 工具行展开后展示"调用 + 结果" */
  function toolDetail(rec: TrajectoryRecord): string {
    const parts = [`调用 ${escapeHtml(rec.name ?? 'tool')}`];
    if (rec.args) parts.push(`<pre class="traj-pre">${escapeHtml(rec.args)}</pre>`);
    if (rec.result !== undefined) {
      parts.push(`<div class="traj-detail-label">结果</div>`);
      parts.push(`<pre class="traj-pre${rec.isError ? ' bad' : ''}">${escapeHtml(rec.result || '（无输出）')}</pre>`);
    }
    return parts.join('');
  }

  function renderRows(): void {
    const query = searchInput.value.trim().toLowerCase();
    let matched = 0;
    body.innerHTML = turns.map((turn) => {
      const rows = turn.records.map((rec) => {
        const haystack = [rec.label, rec.name ?? '', rec.text, rec.detail, rec.args ?? '', rec.result ?? '']
          .join(' ').toLowerCase();
        const hit = !query || haystack.includes(query);
        if (hit) matched += 1;
        const time = rec.timeMs === null ? '—' : `${rec.timeMs} ms`;
        const metrics = rec.kind === 'message' || rec.kind === 'think' ? `${rec.chars} 字符` : '';
        return `
          <div class="traj-item${hit ? '' : ' hide'}" data-kind="${rec.kind}"${rec.isError ? ' data-error="true"' : ''}>
            <button class="traj-row" type="button">
              <span class="traj-idx">#${rec.index}</span>
              <span class="traj-tag tag-${rec.kind}">${rec.label}</span>
              <span class="traj-main">
                ${rec.name ? `<span class="traj-name">${escapeHtml(rec.name)}</span>` : ''}
                <span class="traj-text">${escapeHtml(rec.text)}</span>
              </span>
              <span class="traj-metrics">${metrics}</span>
              <span class="traj-time">${time}</span>
            </button>
            <div class="traj-detail" hidden>
              ${rec.kind === 'tool'
                ? toolDetail(rec)
                : `<pre class="traj-pre">${escapeHtml(rec.detail || rec.text || '（空）')}</pre>`}
            </div>
          </div>`;
      }).join('');
      const visible = query ? turn.records.some((rec) => [rec.label, rec.name ?? '', rec.text, rec.detail, rec.args ?? '', rec.result ?? ''].join(' ').toLowerCase().includes(query)) : true;
      const span = turn.stepTo < 0
        ? ''
        : (turn.stepFrom === turn.stepTo ? `步骤 ${turn.stepFrom}` : `步骤 ${turn.stepFrom}–${turn.stepTo}`);
      const time = turn.timeMs === null ? '—' : `${turn.timeMs} ms`;
      const meta = [`${turn.records.length} 条`, span, time].filter(Boolean).join(' · ');
      return `
        <section class="traj-turn${visible ? '' : ' hide'}" data-open="true">
          <button class="traj-turn-head" type="button">
            <span class="traj-caret">▾</span>
            <span class="traj-turn-title">第 ${turn.turn} 轮</span>
            <span class="traj-turn-meta">${meta}</span>
          </button>
          <div class="traj-rows">${rows}</div>
        </section>`;
    }).join('') || `<div class="traj-empty">这个会话还没有轨迹（发一条消息就有了）</div>`;

    if (query) countEl.textContent = `匹配 ${matched} 条 / 共 ${totalRecords} 条`;
    else countEl.textContent = `${turns.length} 轮 · ${totalRecords} 条记录`;

    // 轮次折叠
    body.querySelectorAll<HTMLElement>('.traj-turn-head').forEach((head) => {
      head.addEventListener('click', () => {
        const turn = head.closest('.traj-turn') as HTMLElement;
        const open = turn.getAttribute('data-open') === 'true';
        turn.setAttribute('data-open', open ? 'false' : 'true');
        head.querySelector('.traj-caret')!.textContent = open ? '▸' : '▾';
      });
    });
    // 单行展开（工具行展开后能看到参数和结果）
    body.querySelectorAll<HTMLElement>('.traj-row').forEach((rowEl) => {
      rowEl.addEventListener('click', () => {
        const item = rowEl.closest('.traj-item') as HTMLElement;
        const detail = item.querySelector<HTMLElement>('.traj-detail')!;
        const open = !detail.hidden;
        detail.hidden = open;
        item.classList.toggle('open', !open);
      });
    });
  }

  function toggleAll(selector: string, attr: string, button: HTMLButtonElement): void {
    const nodes = Array.from(root.querySelectorAll<HTMLElement>(selector));
    // 轮次看 data-open，展开区看 hidden —— 判据要分开，否则 "还有没有展开的" 永远为真
    const isOpen = (n: HTMLElement): boolean =>
      attr === 'data-open' ? n.getAttribute('data-open') !== 'false' : !n.hidden;
    const anyOpen = nodes.some(isOpen);
    nodes.forEach((n) => {
      if (attr === 'data-open') {
        n.setAttribute('data-open', anyOpen ? 'false' : 'true');
        const caret = n.querySelector('.traj-caret');
        if (caret) caret.textContent = anyOpen ? '▸' : '▾';
      } else {
        n.hidden = anyOpen;
        n.closest('.traj-item')?.classList.toggle('open', !anyOpen);
      }
    });
    button.textContent = `${anyOpen ? '⊞' : '⊟'} ${button.dataset.label}`;
  }

  const turnsBtn = root.querySelector<HTMLButtonElement>('[data-act="turns"]')!;
  const callsBtn = root.querySelector<HTMLButtonElement>('[data-act="calls"]')!;
  turnsBtn.dataset.label = '轮次';
  callsBtn.dataset.label = '调用';
  turnsBtn.addEventListener('click', () => toggleAll('.traj-turn', 'data-open', turnsBtn));
  callsBtn.addEventListener('click', () => toggleAll('.traj-detail', 'data-hidden', callsBtn));
  searchInput.addEventListener('input', renderRows);

  renderRows();
  return root;
}
