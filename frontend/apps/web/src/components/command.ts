/**
 * command.ts —— 命令菜单弹窗
 *
 * 输入框以 `/` 开头时弹出命令菜单（对应 DeepSeek Harness 的 /compact /export
 * /feedback /goal /permission /plan /model 等）。
 * 支持方向键选择 + 回车执行 / 点击执行。
 */

import { icon } from '../icons';
import type { CommandItem } from '../types';

const COMMANDS: CommandItem[] = [
  { name: 'plan', label: '/plan', desc: '生成构建计划', icon: 'list' },
  { name: 'permission', label: '/permission', desc: '设置权限级别', icon: 'shield' },
  { name: 'model', label: '/model', desc: '选择模型', icon: 'model' },
  { name: 'compact', label: '/compact', desc: '压缩历史上下文', icon: 'list' },
  { name: 'export', label: '/export', desc: '导出运行轨迹', icon: 'file' },
  { name: 'feedback', label: '/feedback', desc: '反馈运行结果', icon: 'profile' },
  { name: 'goal', label: '/goal', desc: '设定本次目标', icon: 'build' },
  { name: 'help', label: '/help', desc: '查看可用命令', icon: 'search' },
];

export interface CommandHandlers {
  onCommand: (name: string) => void;
  onClose: () => void;
}

/**
 * 为输入框绑定命令菜单逻辑。
 * 返回 cleanup（移除监听）。
 */
export function attachCommandMenu(
  input: HTMLTextAreaElement,
  h: CommandHandlers,
): () => void {
  const menu = document.createElement('div');
  menu.className = 'cmd-menu';
  menu.style.display = 'none';
  // 菜单跟随输入框（输入框相对定位容器）
  const holder = input.closest('.builder');
  if (holder) {
    (holder as HTMLElement).style.position = 'relative';
    holder.appendChild(menu);
  } else {
    input.parentElement?.appendChild(menu);
  }

  let active = 0;
  let filter = '';

  function render(): void {
    const list = filter ? COMMANDS.filter((c) => c.name.includes(filter)) : COMMANDS;
    menu.innerHTML =
      '<div class="cmd-title">命令</div>' +
      list
        .map(
          (c, i) =>
            `<div class="cmd-item${i === active ? ' on' : ''}" data-cmd="${c.name}">
               ${icon(c.icon as 'list', 15)}
               <span class="cmd-name">${c.label}</span>
               <span class="cmd-desc">${c.desc}</span>
             </div>`,
        )
        .join('');
    menu.querySelectorAll('.cmd-item').forEach((el, i) => {
      el.addEventListener('mouseenter', () => {
        active = i;
        render();
      });
      el.addEventListener('click', () => {
        const name = el.getAttribute('data-cmd')!;
        hide();
        h.onCommand(name);
      });
    });
  }

  function show(): void {
    menu.style.display = 'block';
    active = 0;
    render();
  }
  function hide(): void {
    menu.style.display = 'none';
    h.onClose();
  }

  function onKey(ev: KeyboardEvent): void {
    const text = input.value;
    const isCmd = text.startsWith('/') && !text.includes(' ');
    const visible = menu.style.display === 'block';

    // 输入 / 开头时弹出
    if (isCmd && !visible) {
      show();
      filter = text.slice(1);
    }
    if (visible) {
      if (ev.key === 'ArrowDown') {
        ev.preventDefault();
        active = Math.min(active + 1, COMMANDS.length - 1);
        render();
      } else if (ev.key === 'ArrowUp') {
        ev.preventDefault();
        active = Math.max(active - 1, 0);
        render();
      } else if (ev.key === 'Enter') {
        const shown = filter
          ? COMMANDS.filter((c) => c.name.includes(filter))
          : COMMANDS;
        if (shown[active]) {
          ev.preventDefault();
          hide();
          h.onCommand(shown[active].name);
        }
      } else if (ev.key === 'Escape') {
        ev.preventDefault();
        hide();
      } else {
        // 更新过滤
        filter = text.startsWith('/') ? text.slice(1) : '';
        render();
      }
    }
  }

  const onInput = () => {
    const isCmd = input.value.startsWith('/') && !input.value.includes(' ');
    if (isCmd && menu.style.display !== 'block') {
      show();
      filter = input.value.slice(1);
      render();
    } else if (!isCmd && menu.style.display === 'block') {
      hide();
    }
  };

  input.addEventListener('keydown', onKey);
  input.addEventListener('input', onInput);

  // 点击外部关闭
  const onDoc = (ev: MouseEvent) => {
    if (!menu.contains(ev.target as Node)) hide();
  };
  document.addEventListener('mousedown', onDoc);

  return () => {
    input.removeEventListener('keydown', onKey);
    input.removeEventListener('input', onInput);
    document.removeEventListener('mousedown', onDoc);
    menu.remove();
  };
}
