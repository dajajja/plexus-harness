/**
 * markdown.ts —— 助手正文的 Markdown 渲染（对齐 DeepSeek Harness 的排版能力）
 *
 * DSH 的正文排版由客户端渲染决定，它支持的是 GFM：标题、列表（含有序/嵌套）、
 * 表格、围栏代码块、引用、分隔线、加粗/斜体/删除线、行内代码、链接、
 * http(s) 图片；并且**不透传原生 HTML、不渲染 mermaid**（流程图用代码块里的框图）。
 *
 * 本文件按同一套能力实现，零依赖，输入 Markdown、输出 HTML 字符串，供 console.ts 使用。
 *
 * 与 CommonMark 的唯一差别：段落内的单个换行渲染成 <br/>。
 * 模型经常只写单换行来分点，这样更接近它想要的版式（也是本文件刻意保留的行为）。
 */

/** HTML 转义：正文先转义，禁止原生 HTML 透传 */
export function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!,
  );
}

const HTTP = /^https?:\/\//i;

/** 行内元素：行内代码 / 图片 / 链接 / 强调 / 删除线 */
function inline(raw: string): string {
  // 1) 先摘出行内代码，避免里面的记号被后续规则命中
  const codes: string[] = [];
  let t = raw.replace(/`([^`]+)`/g, (_m, code: string) => {
    codes.push(code);
    return `\u0000${codes.length - 1}\u0000`;
  });
  t = escapeHtml(t);
  // 2) 图片与链接（只认 http(s)，相对路径与其它协议保持原文）
  t = t.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (m, alt: string, url: string) =>
    HTTP.test(url) ? `<img class="md-img" src="${url}" alt="${alt}" loading="lazy">` : m,
  );
  t = t.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, text: string, url: string) =>
    HTTP.test(url) ? `<a class="md-link" href="${url}" target="_blank" rel="noreferrer">${text}</a>` : m,
  );
  // 3) 裸链接
  t = t.replace(/(^|[\s(（])(https?:\/\/[^\s<)）]+)/g, (_m, pre: string, url: string) =>
    `${pre}<a class="md-link" href="${url}" target="_blank" rel="noreferrer">${url}</a>`,
  );
  // 4) 强调
  t = t.replace(/\*\*\*([^*]+)\*\*\*/g, '<b><i>$1</i></b>');
  t = t.replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>');
  t = t.replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?=[^*\w]|$)/g, '$1<i>$2</i>');
  t = t.replace(/~~([^~]+)~~/g, '<s>$1</s>');
  // 5) 还原行内代码
  t = t.replace(/\u0000(\d+)\u0000/g, (_m, i: string) =>
    `<code class="md-code">${escapeHtml(codes[Number(i)] ?? '')}</code>`,
  );
  return t;
}

/** 围栏代码块：带语言标签 + 复制按钮（复制按钮由 console.ts 事件委托处理） */
function codeBlock(code: string, lang: string): string {
  return (
    '<div class="md-code-block">' +
    `<div class="md-code-bar"><span class="md-code-lang">${escapeHtml(lang || 'text')}</span>` +
    '<button class="md-copy" type="button" title="复制代码">复制</button></div>' +
    `<pre class="md-pre"><code>${escapeHtml(code)}</code></pre></div>`
  );
}

function splitRow(line: string): string[] {
  let s = line.trim();
  if (s.startsWith('|')) s = s.slice(1);
  if (s.endsWith('|')) s = s.slice(0, -1);
  return s.split(/(?<!\\)\|/).map((c) => c.replace(/\\\|/g, '|').trim());
}

function isTableSep(line: string): boolean {
  const s = line.trim();
  if (!s.includes('-')) return false;
  return /^\|?[\s:|-]+\|?$/.test(s) && splitRow(s).every((c) => /^:?-+:?$/.test(c));
}

function alignOf(cell: string): string {
  const s = cell.trim();
  const left = s.startsWith(':');
  const right = s.endsWith(':');
  return left && right ? 'center' : right ? 'right' : left ? 'left' : '';
}

function table(header: string[], aligns: string[], rows: string[][]): string {
  const cell = (tag: 'th' | 'td', content: string, k: number): string =>
    `<${tag}${aligns[k] ? ` style="text-align:${aligns[k]}"` : ''}>${inline(content)}</${tag}>`;
  const head = header.map((c, k) => cell('th', c, k)).join('');
  const body = rows
    .map((r) => `<tr>${header.map((_c, k) => cell('td', r[k] ?? '', k)).join('')}</tr>`)
    .join('');
  return `<table class="md-table"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

interface FlatItem {
  indent: number;
  ordered: boolean;
  text: string;
}

function renderItemText(text: string): string {
  const task = /^\[([ xX])\]\s+(.*)$/.exec(text);
  if (task) {
    const box = (task[1] ?? '').toLowerCase() === 'x' ? '☑' : '☐';
    return `<span class="md-task">${box}</span> ${inline(task[2] ?? '')}`;
  }
  return inline(text);
}

/** 同一缩进层级上，按有序/无序切分出一个列表 */
function buildList(items: FlatItem[], start: number, indent: number): { html: string; next: number } {
  const first = items[start]!;
  const tag = first.ordered ? 'ol' : 'ul';
  const cls = first.ordered ? 'md-ol' : 'md-ul';
  let html = '';
  let i = start;
  while (i < items.length) {
    const it = items[i]!;
    if (it.indent < indent || it.ordered !== first.ordered) break;
    let body = renderItemText(it.text);
    let next = i + 1;
    const child = items[next];
    if (child && child.indent > indent) {
      const sub = buildList(items, next, child.indent);
      body += sub.html;
      next = sub.next;
    }
    html += `<li>${body}</li>`;
    i = next;
  }
  return { html: `<${tag} class="${cls}">${html}</${tag}>`, next: i };
}

function renderList(items: FlatItem[]): string {
  let html = '';
  let i = 0;
  while (i < items.length) {
    const r = buildList(items, i, items[i]!.indent);
    html += r.html;
    i = r.next;
  }
  return html;
}

/** 连续列表行（含缩进续行）→ HTML */
function list(lines: string[], start: number): { html: string; next: number } {
  const items: FlatItem[] = [];
  let i = start;
  while (i < lines.length) {
    const line = lines[i] ?? '';
    const m = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/.exec(line);
    if (m) {
      items.push({
        indent: (m[1] ?? '').replace(/\t/g, '  ').length,
        ordered: /^\d/.test(m[2] ?? ''),
        text: m[3] ?? '',
      });
      i += 1;
      continue;
    }
    // 续行：缩进 ≥2 的非空行接到上一个条目
    const last = items[items.length - 1];
    if (last && /^\s{2,}\S/.test(line)) {
      last.text += ' ' + line.trim();
      i += 1;
      continue;
    }
    break;
  }
  return { html: renderList(items), next: i };
}

/** Markdown → HTML（块级 + 行内），流式过程中可整段重复调用 */
export function renderMarkdown(src: string): string {
  const lines = src.replace(/\r\n?/g, '\n').split('\n');
  const out: string[] = [];
  const para: string[] = [];
  const flush = (): void => {
    if (para.length) {
      out.push(`<p>${para.map(inline).join('<br/>')}</p>`);
      para.length = 0;
    }
  };

  let i = 0;
  while (i < lines.length) {
    const line = lines[i] ?? '';

    // 围栏代码块（``` 或 ~~~，未闭合时按已收到的内容渲染）
    const fence = /^\s{0,3}(`{3,}|~{3,})\s*([\w+#.-]*)\s*$/.exec(line);
    if (fence) {
      flush();
      const marker = fence[1]!;
      const lang = fence[2] ?? '';
      const close = new RegExp('^\\s{0,3}' + marker[0] + '{' + marker.length + ',}\\s*$');
      const buf: string[] = [];
      i += 1;
      while (i < lines.length) {
        const cur = lines[i] ?? '';
        if (close.test(cur)) { i += 1; break; }
        buf.push(cur);
        i += 1;
      }
      out.push(codeBlock(buf.join('\n'), lang));
      continue;
    }

    // 空行
    if (!line.trim()) { flush(); i += 1; continue; }

    // 标题（# 越多级别越低，样式按 DSH 的层级压缩到 h2~h4）
    const heading = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line);
    if (heading) {
      flush();
      const level = heading[1]!.length;
      const tag = level <= 2 ? 'h2' : level === 3 ? 'h3' : 'h4';
      out.push(`<${tag} class="md-${tag}">${inline(heading[2] ?? '')}</${tag}>`);
      i += 1;
      continue;
    }

    // 分隔线
    if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(line)) {
      flush();
      out.push('<hr class="md-hr">');
      i += 1;
      continue;
    }

    // 引用
    if (/^\s{0,3}>\s?/.test(line)) {
      flush();
      const buf: string[] = [];
      while (i < lines.length && /^\s{0,3}>\s?/.test(lines[i] ?? '')) {
        buf.push((lines[i] ?? '').replace(/^\s{0,3}>\s?/, ''));
        i += 1;
      }
      out.push(`<blockquote class="md-quote">${renderMarkdown(buf.join('\n'))}</blockquote>`);
      continue;
    }

    // 表格：本行含 |，且下一行是分隔行
    if (line.includes('|') && isTableSep(lines[i + 1] ?? '')) {
      flush();
      const header = splitRow(line);
      const aligns = splitRow(lines[i + 1] ?? '').map(alignOf);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && (lines[i] ?? '').trim() && (lines[i] ?? '').includes('|')) {
        rows.push(splitRow(lines[i] ?? ''));
        i += 1;
      }
      out.push(table(header, aligns, rows));
      continue;
    }

    // 列表
    if (/^\s*([-*+]|\d{1,9}[.)])\s+/.test(line)) {
      flush();
      const r = list(lines, i);
      out.push(r.html);
      i = r.next;
      continue;
    }

    para.push(line.trim());
    i += 1;
  }

  flush();
  return out.join('\n');
}
