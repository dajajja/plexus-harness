import { icon } from '../icons';
import { getModels } from '../types';

export interface TopbarHandlers {
  onModelChange: (model: string) => void;
}

export function renderTopbar(h: TopbarHandlers): HTMLElement {
  const bar = document.createElement('div');
  bar.className = 'topbar';
  bar.innerHTML = `
    <div class="spacer"></div>
    <div class="model-select">
      ${icon('model', 15)}
      <select title="选择模型">
        ${getModels().map((m) => `<option>${m}</option>`).join('')}
      </select>
    </div>
  `;
  const select = bar.querySelector('select')!;
  select.addEventListener('change', () => h.onModelChange(select.value));
  return bar;
}
