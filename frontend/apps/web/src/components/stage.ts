import { icon } from '../icons';
import { escapeHtml } from '../markdown';
import {
  getModels, PERMS, REASONING_LEVELS, DEFAULT_REASONING,
  type ApprovalItem, type Attachment, type ReasoningLevel,
} from '../types';
import { attachCommandMenu } from './command';
import { renderConsole, type ConsoleControls } from './console';

export interface StageHandlers {
  onBuild: (text: string, model: string) => void;
  onModelChange: (model: string) => void;
  onModeChange: (mode: string) => void;
  onPermChange: (perm: string) => void;
  onReasoningChange: (level: ReasoningLevel) => void;
  onAdd: () => void;
  onCommand: (name: string) => void;
  onStop: () => void;
  onExport: () => void;
  /** 移除 composer 里的待发送附件（下标对应 setAttachments 的顺序） */
  onRemoveAttachment: (index: number) => void;
  /** 顶部「对话 / 轨迹」切换 */
  onTabChange: (tab: StageTab) => void;
}

/** 主区视图 */
export type StageTab = '对话' | '轨迹';

export interface StageControls {
  setBusy: (busy: boolean) => void;
  /** 填充底部状态栏（每段一条，没数据的段由调用方过滤） */
  setStats: (groups: string[]) => void;
  /** 切到对话 / 轨迹（只切显示，内容由 app 层渲染） */
  setView: (view: StageTab) => void;
  /** 轨迹视图的挂载点 */
  trajectoryHost: HTMLElement;
  /** 顶部条显示当前会话名（空则回落「新会话」） */
  setSessionTitle: (title: string) => void;
  /** 用后端返回的真实模型列表重建模型下拉框（selected 为期望选中项，缺省保留当前） */
  setModels: (models: string[], selected?: string) => void;
  /** 同步权限下拉框的选中项（启动时对齐设置里的默认权限） */
  setPerm: (perm: string) => void;
  /** 同步推理等级（chip 文字 + 滑杆 thumb 位置） */
  setReasoning: (level: ReasoningLevel) => void;
  /** 待审批队列（当前弹窗 + 排队项），用于顶部「待审批 N」徽标与列表 */
  setApprovals: (items: ApprovalItem[]) => void;
  /** composer 上方的待发送附件 chips */
  setAttachments: (items: Attachment[]) => void;
  clearInput: () => void;
  input: HTMLTextAreaElement;
  console: ConsoleControls;
}

/**
 * 聊天主区（对齐 DeepSeek Harness）：
 * 顶部条（会话标题 + 标准模式 + 对话/轨迹 tab + Session log），
 * 中间消息流，底部贴底 composer，最下状态栏。
 */
export function renderStage(h: StageHandlers): { el: HTMLElement; controls: StageControls } {
  const stage = document.createElement('div');
  stage.className = 'chat-shell';
  stage.setAttribute('data-view', 'chat');   // 初始显示对话（CSS 按它决定显示哪一半）
  stage.innerHTML = `
    <header class="chat-top">
      <div class="chat-top-left">
        <span class="chat-title" title="新会话">新会话</span>
        <span class="mode-chip">${icon('shield', 13)}标准模式</span>
        <div class="approval-wrap">
          <button class="approval-badge" hidden title="待审批队列">
            <span class="approval-dot"></span>待审批 <span class="approval-count">0</span>
          </button>
          <div class="approval-pop" hidden></div>
        </div>
      </div>
      <div class="chat-tabs">
        <button class="ctab on" data-tab="对话">对话</button>
        <button class="ctab" data-tab="轨迹">轨迹</button>
      </div>
      <button class="session-log">Session log ${icon('download', 14)}</button>
    </header>

    <div class="chat-wrap"></div>
    <div class="traj-wrap" hidden></div>

    <footer class="composer-bar">
      <div class="composer">
        <div class="composer-attachments" hidden></div>
        <textarea rows="1" placeholder="给智能体发消息"></textarea>
        <div class="composer-bottom">
          <div class="composer-tools">
            <button class="add-btn" title="新增附件">${icon('plus', 14)}</button>
            <div class="select-ctl perm">
              ${icon('shield', 14)}
              <select title="权限预设">
                ${PERMS.map((p) => `<option${p === 'Workspace Write' ? ' selected' : ''}>${p}</option>`).join('')}
              </select>
              <span class="caret">▾</span>
            </div>
          </div>
          <div class="composer-trailing">
            <div class="reason-wrap">
              <button class="reason-chip" title="推理等级">
                <span class="reason-dot"></span>
                <span class="reason-label">${DEFAULT_REASONING}</span>
              </button>
              <div class="reason-pop" hidden>
                <div class="reason-pop-head">
                  <span class="reason-pop-title">推理等级</span>
                  <span class="reason-pop-value">${DEFAULT_REASONING}</span>
                </div>
                <div class="reason-slider">
                  <div class="reason-track"></div>
                  <div class="reason-thumb"></div>
                  <div class="reason-ticks">
                    ${REASONING_LEVELS.map((lv) => `<span data-lv="${lv}">${lv}</span>`).join('')}
                  </div>
                </div>
                <div class="reason-pop-foot">
                  <span class="reason-pop-model">${escapeHtml(getModels()[0] ?? '')}</span>
                  <span class="reason-pop-lv">${DEFAULT_REASONING}</span>
                </div>
              </div>
            </div>
            <div class="select-ctl model">
              <select title="模型">
                ${getModels().map((m) => `<option>${m}</option>`).join('')}
              </select>
              <span class="caret">▾</span>
            </div>
            <span class="busy-dot" style="display:none"></span>
            <button class="send-btn" title="发送">${icon('send', 16)}</button>
          </div>
        </div>
      </div>
      <div class="status-bar" data-role="stats"></div>
    </footer>
  `;

  const titleEl = stage.querySelector<HTMLElement>('.chat-title')!;
  const input = stage.querySelector<HTMLTextAreaElement>('textarea')!;
  const sendBtn = stage.querySelector<HTMLButtonElement>('.send-btn')!;
  /** 正在跑：此时发送按钮变成"停止"（对齐 DSH 的行为） */
  let busy = false;

  function renderSendButton(): void {
    sendBtn.classList.toggle('stop', busy);
    sendBtn.title = busy ? '停止' : '发送';
    sendBtn.setAttribute('aria-label', busy ? '停止本轮' : '发送');
    sendBtn.innerHTML = busy ? icon('stop', 16) : icon('send', 16);
  }
  const addBtn = stage.querySelector<HTMLButtonElement>('.add-btn')!;
  const chatWrap = stage.querySelector<HTMLElement>('.chat-wrap')!;
  const attachmentsEl = stage.querySelector<HTMLElement>('.composer-attachments')!;

  function renderAttachments(items: Attachment[]): void {
    attachmentsEl.hidden = items.length === 0;
    attachmentsEl.innerHTML = items.map((it, i) => {
      const kindIcon = it.kind === 'image' ? '🖼' : it.kind === 'text' ? '📄' : '📦';
      return `<span class="attach-chip" title="${escapeHtml(it.path)}">
        <span class="attach-kind">${kindIcon}</span>
        <span class="attach-name">${escapeHtml(it.name)}</span>
        <button class="attach-remove" data-idx="${i}" title="移除附件">×</button>
      </span>`;
    }).join('');
  }
  attachmentsEl.addEventListener('click', (ev) => {
    const btn = (ev.target as HTMLElement).closest('.attach-remove') as HTMLElement | null;
    if (!btn) return;
    const idx = Number(btn.getAttribute('data-idx'));
    if (Number.isFinite(idx)) h.onRemoveAttachment(idx);
  });

  // ---------- 待审批队列（徽标 + 浮层列表） ----------
  const approvalWrap = stage.querySelector<HTMLElement>('.approval-wrap')!;
  const approvalBadge = stage.querySelector<HTMLButtonElement>('.approval-badge')!;
  const approvalCount = stage.querySelector<HTMLElement>('.approval-count')!;
  const approvalPop = stage.querySelector<HTMLElement>('.approval-pop')!;
  let approvalItems: ApprovalItem[] = [];

  function renderApprovals(): void {
    const n = approvalItems.length;
    approvalBadge.hidden = n === 0;
    approvalCount.textContent = String(n);
    if (n === 0) {
      approvalPop.hidden = true;
      approvalPop.innerHTML = '';
      return;
    }
    approvalPop.innerHTML = approvalItems.map((it, i) => `
      <div class="approval-item">
        <span class="approval-idx">${i + 1}</span>
        <div class="approval-body">
          <div class="approval-q">${escapeHtml(it.question || '等待确认')}</div>
          ${it.tool ? `<div class="approval-meta">${escapeHtml(it.tool)}</div>` : ''}
        </div>
      </div>`).join('');
  }

  approvalBadge.addEventListener('click', (ev) => {
    ev.stopPropagation();
    approvalPop.hidden = !approvalPop.hidden;
  });
  approvalPop.addEventListener('mousedown', (ev) => ev.stopPropagation());
  document.addEventListener('mousedown', (ev) => {
    if (!approvalPop.hidden && !approvalWrap.contains(ev.target as Node)) {
      approvalPop.hidden = true;
    }
  });
  renderApprovals();

  renderSendButton();
  const consoleEl = renderConsole({ onStop: h.onStop, onClear: () => {}, onExport: h.onExport });
  chatWrap.appendChild(consoleEl.el);
  const trajWrap = stage.querySelector<HTMLElement>('.traj-wrap')!;
  const statsBar = stage.querySelector<HTMLElement>('[data-role="stats"]')!;

  attachCommandMenu(input, { onCommand: h.onCommand, onClose: () => {} });

  // tab 切换：只切显示，轨迹内容由 app 层渲染进来
  function setView(view: StageTab): void {
    stage.querySelectorAll('.ctab').forEach((x) => {
      x.classList.toggle('on', x.getAttribute('data-tab') === view);
    });
    // 显示由 data-view 上的 CSS 决定：.traj-wrap{display:flex} 会把 hidden 属性盖掉，
    // 光靠 hidden 会出现"两个面板同时渲染"。hidden 仍然保留，给读屏和测试用。
    stage.setAttribute('data-view', view === '轨迹' ? 'trajectory' : 'chat');
    chatWrap.hidden = view !== '对话';
    trajWrap.hidden = view !== '轨迹';
  }

  stage.querySelectorAll('.ctab').forEach((t) => {
    t.addEventListener('click', () => {
      const tab = (t.getAttribute('data-tab') ?? '对话') as StageTab;
      setView(tab);
      h.onTabChange(tab);
    });
  });

  const permSel = stage.querySelector<HTMLSelectElement>('select[title="权限预设"]');
  if (permSel) permSel.addEventListener('change', () => h.onPermChange(permSel.value));
  const modelSel = stage.querySelector<HTMLSelectElement>('select[title="模型"]');
  if (modelSel) modelSel.addEventListener('change', () => h.onModelChange(modelSel.value));

  // ---------- 推理等级（紫色滑杆 popover，对齐 DeepSeek 风格） ----------
  const reasonWrap = stage.querySelector<HTMLElement>('.reason-wrap')!;
  const reasonChip = reasonWrap.querySelector<HTMLButtonElement>('.reason-chip')!;
  const reasonPop = reasonWrap.querySelector<HTMLElement>('.reason-pop')!;
  const reasonLabel = reasonWrap.querySelector<HTMLElement>('.reason-label')!;
  const reasonPopValue = reasonWrap.querySelector<HTMLElement>('.reason-pop-value')!;
  const reasonPopLv = reasonWrap.querySelector<HTMLElement>('.reason-pop-lv')!;
  const reasonPopModel = reasonWrap.querySelector<HTMLElement>('.reason-pop-model')!;
  const reasonSlider = reasonWrap.querySelector<HTMLElement>('.reason-slider')!;
  const reasonThumb = reasonWrap.querySelector<HTMLElement>('.reason-thumb')!;

  let currentReasoning: ReasoningLevel = DEFAULT_REASONING;

  function applyReasoning(level: ReasoningLevel): void {
    currentReasoning = level;
    const idx = Math.max(0, REASONING_LEVELS.indexOf(level));
    // thumb 沿轨道分布：Low=0% / Medium=50% / High=100%
    const pct = (idx / (REASONING_LEVELS.length - 1)) * 100;
    reasonThumb.style.left = pct + '%';
    reasonLabel.textContent = level;
    reasonPopValue.textContent = level;
    reasonPopLv.textContent = level;
    reasonChip.classList.toggle('is-high', level === 'High');
  }

  function syncReasonPopModel(): void {
    reasonPopModel.textContent = modelSel?.value ?? '';
  }

  function openReasonPop(): void {
    syncReasonPopModel();
    reasonPop.hidden = false;
    reasonChip.classList.add('open');
  }
  function closeReasonPop(): void {
    reasonPop.hidden = true;
    reasonChip.classList.remove('open');
  }

  reasonChip.addEventListener('click', (ev) => {
    ev.stopPropagation();
    if (reasonPop.hidden) openReasonPop();
    else closeReasonPop();
  });

  reasonSlider.addEventListener('click', (ev) => {
    const rect = reasonSlider.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (ev.clientX - rect.left) / rect.width));
    // 三等分映射到 0/1/2
    const idx = Math.round(ratio * (REASONING_LEVELS.length - 1));
    const level = REASONING_LEVELS[idx]!;
    applyReasoning(level);
    h.onReasoningChange(level);
  });

  // 点击 popover 内部不冒泡关闭；点外部关闭
  reasonPop.addEventListener('mousedown', (ev) => ev.stopPropagation());
  document.addEventListener('mousedown', (ev) => {
    if (!reasonPop.hidden && !reasonWrap.contains(ev.target as Node)) closeReasonPop();
  });

  applyReasoning(currentReasoning);

  // ---------- + 按钮分组菜单（对齐 DeepSeek Harness 的 添加/指令 弹窗） ----------
  const ADD_MENU: { group: string; items: { name: string; label: string; en: string; desc: string; icon: string }[] }[] = [
    {
      group: '添加',
      items: [
        { name: 'file', label: '文件', en: 'file', desc: '上传或附加文件', icon: 'file' },
        { name: 'goal', label: '目标', en: 'goal', desc: '设置或查看长期任务目标', icon: 'build' },
        { name: 'plan', label: '计划', en: 'plan', desc: '进入或退出计划模式', icon: 'list' },
        { name: 'feedback', label: '反馈', en: 'feedback', desc: '发送关于当前会话的反馈', icon: 'profile' },
      ],
    },
    {
      group: '指令',
      items: [
        { name: 'compact', label: '压缩', en: 'compact', desc: '压缩以上对话内容', icon: 'list' },
        { name: 'permission', label: '权限', en: 'permission', desc: '切换权限预设（沙箱模式与审批策略）', icon: 'shield' },
        { name: 'model', label: '模型', en: 'model', desc: '选择本会话使用的模型', icon: 'model' },
        { name: 'export', label: '下载日志', en: 'export', desc: '将当前会话内容导出为文件', icon: 'download' },
      ],
    },
  ];

  const addMenu = document.createElement('div');
  addMenu.className = 'add-menu';
  addMenu.hidden = true;
  addMenu.innerHTML = ADD_MENU.map(
    (g) => `<div class="add-group">
      <div class="add-group-title">${g.group}</div>
      ${g.items.map(
        (it) => `<div class="add-item" data-cmd="${it.name}">
          ${icon(it.icon as 'list', 15)}
          <span class="add-label">${it.label}</span>
          <span class="add-en">${it.en}</span>
          <span class="add-desc">${it.desc}</span>
        </div>`,
      ).join('')}
    </div>`,
  ).join('');
  const composer = stage.querySelector<HTMLElement>('.composer')!;
  const textarea = composer.querySelector('textarea')!;
  composer.insertBefore(addMenu, textarea);   // 菜单在输入框上方，占文档流不浮层

  // 浮在输入框上方：淡入上移出现，淡出下移收起（不挤压布局）
  let addMenuAnimTimer: number | undefined;

  function openAddMenu(): void {
    window.clearTimeout(addMenuAnimTimer);
    // 高度不能超过输入框上方的可视空间，超出就内部滚动
    const composerRect = composer.getBoundingClientRect();
    addMenu.style.maxHeight = `${Math.max(200, composerRect.top - 24)}px`;
    addMenu.style.overflowY = 'auto';
    addMenu.hidden = false;
    addMenu.classList.remove('closing');
  }

  function closeAddMenu(): void {
    if (addMenu.hidden) return;
    window.clearTimeout(addMenuAnimTimer);
    addMenu.classList.add('closing');
    addMenuAnimTimer = window.setTimeout(() => {
      addMenu.hidden = true;
      addMenu.classList.remove('closing');
    }, 150);
  }

  addBtn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    if (addMenu.hidden) openAddMenu(); else closeAddMenu();
  });
  addMenu.querySelectorAll('.add-item').forEach((el) => {
    el.addEventListener('click', () => {
      const name = el.getAttribute('data-cmd') ?? '';
      closeAddMenu();
      h.onCommand(name);
    });
  });
  document.addEventListener('mousedown', (ev) => {
    if (!addMenu.hidden && !addMenu.contains(ev.target as Node) && ev.target !== addBtn) {
      closeAddMenu();
    }
  });

  sendBtn.addEventListener('click', () => {
    if (busy) {
      h.onStop();          // 运行中：这个按钮是"停止"
      return;
    }
    const v = input.value;
    input.value = '';
    input.style.height = 'auto';
    h.onBuild(v, (modelSel?.value) || '');
  });
  input.addEventListener('keydown', (ev) => {
    // 运行中回车不触发按钮（否则会在打字时误停本轮）；要停请点按钮
    if (ev.key === 'Enter' && !ev.shiftKey && !busy) {
      ev.preventDefault();
      sendBtn.click();
    }
  });
  input.addEventListener('input', () => {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 200) + 'px';
  });

  return {
    el: stage,
    controls: {
      setBusy: (value) => {
        busy = value;
        renderSendButton();
      },
      setView,
      trajectoryHost: trajWrap,
      setStats: (groups) => {
        statsBar.innerHTML = groups
          .map((g) => `<span>${escapeHtml(g)}</span>`)
          .join('<span class="sep">|</span>');
      },
      setSessionTitle: (title) => {
        const text = title.trim() || '新会话';
        titleEl.textContent = text;
        titleEl.title = text;   // 太长时悬停可看全名
      },
      setModels: (models, selected) => {
        if (!modelSel || !models.length) return;
        const current = selected ?? modelSel.value;
        modelSel.innerHTML = models.map((m) => `<option>${escapeHtml(m)}</option>`).join('');
        modelSel.value = models.includes(current) ? current : models[0]!;
      },
      setPerm: (perm) => {
        if (permSel && perm) permSel.value = perm;
      },
      setReasoning: (level) => applyReasoning(level),
      setApprovals: (items) => {
        approvalItems = items;
        renderApprovals();
      },
      setAttachments: (items) => renderAttachments(items),
      clearInput: () => { input.value = ''; input.focus(); },
      input,
      console: consoleEl.controls,
    },
  };
}
