/**
 * settings.ts —— 设置页：子模块列表
 *
 * 设置入口只展示模块列表；点击「通用设置」或「模型模块」后，
 * 在弹窗里挂载对应表单，保存成功后沿用原有流程返回构建页。
 */

import { icon } from '../icons';
import { fetchKernelStatus } from '../api';
import { renderGeneralSettings } from '../components/general-settings';
import { renderModelModule } from '../components/model-module';
import { renderMCPModule } from '../components/mcp-module';
import { renderSkillsModule } from '../components/skills-module';
import { createDesktopPet } from '../components/desktop-pet';
import type { Settings } from '../types';

export interface SettingsHandlers {
  onSave: (s: Settings) => void | Promise<void>;
  /** 右上角 × 关闭设置页，返回对话视图 */
  onClose?: () => void;
}

interface ModuleModalOptions {
  title: string;
  sub: string;
  content: HTMLElement;
  saveLabel: string;
  onSave: () => void | Promise<void>;
  /** 取消 / Esc / 点遮罩关闭时调用（保存成功不调用） */
  onDismiss?: () => void;
  /** 无论以哪种方式关闭都调用，用于释放监听 */
  onClosed?: () => void;
}

/** 设置子模块弹窗：标题 + 内容区 + 底部保存按钮 */
function openModuleModal(o: ModuleModalOptions): void {
  const mask = document.createElement('div');
  mask.className = 'modal-mask';
  mask.innerHTML = `
    <div class="modal settings-modal" role="dialog" aria-modal="true" aria-label="${o.title}">
      <div class="settings-modal-head">
        <div>
          <div class="modal-title">${o.title}</div>
          <div class="modal-sub">${o.sub}</div>
        </div>
        <button class="settings-modal-close" type="button" data-act="close" aria-label="关闭">×</button>
      </div>
      <div class="settings-modal-body" data-role="modal-body"></div>
      <div class="modal-err" data-role="modal-err"></div>
      <div class="modal-actions">
        <button class="mbtn ghost" type="button" data-act="cancel">取消</button>
        <button class="mbtn primary" type="button" data-act="save">${o.saveLabel}</button>
      </div>
    </div>`;

  mask.querySelector<HTMLElement>('[data-role="modal-body"]')!.appendChild(o.content);
  const errEl = mask.querySelector<HTMLElement>('[data-role="modal-err"]')!;
  const saveBtn = mask.querySelector<HTMLButtonElement>('[data-act="save"]')!;
  const saveLabel = saveBtn.textContent ?? '保存';
  let closed = false;
  let saving = false;

  function close(dismissed: boolean): void {
    if (closed) return;
    closed = true;
    document.removeEventListener('keydown', onKeydown, true);
    if (dismissed) o.onDismiss?.();
    o.onClosed?.();
    mask.remove();
  }

  function onKeydown(ev: KeyboardEvent): void {
    if (ev.key === 'Escape' && !saving) {
      ev.preventDefault();
      close(true);
    }
  }

  mask.querySelector('[data-act="close"]')!.addEventListener('click', () => close(true));
  mask.querySelector('[data-act="cancel"]')!.addEventListener('click', () => close(true));
  mask.addEventListener('click', (ev) => {
    if (ev.target === mask && !saving) close(true);
  });
  document.addEventListener('keydown', onKeydown, true);

  saveBtn.addEventListener('click', async () => {
    if (saving) return;
    saving = true;
    saveBtn.disabled = true;
    saveBtn.textContent = '保存中…';
    errEl.textContent = '';
    try {
      await o.onSave();
      close(false);
    } catch (err) {
      errEl.textContent = err instanceof Error ? err.message : String(err);
      saveBtn.disabled = false;
      saveBtn.textContent = saveLabel;
      saving = false;
    }
  });

  document.body.appendChild(mask);
  window.setTimeout(() => saveBtn.focus(), 0);
}

export function renderSettings(s: Settings, h: SettingsHandlers): HTMLElement {
  const page = document.createElement('div');
  page.className = 'page';
  page.innerHTML = `
    <div class="page-head">
      <h2>设置</h2>
      <p class="page-sub">选择要配置的子模块</p>
      ${h.onClose ? `<button class="page-close" type="button" title="关闭设置" aria-label="关闭设置">${icon('close', 20)}</button>` : ''}
    </div>

    <div class="settings-card settings-nav-card">
      <h3 class="s-section">设置模块</h3>
      <div class="settings-nav">
        <button class="settings-nav-item" type="button" data-module="general">
          <span class="settings-nav-icon">${icon('settings', 18)}</span>
          <span class="settings-nav-text">
            <span class="settings-nav-title">通用设置</span>
            <span class="settings-nav-desc">后端 API 地址、默认权限、界面主题</span>
          </span>
          <span class="settings-nav-meta" data-role="general-meta"></span>
          <span class="settings-nav-arrow">›</span>
        </button>

        <button class="settings-nav-item" type="button" data-module="model">
          <span class="settings-nav-icon">${icon('model', 18)}</span>
          <span class="settings-nav-text">
            <span class="settings-nav-title">模型模块</span>
            <span class="settings-nav-desc">提供商、Base URL、API Key 与可用模型</span>
          </span>
          <span class="settings-nav-meta" data-role="model-meta">检测中…</span>
          <span class="settings-nav-arrow">›</span>
        </button>

        <button class="settings-nav-item" type="button" data-module="mcp">
          <span class="settings-nav-icon">${icon('code', 18)}</span>
          <span class="settings-nav-text">
            <span class="settings-nav-title">MCP 服务</span>
            <span class="settings-nav-desc">接入 stdio / SSE / HTTP 工具服务，连接与权限管理</span>
          </span>
          <span class="settings-nav-meta" data-role="mcp-meta">检测中…</span>
          <span class="settings-nav-arrow">›</span>
        </button>

        <button class="settings-nav-item" type="button" data-module="skills">
          <span class="settings-nav-icon">${icon('build', 18)}</span>
          <span class="settings-nav-text">
            <span class="settings-nav-title">技能</span>
            <span class="settings-nav-desc">内置能力包与 skills 目录：查看、启停、热重载</span>
          </span>
          <span class="settings-nav-meta" data-role="skills-meta">检测中…</span>
          <span class="settings-nav-arrow">›</span>
        </button>

        <button class="settings-nav-item" type="button" data-module="pet">
          <span class="settings-nav-icon">${icon('folder', 18)}</span>
          <span class="settings-nav-text">
            <span class="settings-nav-title">桌宠</span>
            <span class="settings-nav-desc">蜘蛛桌宠：显示开关、大小调节与吐蛛丝动作</span>
          </span>
          <span class="settings-nav-meta" data-role="pet-meta"></span>
          <span class="settings-nav-arrow">›</span>
        </button>
      </div>
      <div class="s-tip">点击模块打开配置面板；保存后返回构建页。</div>
    </div>
  `;

  const generalMeta = page.querySelector<HTMLElement>('[data-role="general-meta"]')!;
  generalMeta.textContent = `${s.apiBase} · ${s.theme === 'dark' ? '深色' : '浅色'}`;

  // 右上角 × 关闭设置页
  page.querySelector('.page-close')?.addEventListener('click', () => h.onClose?.());

  // 模型模块状态：只用于列表右侧摘要，点开后再由模块自己刷新
  const modelMeta = page.querySelector<HTMLElement>('[data-role="model-meta"]')!;
  const mcpMeta = page.querySelector<HTMLElement>('[data-role="mcp-meta"]')!;
  const skillsMeta = page.querySelector<HTMLElement>('[data-role="skills-meta"]')!;
  void (async () => {
    try {
      const status = await fetchKernelStatus(s);
      if (!status.kernel.started.includes('model') || !status.model) {
        modelMeta.textContent = '未启用';
      } else {
        const provider = status.model.provider === 'ollama' ? 'Ollama 本地'
          : status.model.provider === 'anthropic' ? 'Anthropic 兼容' : 'OpenAI 兼容';
        modelMeta.textContent = `${provider} · ${status.model.model || '未选择模型'}`;
        modelMeta.classList.add('on');
      }

      if (!status.kernel.started.includes('mcp') || !status.mcp) {
        mcpMeta.textContent = '未启用';
      } else {
        mcpMeta.textContent = status.mcp.connected
          ? `${status.mcp.connected}/${status.mcp.servers.length} 已连接 · ${status.mcp.tool_count} 工具`
          : '未连接';
        mcpMeta.classList.toggle('on', status.mcp.connected > 0);
      }

      if (!status.kernel.started.includes('skills') || !status.skills) {
        skillsMeta.textContent = '未启用';
      } else {
        const enabled = status.skills.filter((s) => s.enabled).length;
        skillsMeta.textContent = `${enabled}/${status.skills.length} 已启用`;
        skillsMeta.classList.toggle('on', enabled > 0);
      }
    } catch {
      modelMeta.textContent = '后端离线';
      mcpMeta.textContent = '后端离线';
      skillsMeta.textContent = '后端离线';
    }
  })();

  // 桌宠模块右侧摘要
  const petMeta = page.querySelector<HTMLElement>('[data-role="pet-meta"]')!;
  petMeta.textContent = s.pet?.enabled === false
    ? '已关闭'
    : `蜘蛛 · ${Math.round(s.pet?.size ?? 120)}px`;

  page.querySelector('[data-module="general"]')!.addEventListener('click', () => {
    const general = renderGeneralSettings(s);
    openModuleModal({
      title: '通用设置',
      sub: '配置后端连接、默认权限与界面主题。',
      content: general.el,
      saveLabel: '保存通用设置',
      onDismiss: () => general.restoreTheme(),
      onSave: async () => {
        const values = general.values();
        await h.onSave({
          ...s,
          apiBase: values.apiBase,
          apiToken: values.apiToken,
          defaultPerm: values.defaultPerm,
          theme: values.theme,
        });
      },
    });
  });

  page.querySelector('[data-module="model"]')!.addEventListener('click', () => {
    const modelModule = renderModelModule(s);
    openModuleModal({
      title: '模型模块',
      sub: '配置模型提供商、连接地址与可用模型；保存后立即生效。',
      content: modelModule.el,
      saveLabel: '保存模型配置',
      onClosed: () => modelModule.destroy(),
      onSave: async () => {
        await modelModule.save();
        const values = modelModule.values();
        await h.onSave({
          ...s,
          provider: values.provider,
          ollamaBaseUrl: values.ollamaBaseUrl,
          openaiBaseUrl: values.openaiBaseUrl,
          openaiModels: values.openaiModels,
          anthropicBaseUrl: values.anthropicBaseUrl,
          anthropicModels: values.anthropicModels,
        });
      },
    });
  });

  page.querySelector('[data-module="mcp"]')!.addEventListener('click', () => {
    const mcpModule = renderMCPModule(s);
    openModuleModal({
      title: 'MCP 服务',
      sub: '配置本地或远程 MCP server；操作即时保存，工具接入后按权限过滤。',
      content: mcpModule.el,
      saveLabel: '完成',
      onClosed: () => mcpModule.destroy(),
      onSave: async () => { /* 增删改在模块内即时提交 */ },
    });
  });

  page.querySelector('[data-module="skills"]')!.addEventListener('click', () => {
    const skillsModule = renderSkillsModule(s);
    openModuleModal({
      title: '技能',
      sub: '查看内置能力包与技能目录；手动关闭的技能不会被运行时自动打开。',
      content: skillsModule.el,
      saveLabel: '完成',
      onClosed: () => skillsModule.destroy(),
      onSave: async () => { /* 启停与重载在模块内即时提交 */ },
    });
  });

  page.querySelector('[data-module="pet"]')!.addEventListener('click', () => {
    const cur = { enabled: s.pet?.enabled !== false, size: Math.round(s.pet?.size ?? 120) };
    const wrap = document.createElement('div');
    wrap.className = 'pet-module';
    wrap.innerHTML = `
      <label class="s-field pet-enable-row">
        <input type="checkbox" data-role="pet-enabled" ${cur.enabled ? 'checked' : ''} />
        <span>显示桌宠（蜘蛛）</span>
      </label>
      <div class="s-field pet-size-row">
        <span class="s-field-label">大小</span>
        <input type="range" data-role="pet-size" min="80" max="220" step="5" value="${cur.size}" />
        <span class="pet-size-val" data-role="pet-size-val">${cur.size}px</span>
      </div>
      <div class="pet-preview-box">
        <div data-role="pet-preview"></div>
      </div>
      <div class="pet-acts">
        <button class="mbtn ghost" type="button" data-role="pet-silk">吐蛛丝</button>
      </div>
      <div class="s-tip">大小范围 80–220px；拖动可移动桌宠，双击也会吐丝。</div>
    `;
    const previewHost = wrap.querySelector<HTMLElement>('[data-role="pet-preview"]')!;
    const preview = createDesktopPet({ enabled: cur.enabled, size: cur.size }, { inline: true });
    previewHost.appendChild(preview.el);

    const sizeInput = wrap.querySelector<HTMLInputElement>('[data-role="pet-size"]')!;
    const sizeVal = wrap.querySelector<HTMLElement>('[data-role="pet-size-val"]')!;
    const enableInput = wrap.querySelector<HTMLInputElement>('[data-role="pet-enabled"]')!;
    sizeInput.addEventListener('input', () => {
      sizeVal.textContent = `${sizeInput.value}px`;
      preview.setConfig({ enabled: true, size: Number(sizeInput.value) });
    });
    wrap.querySelector('[data-role="pet-silk"]')!.addEventListener('click', () => preview.playSilk());

    openModuleModal({
      title: '桌宠',
      sub: '配置蜘蛛桌宠的显示与大小；「吐蛛丝」可先在预览里试效果。',
      content: wrap,
      saveLabel: '保存桌宠设置',
      onClosed: () => preview.destroy(),
      onSave: async () => {
        const enabled = enableInput.checked;
        const size = Number(sizeInput.value);
        preview.setConfig({ enabled, size });
        await h.onSave({
          ...s,
          pet: { enabled, size },
        });
      },
    });
  });

  return page;
}
