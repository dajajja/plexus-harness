import { renderSidebar, type SidebarHandlers } from './components/sidebar';
import { openConfirmDialog, openNameDialog, openNewSessionDialog } from './components/session-dialog';
import { loadAppState, saveAppState } from './store';
import { renderStage, type StageHandlers, type StageControls, type StageTab } from './components/stage';
import { renderRecords } from './views/records';
import { renderSettings } from './views/settings';
import { createDesktopPet } from './components/desktop-pet';
import { renderTrajectory } from './views/trajectory';
import { computeSessionStats, formatStatsGroups } from './stats';
import { escapeHtml } from './markdown';
import {
  appendSessionEvents,
  createSession,
  decideApproval,
  deleteSession,
  isBackendStale,
  isBackendUp,
  listApprovals,
  listSessions,
  fetchModels,
  loadSession,
  renameSession,
  resetHealth,
  runBuild,
  isAuthRequired,
  setAuthToken,
  withAuth,
} from './api';
import {
  DEFAULT_SETTINGS,
  DEFAULT_REASONING,
  type ReasoningLevel,
  type ApprovalItem,
  type Attachment,
  type RunEvent,
  type RunRecord,
  type Session,
  type Settings,
  getModels,
  setAvailableModels,
  PERMS,
} from './types';

type View = 'build' | 'records' | 'settings';

const LS_KEY = 'plexus.settings';
/** UI 偏好单独存：设置页保存时会整份重建 Settings，放里面会被覆盖掉 */
const UI_KEY = 'plexus.ui.v1';

interface UiState {
  /** 左侧栏是否收起成窄轨 */
  sidebarCollapsed: boolean;
}

function loadUiState(): UiState {
  try {
    const raw = localStorage.getItem(UI_KEY);
    if (raw) return { sidebarCollapsed: false, ...(JSON.parse(raw) as Partial<UiState>) };
  } catch {
    /* 坏数据就回默认 */
  }
  return { sidebarCollapsed: false };
}

function saveUiState(ui: UiState): void {
  try {
    localStorage.setItem(UI_KEY, JSON.stringify(ui));
  } catch {
    /* 存储不可用：本次会话内仍然生效 */
  }
}

export function createApp(root: HTMLElement): void {
  // ---------- 状态 ----------
  let settings: Settings = loadSettings();
  // 先把 token 灌进 api 层，后续所有请求自动带 Authorization
  setAuthToken(settings.apiToken);
  let model = settings.defaultModel;
  // 当前权限级别：由 composer 的权限下拉控制，随每次请求发给后端真实生效
  let perm = settings.defaultPerm;
  // 当前推理等级：由 composer 的紫色滑杆控制，随每次请求发给后端
  let reasoning: ReasoningLevel = DEFAULT_REASONING;
  // 待发送附件：上传成功后先挂在这里，点发送时随请求一起提交（图片直达模型）
  let pendingAttachments: Attachment[] = [];
  // 启动先读本地状态：会话头 + 事件日志（DSH 的模型：日志即真相，视图是重放出来的投影）
  const persisted = loadAppState();
  let records: RunRecord[] = persisted?.records ?? [];
  let sessions: Session[] = persisted && persisted.sessions.length
    ? persisted.sessions.map((s) => ({ ...s, active: false }))
    : [{ id: 's' + Date.now(), title: 'Plexus Harness', active: false, events: [] }];
  const restoredActive = persisted?.activeId && sessions.some((s) => s.id === persisted.activeId)
    ? persisted.activeId
    : sessions[0]!.id;
  sessions.forEach((s) => { s.active = s.id === restoredActive; });
  let running = false;
  let stopFlag = false;
  /** 当前这一轮的请求控制器：点"停止"时中断它 */
  let runAbort: AbortController | null = null;
  /** 审批请求独立排队处理：不能 await 在 SSE 循环里，否则后续事件会被弹窗卡住 */
  type QueuedApproval = { id: string; question: string; detail?: string; tool?: string };
  const approvalQueue: QueuedApproval[] = [];
  /** 已进入队列/弹窗的审批 id：SSE 与 /api/approvals 可能报同一条，按 id 去重 */
  const knownApprovals = new Set<string>();
  let approvalBusy = false;
  let closeApprovalDialog: (() => void) | null = null;
  let currentApproval: {
    id: string;
    finish: (decision: 'allowed' | 'denied', notify: boolean) => void;
  } | null = null;

  applyTheme(settings.theme);
  const ui = loadUiState();
  root.classList.toggle('side-collapsed', ui.sidebarCollapsed);

  // ---------- toast ----------
  const toastEl = document.createElement('div');
  toastEl.id = 'toast';
  root.appendChild(toastEl);
  let toastTimer: number | undefined;
  function toast(msg: string): void {
    toastEl.textContent = msg;
    toastEl.classList.add('show');
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => toastEl.classList.remove('show'), 2000);
  }

  // ---------- 桌宠（蜘蛛）：浮动挂件，设置里可开关/调大小 ----------
  const pet = createDesktopPet(settings.pet ?? { enabled: true, size: 120 }, {
    onConfigChange: (c) => {
      settings = { ...settings, pet: c };
      saveSettings(settings);
    },
  });
  root.appendChild(pet.el);

  /** 把会话日志与记录写回本地（日志只追加，已写下的历史不改写） */
  function persist(): void {
    const ok = saveAppState({
      activeId: sessions.find((x) => x.active)?.id ?? null,
      sessions: sessions.map((s) => ({ id: s.id, title: s.title, at: s.at, events: s.events })),
      records,
    });
    if (!ok) toast('本地存储写入失败（可能已满）：这次的内容没能保存');
  }

  // ---------- 构建区 ----------
  let stageControls: StageControls;
  /** 当前主区视图：对话 or 轨迹 */
  let activeTab: StageTab = '对话';

  /** 当前会话的事件日志（轨迹视图的数据源） */
  function activeEvents(): RunEvent[] {
    return sessions.find((x) => x.active)?.events ?? [];
  }

  /** 底部状态栏：轮次/步数/耗时/首 token/字符数，全部现算 */
  function refreshStats(): void {
    stageControls.setStats(formatStatsGroups(computeSessionStats(activeEvents())));
  }

  /** 用当前会话的日志重画轨迹视图 */
  function refreshTrajectory(): void {
    if (activeTab !== '轨迹') return;
    const title = sessions.find((x) => x.active)?.title ?? '';
    const host = stageControls.trajectoryHost;
    host.innerHTML = '';                      // 用最朴素的换法，兼容性最好
    host.appendChild(renderTrajectory(activeEvents(), { title }));
  }

  const stageHandlers: StageHandlers = {
    onModelChange: (m) => {
      model = m;
      toast(`已选择模型：${m}`);
    },
    onModeChange: (m) => toast(`已选择模式：${m}`),
    onPermChange: (p) => {
      perm = p;
      toast(`已选择权限：${p}`);
    },
    onReasoningChange: (lv) => {
      reasoning = lv;
      toast(`推理等级：${lv}`);
    },
    onAdd: () => toast('新增工具面板（演示）'),
    onCommand: handleCommand,
    onStop: () => {
      stopFlag = true;
      running = false;
      clearApprovals();    // 关掉当前弹窗并丢弃排队项；服务端 abort 后会统一按拒绝收尾
      runAbort?.abort();   // 中断请求本身（服务端会在 finally 里把这一轮收尾）
      toast('已停止本轮');
    },
    onExport: exportTrace,
    onBuild: runBuildTask,
    onRemoveAttachment: (idx) => {
      if (idx < 0 || idx >= pendingAttachments.length) return;
      pendingAttachments.splice(idx, 1);
      stageControls.setAttachments(pendingAttachments);
    },
    onTabChange: (tab) => {
      activeTab = tab;
      refreshTrajectory();
    },
  };

  const { el: stage, controls } = renderStage(stageHandlers);
  stageControls = controls;

  /** 通用小选择器：在屏幕下方弹一个列表，点选后回调 */
  function picker(title: string, options: { value: string; label: string }[], current: string, onPick: (v: string) => void): void {
    const mask = document.createElement('div');
    mask.className = 'modal-mask';
    mask.style.zIndex = '70';
    mask.innerHTML = `
      <div class="modal" style="max-width: 360px;">
        <div class="modal-title">${title}</div>
        <div class="picker-list">
          ${options.map((o) => `
            <div class="picker-item${o.value === current ? ' on' : ''}" data-v="${o.value}">
              <span>${o.label}</span>${o.value === current ? '<span class="picker-check">✓</span>' : ''}
            </div>`).join('')}
        </div>
      </div>`;
    document.body.appendChild(mask);
    const close = () => mask.remove();
    mask.addEventListener('mousedown', (e) => { if (e.target === mask) close(); });
    mask.querySelectorAll('.picker-item').forEach((el) => {
      el.addEventListener('click', () => {
        const v = el.getAttribute('data-v') ?? '';
        close();
        onPick(v);
      });
    });
  }

  function handleCommand(name: string): void {
    switch (name) {
      case 'plan': {
        // 计划模式开关（简单实现：在输入框前加一个标记，后续发请求时带上）
        const active = stage.classList.toggle('plan-mode');
        toast(active ? '计划模式已开启：将先生成计划再执行' : '计划模式已关闭');
        break;
      }
      case 'model': {
        const models = getModels();
        picker('选择模型', models.map((m) => ({ value: m, label: m })), model, (v) => {
          model = v;
          stageControls.setModels(models, v);
          toast(`已切换模型：${v}`);
        });
        return;   // picker 自己处理关闭，不清空输入框
      }
      case 'permission': {
        picker('选择权限', PERMS.map((p) => ({ value: p, label: p })), perm, (v) => {
          perm = v;
          stageControls.setPerm(v);
          toast(`权限已切换：${v}`);
        });
        return;
      }
      case 'compact': {
        const cur = sessions.find((x) => x.active);
        if (cur && cur.events.length > 20) {
          const dropped = cur.events.length - 20;
          cur.events = cur.events.slice(-20);
          persist();
          toast(`已压缩历史：丢弃最早 ${dropped} 条事件，保留最近 20 条`);
        } else {
          toast('历史已经很短，无需压缩');
        }
        break;
      }
      case 'export':
        exportTrace();
        break;
      case 'feedback': {
        openNameDialog({
          title: '发送反馈',
          sub: '描述你遇到的问题或建议，我们会记录下来。',
          confirmLabel: '提交',
          onConfirm: (text) => {
            console.log('[feedback]', text);
            toast('反馈已提交，感谢！');
          },
        });
        return;
      }
      case 'goal': {
        openNameDialog({
          title: '设定目标',
          sub: '描述本次会话想达成的目标，智能体会记住它。',
          confirmLabel: '保存',
          onConfirm: (text) => {
            const cur = sessions.find((x) => x.active);
            if (cur) { cur.title = text; refreshSidebar(); }
            toast(`目标已设定：${text}`);
          },
        });
        return;
      }
      case 'file': {
        // 选文件 → 真上传到后端 uploads/ → 挂成待发送附件，随下一条消息直达模型
        const fi = document.createElement('input');
        fi.type = 'file';
        fi.onchange = async () => {
          const f = fi.files?.[0];
          if (!f) return;
          toast(`正在上传 ${f.name}…`);
          try {
            const fd = new FormData();
            fd.append('file', f);
            const res = await fetch(`${settings.apiBase}/api/upload`, withAuth({ method: 'POST', body: fd }));
            if (!res.ok) throw new Error(`后端返回 ${res.status}`);
            const data = await res.json() as {
              path: string; name: string; size: number; kind?: Attachment['kind'];
            };
            pendingAttachments.push({
              path: data.path,
              name: data.name,
              size: data.size,
              kind: data.kind,
            });
            stageControls.setAttachments(pendingAttachments);
            toast(`已添加附件：${data.name}`);
          } catch (err) {
            toast(`上传失败：${String(err)}`);
          }
        };
        fi.click();
        return;
      }
      case 'help':
        toast('命令：/plan /model /permission /compact /export /goal /feedback');
        break;
      default:
        toast(`命令 /${name}`);
    }
    stageControls.clearInput();
  }

  /**
   * 工具执行前的审批弹窗：确认 → allowed，取消/Esc/点遮罩 → denied。
   * 审批在独立队列里串行处理，SSE 循环只负责入队，不阻塞读取。
   */
  function syncApprovalBadge(): void {
    const items: ApprovalItem[] = [];
    if (currentApproval) {
      const q = approvalQueue.find((x) => x.id === currentApproval!.id);
      items.push({ id: currentApproval.id, question: q?.question ?? '等待确认', tool: q?.tool });
    }
    for (const q of approvalQueue) {
      if (currentApproval && q.id === currentApproval.id) continue;
      items.push({ id: q.id, question: q.question, tool: q.tool });
    }
    stageControls?.setApprovals(items);
  }

  function enqueueApproval(id: string, question: string, detail?: string, tool?: string): void {
    if (knownApprovals.has(id)) return;
    knownApprovals.add(id);
    approvalQueue.push({ id, question, detail, tool });
    syncApprovalBadge();
    void pumpApprovals();
  }

  function pumpApprovals(): void {
    if (approvalBusy) return;
    approvalBusy = true;
    void (async () => {
      try {
        while (approvalQueue.length && !stopFlag) {
          const item = approvalQueue.shift()!;
          await new Promise<void>((resolve) => {
            let settled = false;
            const finish = (decision: 'allowed' | 'denied', notify: boolean): void => {
              if (settled) return;
              settled = true;
              const close = closeApprovalDialog;
              closeApprovalDialog = null;
              currentApproval = null;
              knownApprovals.delete(item.id);
              close?.();
              syncApprovalBadge();
              if (!notify) {
                resolve();
                return;
              }
              void decideApproval(settings, item.id, decision)
                .catch((err) => toast(`提交审批结果失败：${String(err)}`))
                .finally(resolve);
            };
            currentApproval = { id: item.id, finish };
            syncApprovalBadge();
            closeApprovalDialog = openConfirmDialog({
              title: '需要你确认',
              // 参数来自模型输出，必须转义后再拼进弹窗的 HTML
              message: `${escapeHtml(item.question)}<br><br>参数：<code>${escapeHtml(item.detail || '（无）')}</code>`,
              confirmLabel: '允许执行',
              onConfirm: () => finish('allowed', true),
              onCancel: () => finish('denied', true),
            });
          });
        }
      } finally {
        approvalBusy = false;
        // 一轮结束后又有新审批入队（极端竞态）：补一次调度
        if (approvalQueue.length && !stopFlag) void pumpApprovals();
      }
    })();
  }

  /** 停止 / 本轮结束时清空审批：当前弹窗按本地拒绝关闭，不再发 HTTP。 */
  function clearApprovals(): void {
    approvalQueue.length = 0;
    knownApprovals.clear();
    currentApproval?.finish('denied', false);
    syncApprovalBadge();
  }

  async function runBuildTask(text: string, _m: string): Promise<void> {
    const trimmed = text.trim();
    // 纯附件（比如只发一张图）也允许发送
    const atts = pendingAttachments.slice();
    if (!trimmed && !atts.length) {
      toast('请先描述要构建的内容，或添加附件');
      stageControls.input.focus();
      return;
    }
    if (running) return;

    const rec: RunRecord = {
      id: `r${Date.now()}`,
      input: trimmed,
      model,
      status: 'running',
      events: [],
      at: Date.now(),
    };
    records.push(rec);
    running = true;
    stopFlag = false;

    stageControls.setBusy(true);
    stageControls.console.setRunning(true);

    // 兜底：任何路径把会话清空/取消选中了，这里补一个，别让发送按钮直接崩
    let activeSession = sessions.find((x) => x.active);
    if (!activeSession) {
      activeSession = { id: 's' + Date.now(), title: 'Plexus Harness', at: Date.now(), active: true, events: [] };
      sessions.forEach((x) => { x.active = false; });
      sessions.push(activeSession);
      refreshSidebar();
    }
    // 用户消息也进事件日志（对齐 DSH：日志里 user/message 与模型侧事件同源），
    // 这样刷新后重放日志能把"我问过什么"一起恢复。
    const userEv: RunEvent = {
      kind: 'user',
      text: trimmed,
      step: 0,
      time: Date.now(),
      ...(atts.length ? { attachments: atts } : {}),
    };
    stageControls.console.append(userEv);
    rec.events.push(userEv);
    activeSession.events.push(userEv);
    // 附件已随本条消息提交，清空 composer chips，避免下一条重复发送
    pendingAttachments = [];
    stageControls.setAttachments([]);
    refreshStats();
    persist();

    runAbort = new AbortController();
    const signal = runAbort.signal;
    let sawEnd = false;   // 有没有收到服务端的结束信号
    try {
      for await (const ev of runBuild(trimmed, model, settings, activeSession.id, signal, perm, reasoning,
        (activeSession as any).workDir, atts)) {
        if (stopFlag) {
          rec.status = 'stopped';
          break;
        }
        // 本地也盖时间戳（服务端日志自带 time；离线时只能靠前端这一刻）
        const stamped: RunEvent = ev.time === undefined ? { ...ev, time: Date.now() } : ev;
        // 审批请求是瞬时事件：只弹窗，不写进会话日志（刷新后不该再弹一次）
        if (stamped.kind === 'approval_request') {
          if (stamped.approval_id) {
            enqueueApproval(stamped.approval_id, stamped.text, stamped.detail);
          }
          continue;
        }
        stageControls.console.append(stamped);
        rec.events.push(stamped);
        activeSession.events.push(stamped);
        refreshStats();   // 边跑边更新状态栏
        if (stamped.kind === 'end') {
          sawEnd = true;
          rec.status = 'done';
        }
      }
    } catch (err) {
      const aborted = stopFlag || (err as Error)?.name === 'AbortError';
      if (aborted) {
        // 用户主动停止：不算错误，也不写 error 事件
        rec.status = 'stopped';
      } else {
        rec.status = 'error';
        const ev: RunEvent = { kind: 'error', text: `运行出错：${String(err)}`, time: Date.now() };
        stageControls.console.append(ev);
        rec.events.push(ev);
        activeSession.events.push(ev);
      }
    }

    // 流结束 / 中断后不留下过期审批弹窗或排队项
    clearApprovals();

    if (!sawEnd && !stopFlag) {
      // 流被掐断（服务端重启 / 网络断了）：本地把这一轮收尾并说明，
      // 不然界面就是"自己停了"，日志也停在半截。
      const notice: RunEvent = {
        kind: 'end',
        text: '',
        detail: '本轮没有收到结束信号（连接中断或服务端重启），已在本地收尾',
        time: Date.now(),
      };
      stageControls.console.append(notice);
      rec.events.push(notice);
      activeSession.events.push(notice);
      rec.status = 'stopped';
      toast('本轮被中断：没收到结束信号');
    }

    runAbort = null;
    running = false;
    stageControls.setBusy(false);
    stageControls.console.setRunning(false);
    persist();            // 一轮结束落盘（含本轮的 user/thinking/tool/assistant 事件）
    refreshTrajectory();  // 轨迹视图开着的话刷新一次（流式期间不逐条重画）
  }

  function exportTrace(): void {
    if (!records.length) {
      toast('暂无记录可导出');
      return;
    }
    const blob = new Blob([JSON.stringify(records, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `plexus-records-${Date.now()}.json`;
    a.click();
    URL.revokeObjectURL(url);
    toast('已导出运行轨迹 JSON');
  }

  // ---------- 窄图标 rail ----------
  /** 顶部条显示当前会话名（和左侧栏的选中项保持一致） */
  function syncStageTitle(): void {
    stageControls.setSessionTitle(sessions.find((x) => x.active)?.title ?? '新会话');
  }

  function refreshSidebar(): void {
    syncStageTitle();
    refreshStats();        // 状态栏跟着当前会话走
    refreshTrajectory();   // 切会话/改名/删除后，轨迹跟着当前的日志走
    root.querySelectorAll('.side').forEach((n) => n.remove());
    const sb = renderSidebar(sessions, sidebarHandlers, { collapsed: ui.sidebarCollapsed });
    root.insertBefore(sb, root.firstChild);
  }

  /** 收起 / 展开左侧栏，并记住这个偏好 */
  function toggleSidebar(): void {
    ui.sidebarCollapsed = !ui.sidebarCollapsed;
    root.classList.toggle('side-collapsed', ui.sidebarCollapsed);
    saveUiState(ui);
    refreshSidebar();   // 重画一次，让按钮的 title/aria 跟上状态
  }

  // ---------- 会话流程（在线以服务端日志为准，离线退回本地） ----------

  /**
   * 刷新页面 / 切回会话后，从后端补回仍在 pending 的审批。
   * approval_request 事件不写会话日志（否则每次重放都弹一次），所以只能走接口。
   */
  async function hydrateApprovals(sid: string): Promise<void> {
    try {
      const items = await listApprovals(settings, sid);
      for (const it of items) {
        enqueueApproval(it.id, it.question, JSON.stringify(it.args ?? {}), it.tool);
      }
    } catch {
      /* 旧后端没有 /api/approvals：忽略 */
    }
  }

  /** 切换会话：在线时从服务端读日志再重放 */
  async function selectSession(sid: string): Promise<void> {
    sessions.forEach((x) => (x.active = x.id === sid));
    refreshSidebar();
    stageControls.console.clear();
    const cur = sessions.find((x) => x.active);
    if (!cur) return;
    if (await isBackendUp(settings)) {
      try {
        const snap = await loadSession(settings, sid);
        cur.title = snap.header.title;
        cur.at = snap.header.createdAt;
        cur.events = snap.events;
        if (snap.repaired) toast('上次这个会话是中断的，已在日志里补上收尾');
      } catch (err) {
        toast(`读取服务端会话失败，先显示本地缓存：${String(err)}`);
      }
      void hydrateApprovals(sid);
    }
    cur.events.forEach((ev: RunEvent) => stageControls.console.append(ev));
    refreshSidebar();
    persist();   // 记住这次选中的会话，刷新后还停在这里
  }

  /** 新建会话：在线时由服务端分配 id，离线用本地 id */
  async function createNewSession(title: string, workDir?: string): Promise<void> {
    let id = 's' + Date.now();
    let at = Date.now();
    if (await isBackendUp(settings)) {
      try {
        const header = await createSession(settings, title);
        id = header.id;
        at = header.createdAt;
      } catch (err) {
        toast(`服务端建会话失败，先存本地：${String(err)}`);
      }
    }
    sessions.forEach((x) => (x.active = false));
    const sess: any = { id, title, at, active: true, events: [] };
    if (workDir) sess.workDir = workDir;
    sessions.push(sess);
    stageControls.console.clear();
    stageControls.clearInput();
    refreshSidebar();
    persist();
    toast(`已新建会话「${title}」${workDir ? `（工作目录：${workDir}）` : ''}`);
  }

  /** 改名：弹输入框，成功后同步服务端 */
  function renameSessionFlow(sid: string): void {
    const target = sessions.find((x) => x.id === sid);
    if (!target) return;
    const previous = target.title;
    openNameDialog({
      title: '重命名会话',
      sub: '改一个更好认的昵称。',
      confirmLabel: '保存',
      defaultValue: previous,
      taken: (name) => sessions.some((s) => s.id !== sid && s.title === name),
      onConfirm: (name) => {
        target.title = name;
        refreshSidebar();
        persist();
        toast(`已改名为「${name}」`);
        void (async () => {
          if (!(await isBackendUp(settings))) return;
          try {
            await renameSession(settings, sid, name);
          } catch (err) {
            toast(`服务端改名失败：${String(err)}`);
          }
        })();
      },
    });
  }

  /** 删除：确认后本地与服务端一起删 */
  function deleteSessionFlow(sid: string): void {
    const target = sessions.find((x) => x.id === sid);
    if (!target) return;
    openConfirmDialog({
      title: '删除会话',
      message: `确定删除「${target.title}」吗？它的对话日志会一起删掉，无法恢复。`,
      confirmLabel: '删除',
      danger: true,
      onConfirm: () => {
        sessions = sessions.filter((x) => x.id !== sid);
        if (!sessions.length) {
          sessions = [{ id: 's' + Date.now(), title: 'Plexus Harness', active: true, events: [] }];
        } else if (!sessions.some((x) => x.active)) {
          sessions[0]!.active = true;
        }
        stageControls.console.clear();
        sessions.find((x) => x.active)?.events.forEach((ev: RunEvent) => stageControls.console.append(ev));
        refreshSidebar();
        persist();
        toast(`已删除「${target.title}」`);
        void (async () => {
          if (!(await isBackendUp(settings))) return;
          try {
            await deleteSession(settings, sid);
          } catch (err) {
            toast(`服务端删除失败：${String(err)}`);
          }
        })();
      },
    });
  }

  /**
   * 启动时与后端对齐：
   * 本地独有的会话先迁到服务端（沿用同一个 id，thread 记忆不丢），然后列表以服务端为准。
   */
  async function hydrateFromBackend(): Promise<void> {
    if (!(await isBackendUp(settings))) return;   // 离线：保持纯本地模式
    if (isBackendStale()) {
      // 旧后端没有会话日志接口：会话仍在本地，但耗时这类统计会不准。
      // 直接跳过同步 —— 否则接下来的 404 会把这个提示覆盖掉。
      toast('后端是旧版本：请重启 backend（python main.py）后刷新，耗时统计才准');
      return;
    }
    try {
      const remote = await listSessions(settings);
      const remoteIds = new Set(remote.map((h) => h.id));
      // 只迁"有内容"的本地会话：空会话没有可迁的历史，服务端会在第一次 /api/run 时懒建（同一个 id）
      for (const local of sessions) {
        if (remoteIds.has(local.id) || !local.events.length) continue;
        try {
          await createSession(settings, local.title, local.id);
          await appendSessionEvents(settings, local.id, local.events);
        } catch (err) {
          toast(`会话「${local.title}」迁移失败：${String(err)}`);
        }
      }
      const merged: Session[] = (await listSessions(settings)).map((h) => {
        const local = sessions.find((x) => x.id === h.id);
        return { id: h.id, title: h.title, at: h.createdAt, active: false, events: local?.events ?? [] };
      });
      for (const local of sessions) {
        if (!merged.some((x) => x.id === local.id) && local.events.length) merged.push(local);
      }
      // 本地本来没有状态（第一次打开）→ 直接续上服务端最近的那个会话（DSH 也是恢复最近会话）
      if (!merged.length) {
        // 服务端一个会话都没有、本地也没有"有内容"的会话：留一个空的，
        // 否则 sessions 为空，接着发消息就会炸（activeSession undefined）
        merged.push({ id: 's' + Date.now(), title: 'Plexus Harness', at: Date.now(), active: true, events: [] });
      }
      // 选中项必须真的在合并后的列表里（否则会出现"没有任何会话被选中"，
      // 侧栏一个都不高亮，发送时又临时补一个，日志就写串了）
      const previousActive = sessions.find((x) => x.active)?.id;
      const activeId = (!persisted && remote.length) || !previousActive
        || !merged.some((s) => s.id === previousActive)
        ? merged[0]!.id
        : previousActive;
      sessions = merged;
      await selectSession(activeId);
    } catch (err) {
      toast(`会话同步失败：${String(err)}`);
    }
  }

  /** 与后端对齐模型列表：下拉框只显示真实可用模型，默认选中项也跟着后端走 */
  async function hydrateModels(): Promise<void> {
    if (!(await isBackendUp(settings))) return;
    try {
      const { models, default: def } = await fetchModels(settings);
      if (!models.length) return;
      setAvailableModels(models);
      stageControls.setModels(models, model);
      if (!models.includes(model)) {
        model = models.includes(def) ? def : models[0]!;
        settings = { ...settings, defaultModel: model };
        saveSettings(settings);
      }
    } catch {
      /* 拉不到就保持兜底列表 */
    }
  }

  const sidebarHandlers: SidebarHandlers = {
    onToggleSidebar: () => toggleSidebar(),
    onNewSession: () => {
      // 先弹窗问昵称，再建会话
      openNewSessionDialog({
        taken: (name) => sessions.some((s) => s.title === name),
        onConfirm: (name, workDir) => { void createNewSession(name, workDir); },
      });
    },
    onSelectSession: (sid: string) => { void selectSession(sid); },
    onRenameSession: (sid: string) => renameSessionFlow(sid),
    onDeleteSession: (sid: string) => deleteSessionFlow(sid),
    onAction: (label) => {
      if (label === '设置') switchView('settings');
      else if (label === '记录') switchView('records');
      else if (label === '搜索') toast('搜索会话（演示）');
      else toast(`${label}（演示）`);
    },
  };
  const sidebar = renderSidebar(sessions, sidebarHandlers, { collapsed: ui.sidebarCollapsed });
  syncStageTitle();
  refreshStats();

  // ---------- 视图路由 ----------
  const workspace = document.createElement('main');
  workspace.className = 'workspace';

  function switchView(next: View): void {
    workspace.querySelectorAll(':scope > .view-host').forEach((n) => n.remove());
    const host = document.createElement('div');
    host.className = 'view-host';
    if (next === 'build') {
      host.appendChild(stage);
    } else if (next === 'records') {
      host.appendChild(renderRecords(records));
    } else {
      host.appendChild(
        renderSettings(settings, {
          onClose: () => switchView('build'),
          onSave: async (s) => {
            settings = s;
            saveSettings(s);
            // token 改了要立刻生效，否则后续请求还是旧凭据
            setAuthToken(s.apiToken);
            pet.setConfig(s.pet ?? { enabled: true, size: 120 });
            applyTheme(s.theme);
            perm = s.defaultPerm;
            stageControls.setPerm(perm);
            resetHealth();
            // 保存模型配置后，重新从后端拉模型列表，同步对话框旁的下拉
            await hydrateModels();
            toast('设置已保存');
            switchView('build');
          },
        }),
      );
    }
    workspace.appendChild(host);
  }

  switchView('build');

  // 崩溃修复（对齐 DSH：崩在半途的 turn 不截断，而是补一条收尾事件把日志配平）
  // 刷新发生在模型还在跑的时候，日志会停在没有 end 的位置，这里补上收尾并落盘。
  let repaired = 0;
  sessions.forEach((s) => {
    const last = s.events[s.events.length - 1];
    if (last && last.kind !== 'end') {
      s.events.push({ kind: 'end', text: '', step: last.step ?? 0, time: Date.now() });
      repaired += 1;
    }
  });
  records.forEach((r) => { if (r.status === 'running') r.status = 'stopped'; });

  // 启动即回放当前会话的事件日志，重建对话（对齐 DSH：视图是日志的投影）
  sessions.find((x) => x.active)?.events.forEach((ev) => stageControls.console.append(ev));
  if (repaired > 0) {
    persist();
    toast(`已恢复 ${repaired} 个未结束的会话`);
  }

  // 与后端对齐：在线时列表与日志以服务端为准，模型下拉对齐真实模型，离线就保持本地模式
  stageControls.setPerm(perm);   // 权限下拉对齐设置里的默认权限
  stageControls.setReasoning(reasoning);  // 推理等级 chip 对齐当前值

  void hydrateFromBackend();
  void hydrateModels();

  root.appendChild(sidebar);
  root.appendChild(workspace);
}

// ---------- 设置持久化 ----------
function loadSettings(): Settings {
  try {
    const raw = localStorage.getItem(LS_KEY);
    if (raw) return { ...DEFAULT_SETTINGS, ...JSON.parse(raw) };
  } catch {
    /* ignore */
  }
  return { ...DEFAULT_SETTINGS };
}
function saveSettings(s: Settings): void {
  localStorage.setItem(LS_KEY, JSON.stringify(s));
}
function applyTheme(theme: 'light' | 'dark'): void {
  document.body.setAttribute('data-theme', theme);
}
