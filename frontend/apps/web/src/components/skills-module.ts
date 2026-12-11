/**
 * skills-module.ts —— 设置页里的「技能」模块
 *
 * 展示内置能力包与 backend/skills 目录加载的技能；
 * 支持手动启停（manual_disabled 会阻止运行时自动重新打开）与目录热重载。
 */

import { icon } from '../icons';
import {
  disableSkill,
  enableSkill,
  fetchSkills,
  reloadSkills,
  type SkillInfo,
  type SkillList,
  type SkillProviderInfo,
} from '../api';
import type { Settings } from '../types';

export interface SkillsModuleHandle {
  el: HTMLElement;
  destroy: () => void;
}

function esc(v: unknown): string {
  return String(v ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

const SOURCE_LABEL: Record<string, string> = {
  builtin: '内置',
  dir: '技能目录',
  remote: '远程',
};

export function renderSkillsModule(settings: Settings): SkillsModuleHandle {
  const root = document.createElement('div');
  root.className = 'skills-module';
  root.innerHTML = `
    <div class="mcp-head">
      <div class="s-hint" data-role="summary">正在读取技能列表…</div>
      <div class="mcp-head-actions">
        <button class="probe-btn" type="button" data-act="reload">${icon('folder', 13)} 重新扫描目录</button>
      </div>
    </div>
    <div class="mcp-msg" data-role="msg"></div>
    <div class="skills-list" data-role="list"></div>
    <div class="s-tip" data-role="dir-tip"></div>
    <div class="skill-providers" data-role="providers"></div>
  `;

  const summaryEl = root.querySelector<HTMLElement>('[data-role="summary"]')!;
  const msgEl = root.querySelector<HTMLElement>('[data-role="msg"]')!;
  const listEl = root.querySelector<HTMLElement>('[data-role="list"]')!;
  const dirTip = root.querySelector<HTMLElement>('[data-role="dir-tip"]')!;
  const providersEl = root.querySelector<HTMLElement>('[data-role="providers"]')!;

  let skills: SkillInfo[] = [];
  let busy = false;

  function setMessage(text: string, kind: 'ok' | 'err' | '' = ''): void {
    msgEl.textContent = text;
    msgEl.className = `mcp-msg${kind ? ` ${kind}` : ''}`;
  }

  function renderList(): void {
    if (!skills.length) {
      listEl.innerHTML = '<div class="mcp-empty">还没有可用技能。</div>';
      return;
    }
    listEl.innerHTML = skills.map((s) => `
      <div class="skill-card ${s.enabled ? 'on' : ''}">
        <div class="skill-head">
          <span class="mcp-dot ${s.enabled ? 'on' : ''}"></span>
          <strong class="skill-name">${esc(s.name)}</strong>
          <span class="mcp-badge">${esc(SOURCE_LABEL[s.source] ?? s.source)}</span>
          ${s.manual_disabled ? '<span class="mcp-badge warn">手动关闭</span>' : ''}
          <span class="skill-state">${s.enabled ? '已启用' : '未启用'}</span>
          <button class="probe-btn" type="button" data-name="${esc(s.name)}" data-act="${s.enabled ? 'disable' : 'enable'}">
            ${s.enabled ? '关闭' : '启用'}
          </button>
        </div>
        <div class="skill-desc">${esc(s.description || '无描述')}</div>
        ${s.tools.length ? `
          <div class="skill-meta">
            <span class="skill-meta-label">工具</span>
            ${s.tools.map((t) => `<span class="mcp-tool">${esc(t)}</span>`).join('')}
          </div>` : ''}
        ${s.deps.length ? `
          <div class="skill-meta">
            <span class="skill-meta-label">依赖</span>
            ${s.deps.map((d) => `<span class="mcp-tool">${esc(d)}</span>`).join('')}
          </div>` : ''}
      </div>
    `).join('');
  }

  function renderProviders(providers: SkillProviderInfo[] | undefined): void {
    if (!providers?.length) {
      providersEl.innerHTML = '';
      return;
    }
    providersEl.innerHTML = `
      <span class="skill-meta-label">来源</span>
      ${providers.map((p) => {
        const label = SOURCE_LABEL[p.id] ?? p.id;
        const where = p.path ?? p.url ?? '';
        const detail = p.error ? `发现失败：${p.error}` : where;
        return `<span class="mcp-badge${p.error ? ' warn' : ''}" title="${esc(detail)}">
          ${esc(label)} · P${p.priority}${p.error ? ' · 失败' : ''}
        </span>`;
      }).join('')}
    `;
  }

  function apply(data: SkillList): void {
    skills = data.skills ?? [];
    const enabled = skills.filter((s) => s.enabled).length;
    summaryEl.textContent = `${skills.length} 个技能，${enabled} 个已启用`;
    summaryEl.classList.toggle('on', enabled > 0);
    if (data.dir !== undefined) {
      dirTip.textContent = data.dir
        ? `技能目录：${data.dir}（支持 <name>/SKILL.md 与平铺 <name>.md）`
        : '未配置技能目录';
    }
    renderProviders(data.providers);
    renderList();
  }

  async function run(action: () => Promise<void>): Promise<void> {
    if (busy) return;
    busy = true;
    setMessage('处理中…');
    try {
      await action();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : String(err), 'err');
    } finally {
      busy = false;
    }
  }

  async function refresh(): Promise<void> {
    try {
      apply(await fetchSkills(settings));
    } catch (err) {
      summaryEl.textContent = '无法读取技能列表';
      summaryEl.classList.remove('on');
      listEl.innerHTML = '';
      setMessage(err instanceof Error ? err.message : String(err), 'err');
    }
  }

  root.querySelector('[data-act="reload"]')!.addEventListener('click', () => {
    void run(async () => {
      const data = await reloadSkills(settings);
      apply(data);
      setMessage(data.loaded.length
        ? `已重新扫描，加载 ${data.loaded.length} 个目录技能`
        : '已重新扫描，目录里没有技能', 'ok');
    });
  });

  listEl.addEventListener('click', (ev) => {
    const btn = (ev.target as HTMLElement).closest<HTMLButtonElement>('[data-act]');
    if (!btn) return;
    const name = btn.getAttribute('data-name');
    if (!name) return;
    const act = btn.getAttribute('data-act');
    void run(async () => {
      const data = act === 'enable'
        ? await enableSkill(settings, name)
        : await disableSkill(settings, name);
      apply(data);
      setMessage(act === 'enable' ? `已启用 ${name}` : `已关闭 ${name}`, 'ok');
    });
  });

  void refresh();

  return {
    el: root,
    destroy: () => { /* 监听都挂在模块内部元素上，无需全局清理 */ },
  };
}
