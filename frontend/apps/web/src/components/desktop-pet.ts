/**
 * desktop-pet.ts —— 蜘蛛桌宠
 *
 * 浮动模式（默认）：挂在页面上的 fixed 小蜘蛛，可拖动、双击吐丝。
 * inline 模式：设置页预览用，不带拖动与 fixed 定位。
 * 动作：吐蛛丝（silk）——从腹部喷出一张完整蛛网：辐条先画、蛛丝环随后逐圈织出。
 */

export interface PetConfig {
  enabled?: boolean;
  /** 蜘蛛身体基准尺寸（px），80–220 */
  size?: number;
}

export interface DesktopPet {
  el: HTMLElement;
  setConfig: (c: PetConfig) => void;
  playSilk: () => void;
  destroy: () => void;
}

let uidSeq = 0;

/** 蜘蛛本体：渐变腹部 + 弯折步足 + 大眼高光，浅/深色主题由 CSS 覆盖 */
function spiderSvg(uid: string): string {
  return `
  <svg class="pet-svg" viewBox="0 0 120 110" aria-hidden="true">
    <defs>
      <radialGradient id="${uid}-abd" cx="35%" cy="28%" r="85%">
        <stop offset="0%" stop-color="#6d7587"/>
        <stop offset="45%" stop-color="#3d4350"/>
        <stop offset="100%" stop-color="#23272f"/>
      </radialGradient>
      <radialGradient id="${uid}-head" cx="38%" cy="30%" r="80%">
        <stop offset="0%" stop-color="#7d8699"/>
        <stop offset="55%" stop-color="#4a5160"/>
        <stop offset="100%" stop-color="#2b303a"/>
      </radialGradient>
    </defs>

    <g class="pet-legs pet-legs-l">
      <path d="M50 40 L34 24 L20 10"/>
      <path d="M47 47 L28 38 L8 26"/>
      <path d="M47 55 L26 56 L6 58"/>
      <path d="M50 63 L32 74 L14 86"/>
    </g>
    <g class="pet-legs pet-legs-r">
      <path d="M70 40 L86 24 L100 10"/>
      <path d="M73 47 L92 38 L112 26"/>
      <path d="M73 55 L94 56 L114 58"/>
      <path d="M70 63 L88 74 L106 86"/>
    </g>

    <ellipse class="pet-abdomen" cx="60" cy="66" rx="23" ry="27" fill="url(#${uid}-abd)"/>
    <g class="pet-mark">
      <circle cx="60" cy="57" r="2.1"/>
      <circle cx="60" cy="67" r="2.6"/>
      <circle cx="60" cy="77" r="2.1"/>
    </g>

    <circle class="pet-head" cx="60" cy="36" r="15" fill="url(#${uid}-head)"/>
    <circle class="pet-eye-white" cx="54" cy="33" r="4.6"/>
    <circle class="pet-eye-white" cx="66" cy="33" r="4.6"/>
    <circle class="pet-eye-white" cx="47.5" cy="27.5" r="1.7"/>
    <circle class="pet-eye-white" cx="72.5" cy="27.5" r="1.7"/>
    <circle class="pet-pupil" cx="55.2" cy="34" r="2.1"/>
    <circle class="pet-pupil" cx="67.2" cy="34" r="2.1"/>
    <circle class="pet-glint" cx="53.4" cy="31.8" r="1"/>
    <circle class="pet-glint" cx="65.4" cy="31.8" r="1"/>
    <path class="pet-mouth" d="M55 42 Q60 46 65 42"/>

    <g class="pet-spinner" data-role="spinner">
      <circle cx="60" cy="92" r="2.6"/>
    </g>
  </svg>`;
}

/** 蛛网：10 根辐条 + 4 圈带下垂弧度的蛛丝环，pathLength=1 便于描边生长动画 */
function webSvg(): string {
  const spokes = 10;
  const lines: string[] = [];
  for (let i = 0; i < spokes; i += 1) {
    const a = (i / spokes) * Math.PI * 2;
    lines.push(
      `<line pathLength="1" x1="0" y1="0" x2="${(Math.cos(a) * 104).toFixed(1)}" y2="${(Math.sin(a) * 104).toFixed(1)}" style="--i:${i}"/>`,
    );
  }
  const ringPaths = [30, 52, 74, 96].map((r, ri) => {
    let d = '';
    for (let i = 0; i < spokes; i += 1) {
      const a1 = (i / spokes) * Math.PI * 2;
      const a2 = ((i + 1) / spokes) * Math.PI * 2;
      const am = (a1 + a2) / 2;
      const x1 = Math.cos(a1) * r;
      const y1 = Math.sin(a1) * r;
      const x2 = Math.cos(a2) * r;
      const y2 = Math.sin(a2) * r;
      const cx = Math.cos(am) * r * 0.86;
      const cy = Math.sin(am) * r * 0.86;
      d += `${i === 0 ? 'M' : 'L'}${x1.toFixed(1)} ${y1.toFixed(1)} Q${cx.toFixed(1)} ${cy.toFixed(1)} ${x2.toFixed(1)} ${y2.toFixed(1)} `;
    }
    return `<path pathLength="1" d="${d}" style="--i:${spokes + ri * 2}"/>`;
  });
  return `
    <svg class="pet-web-svg" viewBox="-115 -115 230 230" aria-hidden="true">
      <g class="pet-web-spokes">${lines.join('')}</g>
      <g class="pet-web-rings">${ringPaths.join('')}</g>
    </svg>`;
}

export function createDesktopPet(
  cfg: PetConfig = {},
  opts: {
    inline?: boolean;
    /** 通过右键菜单修改后回调（用于持久化到设置） */
    onConfigChange?: (c: PetConfig) => void;
  } = {},
): DesktopPet {
  const inline = opts.inline === true;
  let size = clampSize(cfg.size);
  let enabled = cfg.enabled !== false;
  uidSeq += 1;
  const el = document.createElement('div');
  el.className = inline ? 'pet pet-inline' : 'pet';
  el.title = '蜘蛛桌宠（拖动移动 · 双击吐丝 · 右键设置）';
  el.innerHTML = spiderSvg(`pet-g${uidSeq}`);
  if (!enabled) el.classList.add('pet-hidden');

  function applySize(): void {
    el.style.setProperty('--pet-size', `${size}px`);
  }
  applySize();

  function notify(): void {
    opts.onConfigChange?.({ enabled, size });
  }

  // ---------- 右键菜单：显示开关 + 大小 ----------
  let menu: HTMLElement | null = null;

  function closeMenu(): void {
    if (!menu) return;
    menu.remove();
    menu = null;
    document.removeEventListener('mousedown', onDocDown, true);
    document.removeEventListener('keydown', onDocKey, true);
  }
  function onDocDown(ev: MouseEvent): void {
    if (menu && !menu.contains(ev.target as Node)) closeMenu();
  }
  function onDocKey(ev: KeyboardEvent): void {
    if (ev.key === 'Escape') closeMenu();
  }

  function openMenu(x: number, y: number): void {
    closeMenu();
    menu = document.createElement('div');
    menu.className = 'pet-menu';
    menu.innerHTML = `
      <div class="pet-menu-head">蜘蛛桌宠</div>
      <label class="pet-menu-row">
        <span>显示桌宠</span>
        <input type="checkbox" data-role="menu-enabled" ${enabled ? 'checked' : ''}/>
      </label>
      <div class="pet-menu-row">
        <span>大小</span>
        <input type="range" data-role="menu-size" min="80" max="220" step="5" value="${size}"/>
        <span class="pet-menu-size" data-role="menu-size-val">${size}px</span>
      </div>`;
    document.body.appendChild(menu);
    const rect = menu.getBoundingClientRect();
    menu.style.left = `${Math.max(8, Math.min(x, window.innerWidth - rect.width - 8))}px`;
    menu.style.top = `${Math.max(8, Math.min(y, window.innerHeight - rect.height - 8))}px`;

    menu.addEventListener('mousedown', (ev) => ev.stopPropagation());
    const sizeInput = menu.querySelector<HTMLInputElement>('[data-role="menu-size"]')!;
    const sizeVal = menu.querySelector<HTMLElement>('[data-role="menu-size-val"]')!;
    sizeInput.addEventListener('input', () => {
      size = clampSize(Number(sizeInput.value));
      sizeVal.textContent = `${size}px`;
      applySize();
      notify();
    });
    const enableInput = menu.querySelector<HTMLInputElement>('[data-role="menu-enabled"]')!;
    enableInput.addEventListener('change', () => {
      enabled = enableInput.checked;
      el.classList.toggle('pet-hidden', !enabled);
      notify();
    });

    document.addEventListener('mousedown', onDocDown, true);
    document.addEventListener('keydown', onDocKey, true);
  }

  // ---------- 吐蛛丝：喷出一张网 ----------
  let silkBusy = false;
  function playSilk(): void {
    if (silkBusy) return;
    silkBusy = true;
    const spinner = el.querySelector<SVGGElement>('[data-role="spinner"]')!;
    const web = document.createElement('div');
    web.className = 'pet-web';
    web.innerHTML = webSvg();
    el.appendChild(web);
    el.classList.add('pet-silking');
    spinner.classList.add('on');
    // 双 rAF：先让初始态（缩小/透明）完成布局，再加 open 触发过渡
    requestAnimationFrame(() => requestAnimationFrame(() => web.classList.add('open')));
    window.setTimeout(() => {
      web.classList.remove('open');
      spinner.classList.remove('on');
      window.setTimeout(() => {
        web.remove();
        el.classList.remove('pet-silking');
        silkBusy = false;
      }, 500);
    }, 2000);
  }

  if (!inline) {
    el.addEventListener('dblclick', playSilk);
    el.addEventListener('click', () => el.classList.add('pet-wiggle'));
    el.addEventListener('contextmenu', (ev) => {
      ev.preventDefault();
      openMenu(ev.clientX, ev.clientY);
    });

    // ---------- 拖动（pointer events，鼠标/触屏通吃） ----------
    let dragging = false;
    let dx = 0;
    let dy = 0;
    el.addEventListener('pointerdown', (ev) => {
      if (ev.button !== 0) return;   // 右键留给菜单，不启动拖动
      dragging = true;
      const rect = el.getBoundingClientRect();
      dx = ev.clientX - rect.left;
      dy = ev.clientY - rect.top;
      el.setPointerCapture(ev.pointerId);
      ev.preventDefault();
    });
    el.addEventListener('pointermove', (ev) => {
      if (!dragging) return;
      const w = el.offsetWidth;
      const h = el.offsetHeight;
      const x = Math.min(Math.max(ev.clientX - dx, 4), window.innerWidth - w - 4);
      const y = Math.min(Math.max(ev.clientY - dy, 4), window.innerHeight - h - 4);
      el.style.left = `${x}px`;
      el.style.top = `${y}px`;
      el.style.right = 'auto';
      el.style.bottom = 'auto';
    });
    el.addEventListener('pointerup', () => { dragging = false; });
    el.addEventListener('pointercancel', () => { dragging = false; });
  }

  function setConfig(c: PetConfig): void {
    const next = clampSize(c.size);
    if (next !== size) {
      size = next;
      applySize();
    }
    enabled = c.enabled !== false;
    // inline 预览不受「显示开关」影响，否则预览会直接消失
    el.classList.toggle('pet-hidden', !enabled && !inline);
  }

  return {
    el,
    setConfig,
    playSilk,
    destroy: () => {
      closeMenu();
      el.remove();
    },
  };
}

function clampSize(v?: number): number {
  const n = typeof v === 'number' && Number.isFinite(v) ? Math.round(v) : 120;
  return Math.min(Math.max(n, 80), 220);
}
