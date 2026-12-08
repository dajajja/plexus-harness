/**
 * model-module.ts —— 设置页里的「模型模块」
 *
 * 把原先内联在 settings.ts 里的模型接入表单、模型名管理、远端探测、
 * 内核状态与热重载逻辑收拢到这里。设置页只负责挂载，并在保存时调用
 * `save()`；模型相关的状态与后端交互都由本模块自己维护。
 */

import { icon } from '../icons';
import {
  fetchKernelStatus,
  fetchModelConfig,
  probeRemoteModels,
  restartKernelPlugin,
  saveModelConfig,
} from '../api';
import type { Settings } from '../types';

export interface ModelModuleValues {
  provider: 'ollama' | 'openai' | 'anthropic';
  ollamaBaseUrl: string;
  openaiBaseUrl: string;
  openaiModels: string[];
  anthropicBaseUrl: string;
  anthropicModels: string[];
}

export interface ModelModuleHandle {
  /** 可直接挂到设置页里的卡片元素 */
  el: HTMLElement;
  /** 读取当前表单值（供设置页同步本地 Settings） */
  values: () => ModelModuleValues;
  /** 保存到后端；失败时抛错，由调用方展示 */
  save: () => Promise<void>;
  /** 刷新内核里的模型模块状态 */
  refreshStatus: () => Promise<void>;
  /** 关闭弹窗时移除模块挂在 document 上的监听 */
  destroy: () => void;
}

export function renderModelModule(settings: Settings): ModelModuleHandle {
  const card = document.createElement('div');
  card.className = 'settings-card model-module-card';
  card.innerHTML = `
    <div class="model-module-head">
      <h3 class="s-section">${icon('model', 15)} 模型模块</h3>
      <span class="model-module-state" data-role="module-state">检测中…</span>
    </div>
    <div class="s-hint" data-role="module-detail">正在读取内核状态…</div>

    <div class="s-field">
      <span>提供商</span>
      <div class="provider-switch">
        <button data-provider="ollama" class="${(settings.provider ?? 'ollama') === 'ollama' ? 'on' : ''}">
          ${icon('shield', 13)} Ollama 本地
        </button>
        <button data-provider="openai" class="${settings.provider === 'openai' ? 'on' : ''}">
          ${icon('model', 13)} OpenAI 兼容
        </button>
        <button data-provider="anthropic" class="${settings.provider === 'anthropic' ? 'on' : ''}">
          ${icon('model', 13)} Anthropic 兼容
        </button>
      </div>
    </div>

    <div class="provider-body" data-body="ollama">
      <label class="s-field">
        <span>Ollama 地址</span>
        <input class="s-input" data-k="ollamaBaseUrl" value="${settings.ollamaBaseUrl ?? 'http://localhost:11434'}" placeholder="http://localhost:11434" />
      </label>
      <div class="s-hint">启动 Ollama 后默认可用此地址；模型列表从 <code>/api/tags</code> 实时拉取。</div>
    </div>

    <div class="provider-body" data-body="openai" hidden>
      <label class="s-field">
        <span>Base URL</span>
        <input class="s-input" data-k="openaiBaseUrl" value="${settings.openaiBaseUrl ?? 'https://api.deepseek.com/v1'}" placeholder="https://api.deepseek.com/v1" />
      </label>
      <label class="s-field">
        <span>API Key</span>
        <input class="s-input" type="password" data-k="openaiApiKey" value="" placeholder="sk-..." autocomplete="off" />
      </label>
      <div class="s-field">
        <span>模型名（可添加多个）</span>
        <div class="model-probe">
          <input class="s-input" data-role="model-input" data-provider="openai" placeholder="deepseek-chat" />
          <button class="probe-btn" data-role="add-model" data-provider="openai" type="button">添加</button>
          <button class="probe-btn" data-role="probe" data-provider="openai" type="button">获取可用模型</button>
          <div class="probe-pop" data-role="probe-pop" data-provider="openai" hidden></div>
        </div>
        <div class="model-tags" data-role="model-tags" data-provider="openai"></div>
        <div class="probe-msg" data-role="probe-msg" data-provider="openai"></div>
      </div>
      <div class="s-hint">兼容 OpenAI Chat Completions 协议的第三方服务（DeepSeek / Moonshot / OpenRouter / 本地 vLLM 等）都可填这里。可加多个模型，输入框旁的下拉可切换。</div>
    </div>

    <div class="provider-body" data-body="anthropic" hidden>
      <label class="s-field">
        <span>Base URL</span>
        <input class="s-input" data-k="anthropicBaseUrl" value="${settings.anthropicBaseUrl ?? 'https://api.anthropic.com'}" placeholder="https://api.anthropic.com" />
      </label>
      <label class="s-field">
        <span>API Key</span>
        <input class="s-input" type="password" data-k="anthropicApiKey" value="" placeholder="sk-ant-..." autocomplete="off" />
      </label>
      <div class="s-field">
        <span>模型名（可添加多个）</span>
        <div class="model-probe">
          <input class="s-input" data-role="model-input" data-provider="anthropic" placeholder="claude-sonnet-4-5" />
          <button class="probe-btn" data-role="add-model" data-provider="anthropic" type="button">添加</button>
          <button class="probe-btn" data-role="probe" data-provider="anthropic" type="button">获取可用模型</button>
          <div class="probe-pop" data-role="probe-pop" data-provider="anthropic" hidden></div>
        </div>
        <div class="model-tags" data-role="model-tags" data-provider="anthropic"></div>
        <div class="probe-msg" data-role="probe-msg" data-provider="anthropic"></div>
      </div>
      <div class="s-hint">Anthropic Messages API（Claude 官方，或兼容 Anthropic 协议的网关）填这里。可加多个模型，输入框旁的下拉可切换。</div>
    </div>

    <div class="model-module-actions">
      <button class="probe-btn" data-role="reload-model" type="button">重载模型模块</button>
      <span class="model-module-msg" data-role="module-msg"></span>
    </div>
  `;

  const input = (k: string) => card.querySelector<HTMLInputElement>(`[data-k="${k}"]`)!;
  const providerBtns = card.querySelectorAll<HTMLButtonElement>('.provider-switch button');
  const bodies = card.querySelectorAll<HTMLElement>('.provider-body');
  const moduleState = card.querySelector<HTMLElement>('[data-role="module-state"]')!;
  const moduleDetail = card.querySelector<HTMLElement>('[data-role="module-detail"]')!;
  const moduleMsg = card.querySelector<HTMLElement>('[data-role="module-msg"]')!;
  const reloadModelBtn = card.querySelector<HTMLButtonElement>('[data-role="reload-model"]')!;

  type CloudProvider = 'openai' | 'anthropic';
  let provider: 'ollama' | 'openai' | 'anthropic' = settings.provider ?? 'ollama';

  function applyProvider(next: 'ollama' | 'openai' | 'anthropic'): void {
    provider = next;
    providerBtns.forEach((b) => b.classList.toggle('on', b.getAttribute('data-provider') === next));
    bodies.forEach((el) => { el.hidden = el.getAttribute('data-body') !== next; });
  }
  providerBtns.forEach((btn) => {
    btn.addEventListener('click', () => applyProvider(btn.getAttribute('data-provider') as 'ollama' | 'openai' | 'anthropic'));
  });
  applyProvider(provider);

  async function refreshStatus(): Promise<void> {
    try {
      const status = await fetchKernelStatus(settings);
      const model = status.model;
      const started = status.kernel.started.includes('model');
      moduleState.textContent = started ? '已启用' : '未启用';
      moduleState.classList.toggle('on', started);
      if (!model) {
        moduleDetail.textContent = '内核未返回模型模块状态。';
        return;
      }
      const providerLabel = model.provider === 'ollama' ? 'Ollama 本地'
        : model.provider === 'anthropic' ? 'Anthropic 兼容' : 'OpenAI 兼容';
      const keyState = model.has_api_key ? 'Key 已配置' : 'Key 未配置';
      moduleDetail.textContent =
        `${providerLabel} · ${model.model || '未选择模型'} · ${model.models.length} 个模型 · ${keyState}`;
    } catch {
      moduleState.textContent = '后端离线';
      moduleState.classList.remove('on');
      moduleDetail.textContent = '无法读取内核状态，请确认后端已启动。';
    }
  }
  void refreshStatus();

  reloadModelBtn.addEventListener('click', async () => {
    reloadModelBtn.disabled = true;
    const oldLabel = reloadModelBtn.textContent ?? '';
    reloadModelBtn.textContent = '重载中…';
    moduleMsg.textContent = '';
    try {
      await restartKernelPlugin(settings, 'model');
      await refreshStatus();
      moduleMsg.textContent = '已重载';
      window.setTimeout(() => {
        if (moduleMsg.textContent === '已重载') moduleMsg.textContent = '';
      }, 2000);
    } catch (err) {
      moduleMsg.textContent = `重载失败：${String(err)}`;
    } finally {
      reloadModelBtn.disabled = false;
      reloadModelBtn.textContent = oldLabel;
    }
  });

  // ---------- 模型名标签列表 ----------
  const modelLists: Record<CloudProvider, string[]> = {
    openai: [...(settings.openaiModels ?? ['deepseek-chat'])],
    anthropic: [...(settings.anthropicModels ?? ['claude-sonnet-4-5'])],
  };

  function modelUi(p: CloudProvider): {
    input: HTMLInputElement;
    tags: HTMLElement;
    addBtn: HTMLButtonElement;
    probeBtn: HTMLButtonElement;
    pop: HTMLElement;
    msg: HTMLElement;
  } {
    const q = (role: string) =>
      card.querySelector(`[data-role="${role}"][data-provider="${p}"]`)!;
    return {
      input: q('model-input') as HTMLInputElement,
      tags: q('model-tags') as HTMLElement,
      addBtn: q('add-model') as HTMLButtonElement,
      probeBtn: q('probe') as HTMLButtonElement,
      pop: q('probe-pop') as HTMLElement,
      msg: q('probe-msg') as HTMLElement,
    };
  }

  function renderTags(p: CloudProvider): void {
    const ui = modelUi(p);
    ui.tags.innerHTML = modelLists[p]
      .map((m) => `<span class="model-tag">${m}<button type="button" data-del="${m.replace(/"/g, '&quot;')}" title="移除">×</button></span>`)
      .join('');
    ui.tags.querySelectorAll('[data-del]').forEach((el) => {
      el.addEventListener('click', () => {
        const m = el.getAttribute('data-del') ?? '';
        modelLists[p] = modelLists[p].filter((x) => x !== m);
        renderTags(p);
      });
    });
  }
  function addModel(p: CloudProvider, name: string): void {
    const m = name.trim();
    if (!m) return;
    if (!modelLists[p].includes(m)) modelLists[p].push(m);
    renderTags(p);
  }
  (['openai', 'anthropic'] as CloudProvider[]).forEach((p) => {
    const ui = modelUi(p);
    ui.addBtn.addEventListener('click', () => {
      addModel(p, ui.input.value);
      ui.input.value = '';
      ui.input.focus();
    });
    ui.input.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') {
        ev.preventDefault();
        addModel(p, ui.input.value);
        ui.input.value = '';
      }
    });
    ui.probeBtn.addEventListener('click', () => void runProbe(p));
    renderTags(p);
  });

  // 挂载后从后端拉真实配置回填（离线则保持本地默认）
  const hydrated = (async () => {
    try {
      const cfg = await fetchModelConfig(settings);
      applyProvider(cfg.provider);
      input('ollamaBaseUrl').value = cfg.ollama_base_url || 'http://localhost:11434';
      input('openaiBaseUrl').value = cfg.openai_base_url || 'https://api.deepseek.com/v1';
      input('openaiApiKey').placeholder = cfg.openai_api_key_masked
        ? `已配置（${cfg.openai_api_key_masked}），留空保留`
        : 'sk-...';
      if (Array.isArray(cfg.openai_models) && cfg.openai_models.length) {
        modelLists.openai = [...cfg.openai_models];
        renderTags('openai');
      }
      input('anthropicBaseUrl').value = cfg.anthropic_base_url || 'https://api.anthropic.com';
      input('anthropicApiKey').placeholder = cfg.anthropic_api_key_masked
        ? `已配置（${cfg.anthropic_api_key_masked}），留空保留`
        : 'sk-ant-...';
      if (Array.isArray(cfg.anthropic_models) && cfg.anthropic_models.length) {
        modelLists.anthropic = [...cfg.anthropic_models];
        renderTags('anthropic');
      }
    } catch {
      /* 后端离线：保持表单默认值 */
    }
  })();
  void hydrated;

  // ---------- 自动获取可用模型 ----------
  function closeProbePop(p: CloudProvider): void {
    const ui = modelUi(p);
    ui.pop.hidden = true;
    ui.pop.innerHTML = '';
  }

  async function runProbe(p: CloudProvider): Promise<void> {
    const ui = modelUi(p);
    ui.probeBtn.disabled = true;
    const oldLabel = ui.probeBtn.textContent ?? '';
    ui.probeBtn.textContent = '获取中…';
    ui.msg.textContent = '';
    closeProbePop(p);
    try {
      const { models, source } = await probeRemoteModels(settings, {
        provider: p,
        openai_base_url:
          p === 'openai' ? (input('openaiBaseUrl').value.trim() || undefined) : undefined,
        openai_api_key:
          p === 'openai' ? (input('openaiApiKey').value.trim() || undefined) : undefined,
        anthropic_base_url:
          p === 'anthropic' ? (input('anthropicBaseUrl').value.trim() || undefined) : undefined,
        anthropic_api_key:
          p === 'anthropic' ? (input('anthropicApiKey').value.trim() || undefined) : undefined,
      });
      if (!models.length) {
        ui.msg.textContent = `从 ${source} 拉到 0 个模型`;
        return;
      }
      ui.pop.innerHTML = models
        .map((m) => `<div class="probe-item" data-m="${m.replace(/"/g, '&quot;')}">${m}</div>`)
        .join('');
      ui.pop.hidden = false;
      ui.pop.querySelectorAll('.probe-item').forEach((el) => {
        el.addEventListener('click', () => {
          addModel(p, el.getAttribute('data-m') ?? '');
          closeProbePop(p);
        });
      });
    } catch (err) {
      ui.msg.textContent = String(err instanceof Error ? err.message : err);
    } finally {
      ui.probeBtn.disabled = false;
      ui.probeBtn.textContent = oldLabel;
    }
  }

  // 点浮层外部关闭
  function onDocumentMouseDown(ev: MouseEvent): void {
    (['openai', 'anthropic'] as CloudProvider[]).forEach((p) => {
      const ui = modelUi(p);
      if (!ui.pop.hidden && !ui.pop.contains(ev.target as Node) && ev.target !== ui.probeBtn) {
        closeProbePop(p);
      }
    });
  }
  document.addEventListener('mousedown', onDocumentMouseDown);

  async function save(): Promise<void> {
    // 等首屏配置回填完，避免用户点得太快把默认值写回后端
    await hydrated;
    await saveModelConfig(settings, {
      provider,
      ollama_base_url: input('ollamaBaseUrl').value.trim() || 'http://localhost:11434',
      openai_base_url: input('openaiBaseUrl').value.trim() || 'https://api.deepseek.com/v1',
      openai_api_key: input('openaiApiKey').value.trim(),   // 空或掩码时后端保留旧 key
      openai_models: modelLists.openai.length ? modelLists.openai : ['deepseek-chat'],
      anthropic_base_url: input('anthropicBaseUrl').value.trim() || 'https://api.anthropic.com',
      anthropic_api_key: input('anthropicApiKey').value.trim(), // 空或掩码时后端保留旧 key
      anthropic_models: modelLists.anthropic.length
        ? modelLists.anthropic
        : ['claude-sonnet-4-5'],
    });
    if (provider === 'anthropic') {
      input('anthropicApiKey').value = '';
      input('anthropicApiKey').placeholder = '已配置，留空保留';
    } else {
      input('openaiApiKey').value = '';
      input('openaiApiKey').placeholder = '已配置，留空保留';
    }
    await refreshStatus();
  }

  return {
    el: card,
    values: () => ({
      provider,
      ollamaBaseUrl: input('ollamaBaseUrl').value.trim(),
      openaiBaseUrl: input('openaiBaseUrl').value.trim(),
      openaiModels: [...modelLists.openai],
      anthropicBaseUrl: input('anthropicBaseUrl').value.trim(),
      anthropicModels: [...modelLists.anthropic],
    }),
    save,
    refreshStatus,
    destroy: () => document.removeEventListener('mousedown', onDocumentMouseDown),
  };
}
