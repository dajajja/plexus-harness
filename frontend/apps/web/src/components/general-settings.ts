/**
 * general-settings.ts —— 设置里的「通用设置」子模块
 *
 * 只负责表单本身：后端地址、默认权限、主题。
 * 保存动作由设置页统一处理，本模块只提供当前值与主题预览/还原。
 */

import { PERMS, type Settings } from '../types';

export interface GeneralSettingsValues {
  apiBase: string;
  defaultPerm: string;
  theme: 'light' | 'dark';
}

export interface GeneralSettingsHandle {
  /** 可直接挂到设置弹窗里的表单元素 */
  el: HTMLElement;
  /** 读取当前表单值 */
  values: () => GeneralSettingsValues;
  /** 取消编辑时把主题预览还原成已保存的值 */
  restoreTheme: () => void;
}

export function renderGeneralSettings(settings: Settings): GeneralSettingsHandle {
  const form = document.createElement('div');
  form.className = 'settings-card general-settings-card';
  form.innerHTML = `
    <label class="s-field">
      <span>后端 API 地址</span>
      <input class="s-input" data-k="apiBase" placeholder="http://localhost:8001" />
    </label>
    <label class="s-field">
      <span>默认权限</span>
      <select class="s-input" data-k="defaultPerm">
        ${PERMS.map((p) => `<option${p === settings.defaultPerm ? ' selected' : ''}>${p}</option>`).join('')}
      </select>
    </label>
    <div class="s-field">
      <span>主题</span>
      <div class="theme-switch">
        <button type="button" data-theme="light" class="${settings.theme === 'light' ? 'on' : ''}">浅色</button>
        <button type="button" data-theme="dark" class="${settings.theme === 'dark' ? 'on' : ''}">深色</button>
      </div>
    </div>
    <div class="s-hint">后端地址用于连接 Plexus 服务；默认权限会在新会话里作为初始权限。</div>
  `;

  const apiBaseInput = form.querySelector<HTMLInputElement>('[data-k="apiBase"]')!;
  const permSelect = form.querySelector<HTMLSelectElement>('[data-k="defaultPerm"]')!;
  const themeButtons = form.querySelectorAll<HTMLButtonElement>('.theme-switch button');
  apiBaseInput.value = settings.apiBase;

  let theme: 'light' | 'dark' = settings.theme;
  themeButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      theme = btn.getAttribute('data-theme') as 'light' | 'dark';
      themeButtons.forEach((b) => b.classList.toggle('on', b === btn));
      // 预览：立即切换，取消时由 restoreTheme 还原
      document.body.setAttribute('data-theme', theme);
    });
  });

  return {
    el: form,
    values: () => ({
      apiBase: apiBaseInput.value.trim() || settings.apiBase,
      defaultPerm: permSelect.value,
      theme,
    }),
    restoreTheme: () => document.body.setAttribute('data-theme', settings.theme),
  };
}
