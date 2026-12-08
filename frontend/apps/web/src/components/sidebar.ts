import { icon } from '../icons';
import { escapeHtml } from '../markdown';
import type { Session } from '../types';

export interface SidebarHandlers {
  onNewSession: () => void;
  /** 收起 / 展开侧栏 */
  onToggleSidebar: () => void;
  onSelectSession: (id: string) => void;
  /** 改名（弹窗在 app 层弹，这里只报事件） */
  onRenameSession: (id: string) => void;
  /** 删除（同上，确认弹窗在 app 层） */
  onDeleteSession: (id: string) => void;
  onAction: (label: string) => void;
}

/** 工具栏 UI 状态：搜索 / 过滤 / 排序（模块级，重渲染后保留） */
let searchOpen = false;
let searchQuery = '';
let filterOpen = false;
let scope: 'all' | 'active' = 'all';
let sort: 'default' | 'recent' | 'name' = 'default';

/** 客户端过滤 + 排序会话列表 */
function visibleSessions(sessions: Session[]): Session[] {
  const q = searchQuery.trim().toLowerCase();
  let list = sessions;
  if (scope === 'active') list = list.filter((s) => s.active);
  if (q) list = list.filter((s) => s.title.toLowerCase().includes(q));
  if (sort === 'recent') {
    list = [...list].sort((a, b) => (b.at ?? 0) - (a.at ?? 0));
  } else if (sort === 'name') {
    list = [...list].sort((a, b) => a.title.localeCompare(b.title, 'zh'));
  }
  return list;
}

/**
 * 宽侧边栏（对齐 DeepSeek Harness）：
 * 顶部 brand（logo + plexus HARNESS + 折叠），新会话大按钮，
 * 工作区标题 + 搜索/过滤/新建，下面会话列表（悬停出现「改名 / 删除」），底部设置。
 */
export function renderSidebar(
  sessions: Session[],
  h: SidebarHandlers,
  ui: { collapsed?: boolean } = {},
): HTMLElement {
  const aside = document.createElement('aside');
  aside.className = 'side';
  const collapsed = ui.collapsed === true;

  // 会话列表由 renderList() 动态渲染（搜索/过滤后要就地重画）
  const itemHtml = (s: Session) => `
    <div class="proj-row">
      <button class="proj ${s.active ? 'active' : ''}" data-sid="${escapeHtml(s.id)}" title="${escapeHtml(s.title)}">
        ${icon('folder', 16)}<span>${escapeHtml(s.title)}</span>
      </button>
      <span class="proj-acts">
        <button class="pact" data-rename="${escapeHtml(s.id)}" title="重命名会话">改名</button>
        <button class="pact danger" data-del="${escapeHtml(s.id)}" title="删除会话">删除</button>
      </span>
    </div>`;

  const emptyHtml = `<div class="proj-empty">没有匹配的会话</div>`;

  aside.innerHTML = `
    <div class="side-brand">
      <img class="side-logo" src="${import.meta.env.BASE_URL}plexus-logo-black.png" alt="Plexus">
      <span class="side-name">plexus<span class="harness-tag">HARNESS</span></span>
      <button class="side-collapse" type="button"
              title="${collapsed ? '展开侧栏' : '收起侧栏'}"
              aria-label="${collapsed ? '展开侧栏' : '收起侧栏'}"
              aria-expanded="${collapsed ? 'false' : 'true'}">${icon('collapse', 18)}</button>
    </div>

    <button class="new-session" data-act="new">
      ${icon('plus', 16)}<span>新会话</span>
    </button>

    <div class="workspace-head">
      <span class="workspace-label">工作区</span>
      <span class="workspace-tools">
        <button class="wtool" data-act="search" title="搜索" aria-label="搜索">${icon('search', 16)}</button>
        <button class="wtool ${scope !== 'all' || sort !== 'default' ? 'on' : ''}" data-act="filter" title="过滤" aria-label="过滤">${icon('filter', 16)}</button>
        <button class="wtool" data-act="新建" title="新建项目">${icon('folder', 16)}</button>
      </span>
      <div class="filter-pop" ${filterOpen ? '' : 'hidden'}>
        <div class="filter-group">
          <span class="filter-label">范围</span>
          <button class="filter-opt ${scope === 'all' ? 'on' : ''}" data-scope="all">全部</button>
          <button class="filter-opt ${scope === 'active' ? 'on' : ''}" data-scope="active">仅活跃</button>
        </div>
        <div class="filter-group">
          <span class="filter-label">排序</span>
          <button class="filter-opt ${sort === 'default' ? 'on' : ''}" data-sort="default">默认顺序</button>
          <button class="filter-opt ${sort === 'recent' ? 'on' : ''}" data-sort="recent">最近创建</button>
          <button class="filter-opt ${sort === 'name' ? 'on' : ''}" data-sort="name">按名称</button>
        </div>
      </div>
    </div>

    <div class="side-search" ${searchOpen ? '' : 'hidden'}>
      <input class="side-search-input" type="text" placeholder="搜索会话…" value="${escapeHtml(searchQuery)}" />
      <button class="side-search-clear" type="button" title="清除并关闭" aria-label="清除并关闭">×</button>
    </div>

    <div class="proj-list"></div>

    <div class="side-foot">
      <button class="foot-item" data-act="设置">${icon('settings', 16)}<span>设置</span></button>
    </div>
  `;

  aside.querySelector('[data-act="new"]')!.addEventListener('click', h.onNewSession);
  aside.querySelector('.side-collapse')!.addEventListener('click', h.onToggleSidebar);

  // ---------- 会话列表（含搜索/过滤后的空态） ----------
  const projList = aside.querySelector<HTMLElement>('.proj-list')!;
  function bindProj(container: HTMLElement): void {
    container.querySelectorAll('[data-sid]').forEach((el) => {
      const sid = el.getAttribute('data-sid')!;
      el.addEventListener('click', () => h.onSelectSession(sid));
      // 双击标题也能改名（和悬停按钮等价）
      el.addEventListener('dblclick', () => h.onRenameSession(sid));
    });
    container.querySelectorAll('[data-rename]').forEach((el) => {
      el.addEventListener('click', (ev) => {
        ev.stopPropagation();
        h.onRenameSession(el.getAttribute('data-rename')!);
      });
    });
    container.querySelectorAll('[data-del]').forEach((el) => {
      el.addEventListener('click', (ev) => {
        ev.stopPropagation();
        h.onDeleteSession(el.getAttribute('data-del')!);
      });
    });
  }
  function renderList(): void {
    const list = visibleSessions(sessions);
    projList.innerHTML = list.length
      ? list.map(itemHtml).join('')
      : (searchQuery.trim() || scope !== 'all') ? emptyHtml
        : `<div class="proj-row"><button class="proj active">${icon('folder', 16)}<span>Plexus Harness</span></button></div>`;
    bindProj(projList);
  }
  renderList();

  // ---------- 搜索 ----------
  const searchRow = aside.querySelector<HTMLElement>('.side-search')!;
  const searchInput = aside.querySelector<HTMLInputElement>('.side-search-input')!;
  const searchBtn = aside.querySelector<HTMLButtonElement>('[data-act="search"]')!;
  searchBtn.classList.toggle('on', searchOpen);
  searchBtn.addEventListener('click', () => {
    searchOpen = !searchOpen;
    searchRow.hidden = !searchOpen;
    searchBtn.classList.toggle('on', searchOpen);
    if (searchOpen) {
      searchInput.focus();
    } else {
      searchQuery = '';
      searchInput.value = '';
      renderList();
    }
  });
  searchInput.addEventListener('input', () => {
    searchQuery = searchInput.value;
    renderList();
  });
  searchInput.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') searchBtn.click();
  });
  aside.querySelector('.side-search-clear')!.addEventListener('click', () => {
    if (searchQuery) {
      searchQuery = '';
      searchInput.value = '';
      renderList();
      searchInput.focus();
    } else {
      searchBtn.click();   // 已为空：直接关闭搜索行
    }
  });

  // ---------- 过滤 / 排序 ----------
  const filterBtn = aside.querySelector<HTMLButtonElement>('[data-act="filter"]')!;
  const filterPop = aside.querySelector<HTMLElement>('.filter-pop')!;
  filterBtn.classList.toggle('on', filterOpen);
  filterBtn.addEventListener('click', (ev) => {
    ev.stopPropagation();
    filterOpen = !filterOpen;
    filterPop.hidden = !filterOpen;
    filterBtn.classList.toggle('on', filterOpen);
  });
  filterPop.addEventListener('click', (ev) => ev.stopPropagation());
  filterPop.querySelectorAll('.filter-opt').forEach((el) => {
    el.addEventListener('click', () => {
      const s = el.getAttribute('data-scope');
      const t = el.getAttribute('data-sort');
      if (s) scope = s as typeof scope;
      if (t) sort = t as typeof sort;
      filterPop.querySelectorAll('.filter-opt').forEach((o) => {
        const os = o.getAttribute('data-scope');
        const ot = o.getAttribute('data-sort');
        if (os) o.classList.toggle('on', os === scope);
        else if (ot) o.classList.toggle('on', ot === sort);
      });
      filterBtn.classList.toggle(
        'on', filterOpen || scope !== 'all' || sort !== 'default',
      );
      renderList();
    });
  });
  function closeFilterOnOutside(ev: MouseEvent): void {
    if (!aside.isConnected) {
      // 旧侧栏已被 refreshSidebar 替换：摘掉本监听，避免累积
      document.removeEventListener('mousedown', closeFilterOnOutside);
      return;
    }
    if (!filterPop.hidden && !filterPop.contains(ev.target as Node)) {
      filterOpen = false;
      filterPop.hidden = true;
      filterBtn.classList.toggle('on', scope !== 'all' || sort !== 'default');
    }
  }
  document.addEventListener('mousedown', closeFilterOnOutside);

  aside.querySelectorAll('[data-act]').forEach((el) => {
    const act = el.getAttribute('data-act')!;
    if (act === 'new' || act === 'search' || act === 'filter' || act === '新建') return;
    el.addEventListener('click', () => {
      h.onAction(act);
    });
  });
  // 「新建项目」按钮 = 打开新建会话弹窗（新会话名 + 工作目录）
  aside.querySelector('[data-act="新建"]')!.addEventListener('click', h.onNewSession);
  return aside;
}
