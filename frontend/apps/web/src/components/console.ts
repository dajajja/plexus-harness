/**
 * console.ts —— 聊天消息流（对齐 DeepSeek Harness）
 *
 * 用户消息靠右蓝色气泡；AI 消息靠左纯文本；
 * thinking 渲染成灰色 Think 行；tool_call/result 渲染成灰色上下文注入行；
 * 错误渲染成红点红标题 + 灰色详情 + 右侧错误码。
 */

import type { Attachment, RunEvent } from '../types';
import { icon } from '../icons';
import { escapeHtml, renderMarkdown } from '../markdown';

/** 空会话的首屏：logo + 一句话 */
const HERO_HTML = `
  <div class="hero-empty">
    <div class="hero-line">
      <img class="hero-logo" src="/plexus-logo-black.png" alt="">
      <div class="hero-title">万象互联 无界共生</div>
    </div>
  </div>`;

interface ToolCallItem {
  el: HTMLElement;
  name: string;
  result: HTMLElement | null;
}

interface ToolGroupState {
  el: HTMLElement;
  head: HTMLElement;
  countEl: HTMLElement;
  namesEl: HTMLElement;
  body: HTMLElement;
  names: string[];
  errors: number;
  items: ToolCallItem[];
}

/** 折叠态能显示的结果行数（对齐 DSH headTailCap：超出时头尾各留一半） */
const TOOL_RESULT_CAP = 4;

export interface ConsoleHandlers {
  onStop: () => void;
  onClear: () => void;
  onExport: () => void;
}

export interface ConsoleControls {
  append: (ev: RunEvent) => void;
  addUser: (text: string, attachments?: Attachment[]) => void;
  setRunning: (running: boolean) => void;
  clear: () => void;
  el: HTMLElement;
}

export function renderConsole(_h: ConsoleHandlers): { el: HTMLElement; controls: ConsoleControls } {
  const el = document.createElement('div');
  el.className = 'chat';
  el.innerHTML = `<div class="chat-body">${HERO_HTML}</div>`;

  const body = el.querySelector<HTMLElement>('.chat-body')!;
  // hero 会被 clear() 清掉，所以用变量持有，需要时能重新挂回来
  let hero: HTMLElement | null = body.querySelector<HTMLElement>('.hero-empty');

  // 代码块「复制」按钮：事件委托，正文整段重渲染也不用重新绑定
  body.addEventListener('click', (ev) => {
    const btn = (ev.target as HTMLElement | null)?.closest?.('.md-copy');
    if (!btn) return;
    const code = btn.closest('.md-code-block')?.querySelector('pre');
    if (code) navigator.clipboard?.writeText(code.textContent || '').catch(() => {});
  });

  function removeHero(): void {
    hero?.remove();
    hero = null;
  }

  /** 空会话时重新挂上首屏（logo + 文案）—— 切换/新建会话后会走到这里 */
  function mountHero(): void {
    if (hero) return;
    body.insertAdjacentHTML('afterbegin', HERO_HTML);
    hero = body.querySelector<HTMLElement>('.hero-empty');
  }

  function scrollDown(): void {
    // 直接把最后一个元素滚进视图，不依赖滚动容器是哪个
    const last = body.lastElementChild as HTMLElement | null;
    if (last) {
      last.scrollIntoView({ block: 'end' });
    }
    // 兜底：再显式滚一下 .chat-wrap
    const scroller = el.closest<HTMLElement>('.chat-wrap');
    if (scroller) scroller.scrollTop = scroller.scrollHeight;
  }

  /** 用户消息：右对齐浅蓝气泡 */
  function addUser(text: string, attachments?: Attachment[]): void {
    thinkRow = null;   // 新一轮输入，上一段 think 行结束
    removeHero();
    const row = document.createElement('div');
    row.className = 'msg-user';
    const chips = (attachments ?? []).map((it) => {
      const kindIcon = it.kind === 'image' ? '🖼' : it.kind === 'text' ? '📄' : '📦';
      return `<span class="attach-chip" title="${escapeHtml(it.path)}">`
        + `<span class="attach-kind">${kindIcon}</span>`
        + `<span class="attach-name">${escapeHtml(it.name)}</span></span>`;
    }).join('');
    row.innerHTML = (text ? `<div class="bubble-user">${escapeHtml(text)}</div>` : '')
      + (chips ? `<div class="msg-user-atts">${chips}</div>` : '');
    body.appendChild(row);
    scrollDown();
  }

  /** AI 最终消息：左对齐正文 + 底部操作按钮 */
  function addAssistant(text: string): void {
    removeHero();
    const row = document.createElement('div');
    row.className = 'msg-ai';
    row.innerHTML = `
      <div class="ai-text">${renderMarkdown(text)}</div>
      <div class="ai-actions">
        <button class="a-act" title="复制">${icon('copy', 15)}</button>
        <button class="a-act" title="赞">${icon('thumbsup', 15)}</button>
        <button class="a-act" title="踩">${icon('thumbsdown', 15)}</button>
        <button class="a-act" title="分享">${icon('share', 15)}</button>
      </div>`;
    row.querySelector('.a-act[title="复制"]')!.addEventListener('click', () => {
      navigator.clipboard?.writeText(text).catch(() => {});
    });
    body.appendChild(row);
    scrollDown();
  }

  let thinkRow: HTMLElement | null = null;   // 当前 Think 行，流式追加用
  let aiRow: any = null;        // 当前 AI 气泡，流式追加用
  let aiText = '';              // 累积的 Markdown 源文本（流式重渲染必须基于源文本，不能用 textContent）
  let toolGroup: ToolGroupState | null = null;   // 当前这一步的工具调用卡片

  /** 头尾各留一半的截断预览（对齐 DSH 的 headTailCap）。 */
  function capLines(lines: string[], maxLines: number): { shown: string[]; hidden: number } {
    const hidden = lines.length - maxLines;
    if (hidden <= 0) return { shown: lines, hidden: 0 };
    const head = Math.ceil(maxLines / 2);
    const tail = maxLines - head;
    return { shown: [...lines.slice(0, head), `… 省略 ${hidden} 行 …`, ...lines.slice(-tail)], hidden };
  }

  /** 刷新卡片头部摘要（折叠态就靠这一行） */
  function refreshToolHead(g: ToolGroupState): void {
    const kinds = Array.from(new Set(g.names));
    const shownNames = kinds.slice(0, 3).join('、');
    g.countEl.textContent = `${g.items.length} 次`;
    g.namesEl.textContent = kinds.length > 3 ? `${shownNames} 等 ${kinds.length} 种` : shownNames;
    g.head.classList.toggle('has-err', g.errors > 0);
    (g.head.querySelector('.tg-err') as HTMLElement).textContent = g.errors > 0 ? `${g.errors} 个出错` : '';
  }

  /** 取当前这一步的工具卡片，没有就新建（默认折叠） */
  function ensureToolGroup(): ToolGroupState {
    if (toolGroup) return toolGroup;
    const el = document.createElement('div');
    el.className = 'tool-group';
    el.innerHTML = `
      <div class="tg-head" role="button" tabindex="0">
        <span class="tg-toggle">▸</span>
        <span class="tg-title">工具调用</span>
        <span class="tg-count"></span>
        <span class="tg-names"></span>
        <span class="tg-err"></span>
      </div>
      <div class="tg-body"></div>`;
    const head = el.querySelector<HTMLElement>('.tg-head')!;
    head.addEventListener('click', () => {
      const open = el.classList.toggle('open');
      (head.querySelector('.tg-toggle') as HTMLElement).textContent = open ? '▾' : '▸';
    });
    body.appendChild(el);
    toolGroup = {
      el,
      head,
      countEl: head.querySelector<HTMLElement>('.tg-count')!,
      namesEl: head.querySelector<HTMLElement>('.tg-names')!,
      body: el.querySelector<HTMLElement>('.tg-body')!,
      names: [],
      errors: 0,
      items: [],
    };
    return toolGroup;
  }

  /** 一条结果预览：等宽块 + 超长时「展开全部」；返回该结果是否是错误 */
  function renderResult(host: HTMLElement, text: string): boolean {
    const failed = /^\s*(工具执行出错|命令执行失败|命令执行超时|Error|Traceback)/i.test(text);
    const box = document.createElement('div');
    box.className = 'tg-result' + (failed ? ' bad' : '');
    const lines = (text.trim() ? text : '（无输出）').split('\n');
    const { shown, hidden } = capLines(lines, TOOL_RESULT_CAP);
    box.innerHTML = `<pre class="tg-pre">${escapeHtml(shown.join('\n'))}</pre>`
      + (hidden > 0 ? `<button class="tg-more" type="button">展开全部 ${lines.length} 行</button>` : '');
    const btn = box.querySelector<HTMLButtonElement>('.tg-more');
    if (btn) {
      btn.addEventListener('click', () => {
        const open = box.classList.toggle('open');
        box.querySelector('.tg-pre')!.innerHTML = escapeHtml((open ? lines : shown).join('\n'));
        btn.textContent = open ? '收起' : `展开全部 ${lines.length} 行`;
      });
    }
    host.appendChild(box);
    return failed;
  }

  /** tool_call / tool_result：都挂进同一张卡片，不再一行一条 */
  function appendTool(ev: RunEvent): void {
    const g = ensureToolGroup();
    if (ev.kind === 'tool_call') {
      const name = (ev.text || '').replace(/^调用\s*/, '').trim() || 'tool';
      const item = document.createElement('div');
      item.className = 'tg-item';
      item.innerHTML = `<div class="tg-call"><span class="tg-name">${escapeHtml(name)}</span>`
        + `<code class="tg-args">${escapeHtml(ev.detail || '')}</code></div>`;
      g.body.appendChild(item);
      g.names.push(name);
      g.items.push({ el: item, name, result: null });
      refreshToolHead(g);
      scrollDown();
      return;
    }
    const text = ev.text || '';
    const last = g.items[g.items.length - 1];
    const host = last ? last.el : (() => {
      const orphan = document.createElement('div');
      orphan.className = 'tg-item';
      g.body.appendChild(orphan);
      g.items.push({ el: orphan, name: '工具结果', result: null });
      return orphan;
    })();
    if (renderResult(host, text)) g.errors += 1;
    refreshToolHead(g);
    scrollDown();
  }

  function append(ev: RunEvent): void {
    if (ev.kind !== 'end') removeHero();   // 有内容了，撤掉首屏
    // 用户消息（重放事件日志时用）：画成自己的气泡，并封掉上一轮的行
    if (ev.kind === 'user') {
      thinkRow = null;
      aiRow = null;
      aiText = '';
      toolGroup = null;
      addUser(ev.text, ev.attachments);
      return;
    }
    // 审批请求正常情况下由 app.ts 弹窗处理、不落到这里；万一重放/旧数据带进来，
    // 只画一行灰色提示，别让它掉进 end 分支。
    if (ev.kind === 'approval_request') {
      const row = document.createElement('div');
      row.className = 'trace-line notice';
      row.innerHTML = `<span class="t-title">等待审批</span><span class="t-sep"></span>`
        + `<span class="t-summary">${escapeHtml(ev.text || '')}</span>`;
      body.appendChild(row);
      scrollDown();
      return;
    }
    // thinking 流式：累积到 Think 行
    if (ev.kind === 'thinking') {
      toolGroup = null;   // 新的一步：工具卡片重新起一张
      if (!thinkRow) {
        thinkRow = document.createElement('div');
        thinkRow.className = 'trace-line think';
        thinkRow.innerHTML = `<span class="t-toggle">▸</span><span class="t-title">Think</span><span class="t-sep"></span><span class="t-summary"></span>`;
        body.appendChild(thinkRow);
      }
      const summary = thinkRow.querySelector('.t-summary')!;
      summary.textContent += ev.text;
      // 点 toggle 折叠/展开
      const toggle = thinkRow.querySelector('.t-toggle') as HTMLElement;
      if (!toggle.dataset.bound) {
        toggle.dataset.bound = '1';
        toggle.addEventListener('click', () => {
          const hidden = (summary as HTMLElement).style.display === 'none';
          (summary as HTMLElement).style.display = hidden ? '' : 'none';
          toggle.textContent = hidden ? '▸' : '▾';
        });
      }
      scrollDown();
      return;
    }
    // assistant 流式：累积到 AI 气泡
    if (ev.kind === 'assistant') {
      if (!aiRow) {
        removeHero();
        aiRow = document.createElement('div');
        aiRow.className = 'msg-ai';
        aiRow.innerHTML = `<div class="ai-text"></div>`;
        body.appendChild(aiRow);
        aiText = '';          // 新气泡：从空的 Markdown 源开始累积
      }
      // 只累积模型原文，渲染每次从源文本重来。
      // 这里不能用 .textContent 当累积器：<br/>、</p><p>、<li> 在 textContent 里
      // 都不产生换行，第二个 chunk 一来就把上一段的结构吃平 —— 回复就挤成一坨。
      aiText += ev.text;
      aiRow.querySelector('.ai-text')!.innerHTML = renderMarkdown(aiText);
      scrollDown();
      return;
    }
    thinkRow = null;
    aiRow = null;   // 非流式事件来了，下一段开新行
    aiText = '';

    // 工具事件：折进卡片，不再一行一条（对齐 DSH 的折叠工具行）
    if (ev.kind === 'tool_call' || ev.kind === 'tool_result') {
      appendTool(ev);
      return;
    }
    toolGroup = null;   // 非工具事件：本轮工具卡片封口

    const row = document.createElement('div');
    if (ev.kind === 'error') {
      // 失败行：grid 3列 —— 红点 / 红标题+灰消息 / 右侧错误码
      row.className = 'trace-line err';
      row.innerHTML = `
        <span class="err-dot"></span>
        <span class="err-copy"><span class="err-title">本轮运行失败</span><span class="err-msg">${escapeHtml(ev.text)}${ev.detail ? ' ' + escapeHtml(ev.detail) : ''}</span></span>
        <span class="err-code">PI_AI_ERROR</span>`;
    } else {
      // end 事件：给已流式的 AI 气泡加操作按钮
      const curRow = aiRow;
      if (curRow) {
        const text = aiText;   // 复制 Markdown 原文
        curRow.insertAdjacentHTML('beforeend', `
          <div class="ai-actions">
            <button class="a-act" title="复制">${icon('copy', 15)}</button>
            <button class="a-act" title="赞">${icon('thumbsup', 15)}</button>
            <button class="a-act" title="踩">${icon('thumbsdown', 15)}</button>
            <button class="a-act" title="分享">${icon('share', 15)}</button>
          </div>`);
        curRow.querySelector('.a-act[title="复制"]')!.addEventListener('click', () => {
          navigator.clipboard?.writeText(text).catch(() => {});
        });
      } else if (ev.text) {
        addAssistant(ev.text);
      }
      if (ev.detail) {
        // 收尾说明（例如"已达本轮最大步数，已强制收尾"）：单独一行，
        // 否则前端只会看到"跑着跑着不动了"，什么都说明不了
        const notice = document.createElement('div');
        notice.className = 'trace-line notice';
        notice.innerHTML = `<span class="t-title">本轮结束</span><span class="t-sep"></span>`
          + `<span class="t-summary">${escapeHtml(ev.detail)}</span>`;
        body.appendChild(notice);
      }
      aiRow = null;
      scrollDown();
      return;
    }
    body.appendChild(row);
    scrollDown();
  }

  const controls: ConsoleControls = {
    append,
    addUser,
    setRunning: (_running: boolean) => {},
    clear: () => {
      body.innerHTML = '';
      thinkRow = null;
      aiRow = null;
      aiText = '';
      toolGroup = null;
      hero = null;   // 上面的 innerHTML='' 已经把首屏从 DOM 摘掉了，引用要一起清
      mountHero();   // 清空后回到首屏状态（否则空会话是一片空白）
    },
    el,
  };

  return { el, controls };
}
