/**
 * session-dialog.ts —— 会话相关的两个弹窗
 *
 *  - openNameDialog：新建 / 改名（输入昵称）
 *  - openConfirmDialog：删除等危险操作的确认
 *  - openNewSessionDialog：新建会话的便捷包装（老调用点仍可用）
 *
 * 约定：回车确认、Esc / 点遮罩 / 点取消 = 放弃；两个弹窗都返回 close()。
 * 零依赖、纯 DOM（唯一例外是借用 api.ts 的鉴权头）。
 */

import { withAuth } from '../api';

export interface NameDialogOptions {
  /** 弹窗标题，如「新建会话」「重命名会话」 */
  title: string;
  /** 标题下的说明文字 */
  sub?: string;
  /** 输入框预填内容 */
  defaultValue?: string;
  /** 确认按钮文案，默认「创建」 */
  confirmLabel?: string;
  /** 判重：返回 true 表示昵称已被占用，弹窗不关闭并提示 */
  taken?: (name: string) => boolean;
  /** 昵称最长字符数，默认 40 */
  maxLength?: number;
  /** 是否显示「工作目录」选择行（新建会话时用） */
  showWorkDir?: boolean;
  /** 确认时回调，参数是去掉首尾空白后的昵称 + 工作目录（可选） */
  onConfirm: (name: string, workDir?: string) => void;
  onCancel?: () => void;
}

export interface ConfirmDialogOptions {
  title: string;
  message?: string;
  confirmLabel?: string;
  /** 危险操作：确认按钮标红 */
  danger?: boolean;
  onConfirm: () => void;
  onCancel?: () => void;
}

/** 挂载遮罩层并把键盘/遮罩点击接好，返回 { mask, close, fail } */
function mount(innerHtml: string, onCancel: () => void, onEnter?: () => void) {
  const mask = document.createElement('div');
  mask.className = 'modal-mask';
  mask.innerHTML = innerHtml;

  let done = false;
  function close(): void {
    if (done) return;
    done = true;
    document.removeEventListener('keydown', onKeydown, true);
    mask.remove();
  }
  function fail(message: string): void {
    const errEl = mask.querySelector<HTMLElement>('.modal-err');
    if (errEl) errEl.textContent = message;
    const box = mask.querySelector('.modal');
    box?.classList.add('shake');
    window.setTimeout(() => box?.classList.remove('shake'), 220);
    mask.querySelector<HTMLInputElement>('.modal-input')?.focus();
  }
  function cancel(): void {
    close();
    onCancel();
  }
  function onKeydown(ev: KeyboardEvent): void {
    if (ev.key === 'Escape') {
      ev.preventDefault();
      cancel();
    } else if (ev.key === 'Enter' && onEnter) {
      ev.preventDefault();
      onEnter();
    }
  }

  mask.querySelector('[data-act="cancel"]')?.addEventListener('click', cancel);
  mask.addEventListener('click', (ev) => { if (ev.target === mask) cancel(); });
  document.addEventListener('keydown', onKeydown, true);
  document.body.appendChild(mask);
  return { mask, close, fail };
}

/** 输入昵称的弹窗（新建 / 改名） */
export function openNameDialog(options: NameDialogOptions): () => void {
  const maxLength = options.maxLength ?? 40;
  const workDirRow = options.showWorkDir ? `
    <div class="modal-dir-row">
      <input class="modal-input modal-dir" type="text" placeholder="工作目录（留空用默认）" aria-label="工作目录" />
      <button class="mbtn ghost dir-browse" type="button">浏览…</button>
    </div>` : '';
  const { mask, close, fail } = mount(`
    <div class="modal" role="dialog" aria-modal="true" aria-label="${options.title}">
      <div class="modal-title">${options.title}</div>
      <div class="modal-sub">${options.sub ?? ''}</div>
      <input class="modal-input" type="text" maxlength="${maxLength}"
             placeholder="例如：Steam 库整理" aria-label="会话昵称" />
      ${workDirRow}
      <div class="modal-err"></div>
      <div class="modal-actions">
        <button class="mbtn ghost" type="button" data-act="cancel">取消</button>
        <button class="mbtn primary" type="button" data-act="ok">${options.confirmLabel ?? '创建'}</button>
      </div>
    </div>`, () => options.onCancel?.(), () => confirm());

  const input = mask.querySelector<HTMLInputElement>('.modal-input')!;
  const errEl = mask.querySelector<HTMLElement>('.modal-err')!;
  input.value = options.defaultValue ?? '';

  // 目录浏览按钮
  const dirInput = mask.querySelector<HTMLInputElement>('.modal-dir');
  const browseBtn = mask.querySelector<HTMLButtonElement>('.dir-browse');
  if (dirInput && browseBtn) {
    browseBtn.addEventListener('click', async () => {
      let cur = dirInput.value.trim() || '';
      const picker = document.createElement('div');
      picker.className = 'dir-picker';
      const modal = mask.querySelector<HTMLElement>('.modal')!;
      modal.appendChild(picker);
      const load = async (path: string) => {
        try {
          const base = 'http://localhost:8001';
          const url = `${base}/api/browse-dir` + (path ? `?path=${encodeURIComponent(path)}` : '');
          const r = await fetch(url, withAuth());
          const data = await r.json();
          let html = `<div class="dp-current">📁 ${data.current}</div>`;
          if (data.drives?.length) {
            html += '<div class="dp-drives">' + data.drives.map((d: string) =>
              `<button class="dp-item dp-drive" data-path="${d}">${d}</button>`).join('') + '</div>';
          }
          html += `<div class="dp-up" data-path="..">⬆ 上级目录</div>`;
          html += data.dirs.map((d: string) => {
            const full = (data.current.replace(/[\\/]$/, '') + '/' + d).replace(/\//g, '\\');
            return `<button class="dp-item" data-path="${full}">📁 ${d}</button>`;
          }).join('');
          html += `<button class="dp-pick" data-path="${data.current}">✓ 选这个目录</button>`;
          picker.innerHTML = html;
          picker.querySelectorAll('[data-path]').forEach((el) => {
            el.addEventListener('click', () => {
              const p = (el as HTMLElement).getAttribute('data-path')!;
              if (p === '..') {
                const parent = data.current.split(/[\\/]/).slice(0, -1).join('\\') || data.current.split(':')[0] + ':\\';
                load(parent);
              } else {
                load(p);
              }
            });
          });
          picker.querySelector<HTMLButtonElement>('.dp-pick')?.addEventListener('click', () => {
            dirInput.value = data.current;
            // 自动用目录名填会话名（如果会话名还空着）
            if (!input.value.trim()) {
              const name = data.current.replace(/[\\/]$/, '').split(/[\\/]/).pop() || '';
              if (name) input.value = name;
            }
            picker.remove();
          });
        } catch (e) {
          picker.innerHTML = `<div class="dp-err">无法访问：${String(e)}</div>`;
        }
      };
      await load(cur);
    });
  }

  function confirm(): void {
    const name = input.value.trim();
    if (!name) return fail('请输入会话昵称');
    if (options.taken?.(name)) return fail('已有同名会话，换个昵称吧');
    const wd = dirInput?.value.trim() || undefined;
    close();
    options.onConfirm(name, wd);
  }

  input.addEventListener('input', () => { errEl.textContent = ''; });
  mask.querySelector('[data-act="ok"]')!.addEventListener('click', confirm);
  input.focus();
  input.select();
  return close;
}

/** 危险操作确认弹窗（删除会话等） */
export function openConfirmDialog(options: ConfirmDialogOptions): () => void {
  const { mask, close } = mount(`
    <div class="modal" role="dialog" aria-modal="true" aria-label="${options.title}">
      <div class="modal-title">${options.title}</div>
      <div class="modal-sub">${options.message ?? ''}</div>
      <div class="modal-err"></div>
      <div class="modal-actions">
        <button class="mbtn ghost" type="button" data-act="cancel">取消</button>
        <button class="mbtn ${options.danger ? 'danger' : 'primary'}" type="button" data-act="ok">
          ${options.confirmLabel ?? '确定'}
        </button>
      </div>
    </div>`, () => options.onCancel?.(), () => confirm());

  function confirm(): void {
    close();
    options.onConfirm();
  }
  mask.querySelector('[data-act="ok"]')!.addEventListener('click', confirm);
  window.setTimeout(() => mask.querySelector<HTMLElement>('[data-act="ok"]')?.focus(), 0);
  return close;
}

/**
 * 打开「新建会话」弹窗（openNameDialog 的便捷包装）。
 * 点侧栏的「新会话」不再直接建会话，而是先弹这一层问昵称。
 */
export function openNewSessionDialog(options: {
  onConfirm: (name: string, workDir?: string) => void;
  onCancel?: () => void;
  taken?: (name: string) => boolean;
  defaultValue?: string;
  maxLength?: number;
}): () => void {
  return openNameDialog({
    title: '新建会话',
    sub: '给这次会话起个昵称，方便在左侧列表里区分。',
    confirmLabel: '创建',
    showWorkDir: true,
    ...options,
  });
}
