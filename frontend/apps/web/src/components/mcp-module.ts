/**
 * mcp-module.ts —— 设置页里的「MCP 服务」模块
 *
 * MCP server 的增删改、连接/断开、配置落盘都由后端 MCPManager 负责，
 * 本模块只做表单与状态展示：操作即时生效，不依赖设置弹窗的保存按钮。
 */

import { icon } from '../icons';
import {
  connectMCPServer,
  deleteMCPServer,
  disconnectMCPServer,
  fetchMCPServers,
  reloadMCP,
  saveMCPServer,
  type MCPServerInfo,
  type MCPTransport,
  type MCPPermission,
} from '../api';
import type { Settings } from '../types';

export interface MCPModuleHandle {
  el: HTMLElement;
  destroy: () => void;
}

const TRANSPORT_LABEL: Record<MCPTransport, string> = {
  stdio: 'stdio 本地进程',
  sse: 'SSE 远程',
  streamable_http: 'Streamable HTTP',
};

const PERMISSION_LABEL: Record<MCPPermission, string> = {
  read_only: '只读',
  workspace_write: '工作区写',
  full_access: '完全访问',
};

function esc(v: unknown): string {
  return String(v ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function parseLines(text: string): string[] {
  return text.split('\n').map((s) => s.trim()).filter(Boolean);
}

function parsePairs(text: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const line of parseLines(text)) {
    const i = line.indexOf('=');
    if (i <= 0) continue;
    out[line.slice(0, i).trim()] = line.slice(i + 1).trim();
  }
  return out;
}

function pairsText(obj?: Record<string, string>): string {
  return Object.entries(obj ?? {}).map(([k, v]) => `${k}=${v}`).join('\n');
}

export function renderMCPModule(settings: Settings): MCPModuleHandle {
  const root = document.createElement('div');
  root.className = 'mcp-module';
  root.innerHTML = `
    <div class="mcp-head">
      <div class="s-hint" data-role="summary">正在读取 MCP 状态…</div>
      <div class="mcp-head-actions">
        <button class="probe-btn" type="button" data-act="reload">重新连接全部</button>
        <button class="probe-btn" type="button" data-act="add">${icon('plus', 13)} 新增 server</button>
      </div>
    </div>
    <div class="mcp-msg" data-role="msg"></div>
    <div class="mcp-list" data-role="list"></div>

    <form class="mcp-editor" data-role="editor" hidden>
      <h4 class="mcp-editor-title" data-role="editor-title">新增 MCP server</h4>
      <div class="mcp-grid">
        <label class="s-field">
          <span>名称</span>
          <input class="s-input" data-k="name" placeholder="filesystem" autocomplete="off" />
        </label>
        <label class="s-field">
          <span>传输方式</span>
          <select class="s-input" data-k="transport">
            <option value="stdio">stdio 本地进程</option>
            <option value="sse">SSE 远程</option>
            <option value="streamable_http">Streamable HTTP</option>
          </select>
        </label>
        <label class="s-field">
          <span>工具权限</span>
          <select class="s-input" data-k="permission">
            <option value="read_only">只读</option>
            <option value="workspace_write">工作区写</option>
            <option value="full_access">完全访问</option>
          </select>
        </label>
        <label class="s-field">
          <span>超时（秒）</span>
          <input class="s-input" type="number" min="1" step="1" data-k="timeout" value="60" />
        </label>
      </div>

      <div data-body="stdio">
        <label class="s-field">
          <span>命令</span>
          <input class="s-input" data-k="command" placeholder="npx / uvx / python" autocomplete="off" />
        </label>
        <label class="s-field">
          <span>参数（每行一个）</span>
          <textarea class="s-input mcp-textarea" data-k="args" rows="3"
            placeholder="-y&#10;@modelcontextprotocol/server-filesystem&#10;D:/work"></textarea>
        </label>
        <label class="s-field">
          <span>环境变量（KEY=VALUE，每行一个）</span>
          <textarea class="s-input mcp-textarea" data-k="env" rows="2"></textarea>
        </label>
        <label class="s-field">
          <span>工作目录（可选）</span>
          <input class="s-input" data-k="cwd" placeholder="D:/work" autocomplete="off" />
        </label>
      </div>

      <div data-body="remote" hidden>
        <label class="s-field">
          <span>URL</span>
          <input class="s-input" data-k="url" placeholder="http://127.0.0.1:3000/mcp" autocomplete="off" />
        </label>
        <label class="s-field">
          <span>请求头（KEY=VALUE，每行一个）</span>
          <textarea class="s-input mcp-textarea" data-k="headers" rows="2"
            placeholder="Authorization=Bearer ..."></textarea>
        </label>
      </div>

      <label class="mcp-check">
        <input type="checkbox" data-k="enabled" checked />
        <span>保存后立即连接</span>
      </label>

      <div class="mcp-editor-actions">
        <button class="mbtn ghost" type="button" data-act="cancel">取消</button>
        <button class="mbtn primary" type="submit" data-act="submit">保存并连接</button>
      </div>
    </form>
  `;

  const summaryEl = root.querySelector<HTMLElement>('[data-role="summary"]')!;
  const msgEl = root.querySelector<HTMLElement>('[data-role="msg"]')!;
  const listEl = root.querySelector<HTMLElement>('[data-role="list"]')!;
  const editor = root.querySelector<HTMLFormElement>('[data-role="editor"]')!;
  const editorTitle = root.querySelector<HTMLElement>('[data-role="editor-title"]')!;
  const submitBtn = editor.querySelector<HTMLButtonElement>('[data-act="submit"]')!;

  let servers: MCPServerInfo[] = [];
  let editing: string | null = null;
  let busy = false;

  const field = <T extends HTMLElement>(k: string): T =>
    editor.querySelector<T>(`[data-k="${k}"]`)!;

  function setMessage(text: string, kind: 'ok' | 'err' | '' = ''): void {
    msgEl.textContent = text;
    msgEl.className = `mcp-msg${kind ? ` ${kind}` : ''}`;
  }

  function applyTransport(): void {
    const t = field<HTMLSelectElement>('transport').value as MCPTransport;
    editor.querySelectorAll<HTMLElement>('[data-body]').forEach((el) => {
      const isStdio = el.getAttribute('data-body') === 'stdio';
      el.hidden = t === 'stdio' ? !isStdio : isStdio;
    });
  }

  function openEditor(server?: MCPServerInfo): void {
    editing = server?.name ?? null;
    editorTitle.textContent = server ? `编辑 MCP server：${server.name}` : '新增 MCP server';
    field<HTMLInputElement>('name').value = server?.name ?? '';
    field<HTMLInputElement>('name').disabled = Boolean(server);
    field<HTMLSelectElement>('transport').value = server?.transport ?? 'stdio';
    field<HTMLSelectElement>('permission').value = server?.permission ?? 'full_access';
    field<HTMLInputElement>('timeout').value = String(server?.timeout ?? 60);
    field<HTMLInputElement>('command').value = server?.command ?? '';
    field<HTMLTextAreaElement>('args').value = (server?.args ?? []).join('\n');
    field<HTMLTextAreaElement>('env').value = pairsText(server?.env);
    field<HTMLInputElement>('cwd').value = server?.cwd ?? '';
    field<HTMLInputElement>('url').value = server?.url ?? '';
    field<HTMLTextAreaElement>('headers').value = pairsText(server?.headers);
    field<HTMLInputElement>('enabled').checked = server?.enabled ?? true;
    submitBtn.textContent = server ? '保存修改' : '保存并连接';
    applyTransport();
    editor.hidden = false;
    setMessage('');
    field<HTMLInputElement>('name').focus();
  }

  function closeEditor(): void {
    editor.hidden = true;
    editing = null;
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

  function renderList(): void {
    if (!servers.length) {
      listEl.innerHTML = `
        <div class="mcp-empty">
          还没有配置 MCP server。点击「新增 server」接入本地或远程工具。
        </div>`;
      return;
    }
    listEl.innerHTML = servers.map((s) => {
      const connected = s.status === 'ready';
      const tools = s.tools ?? [];
      const target = s.transport === 'stdio'
        ? [s.command, ...(s.args ?? [])].filter(Boolean).join(' ')
        : s.url ?? '';
      return `
        <div class="mcp-server" data-name="${esc(s.name)}">
          <div class="mcp-server-head">
            <span class="mcp-dot ${connected ? 'on' : s.status === 'error' ? 'err' : ''}"></span>
            <strong class="mcp-server-name">${esc(s.name)}</strong>
            <span class="mcp-badge">${esc(TRANSPORT_LABEL[s.transport] ?? s.transport)}</span>
            <span class="mcp-badge">${esc(PERMISSION_LABEL[s.permission] ?? s.permission)}</span>
            <span class="mcp-server-status">${connected
              ? `已连接 · ${tools.length} 个工具`
              : s.status === 'error' ? '连接失败' : '未连接'}</span>
            <div class="mcp-server-actions">
              <button class="probe-btn" type="button" data-act="${connected ? 'disconnect' : 'connect'}">
                ${connected ? '断开' : '连接'}
              </button>
              <button class="probe-btn" type="button" data-act="edit">编辑</button>
              <button class="probe-btn danger" type="button" data-act="delete">删除</button>
            </div>
          </div>
          <div class="mcp-server-target" title="${esc(target)}">${esc(target)}</div>
          ${s.error ? `<div class="mcp-server-error">${esc(s.error)}</div>` : ''}
          ${tools.length ? `
            <div class="mcp-tools">
              ${tools.map((t) => `<span class="mcp-tool" title="${esc(t.description ?? '')}">${esc(t.name)}</span>`).join('')}
            </div>` : ''}
        </div>`;
    }).join('');
  }

  async function refresh(): Promise<void> {
    try {
      const data = await fetchMCPServers(settings);
      servers = data.servers ?? [];
      summaryEl.textContent = data.servers.length
        ? `已连接 ${data.connected}/${data.servers.length} 个 server，共 ${data.tool_count} 个工具`
        : '尚未配置 MCP server';
      summaryEl.classList.toggle('on', data.connected > 0);
      renderList();
    } catch (err) {
      summaryEl.textContent = '无法读取 MCP 状态';
      summaryEl.classList.remove('on');
      listEl.innerHTML = '';
      setMessage(err instanceof Error ? err.message : String(err), 'err');
    }
  }

  root.querySelector('[data-act="add"]')!.addEventListener('click', () => openEditor());
  root.querySelector('[data-act="reload"]')!.addEventListener('click', () => {
    void run(async () => {
      await reloadMCP(settings);
      await refresh();
      setMessage('已重新连接全部 server', 'ok');
    });
  });

  editor.querySelector('[data-act="cancel"]')!.addEventListener('click', () => closeEditor());
  field<HTMLSelectElement>('transport').addEventListener('change', () => applyTransport());

  editor.addEventListener('submit', (ev) => {
    ev.preventDefault();
    const name = field<HTMLInputElement>('name').value.trim();
    if (!name) {
      setMessage('请填写 server 名称', 'err');
      return;
    }
    const transport = field<HTMLSelectElement>('transport').value as MCPTransport;
    const stdio = transport === 'stdio';
    const timeout = Number(field<HTMLInputElement>('timeout').value) || 60;
    const wasEditing = editing !== null;
    void run(async () => {
      await saveMCPServer(settings, name, {
        transport,
        command: stdio ? field<HTMLInputElement>('command').value.trim() : '',
        args: stdio ? parseLines(field<HTMLTextAreaElement>('args').value) : [],
        env: stdio ? parsePairs(field<HTMLTextAreaElement>('env').value) : {},
        cwd: stdio ? (field<HTMLInputElement>('cwd').value.trim() || null) : null,
        url: stdio ? '' : field<HTMLInputElement>('url').value.trim(),
        headers: stdio ? {} : parsePairs(field<HTMLTextAreaElement>('headers').value),
        permission: field<HTMLSelectElement>('permission').value as MCPPermission,
        enabled: field<HTMLInputElement>('enabled').checked,
        timeout,
      });
      closeEditor();
      await refresh();
      setMessage(wasEditing ? `已保存 ${name}` : `已添加 ${name}`, 'ok');
    });
  });

  listEl.addEventListener('click', (ev) => {
    const btn = (ev.target as HTMLElement).closest<HTMLButtonElement>('[data-act]');
    if (!btn) return;
    const card = btn.closest<HTMLElement>('.mcp-server');
    const name = card?.getAttribute('data-name');
    if (!name) return;
    const server = servers.find((s) => s.name === name);
    if (!server) return;
    const act = btn.getAttribute('data-act');
    if (act === 'edit') {
      openEditor(server);
      return;
    }
    if (act === 'connect') {
      void run(async () => {
        await connectMCPServer(settings, name);
        await refresh();
        setMessage(`已连接 ${name}`, 'ok');
      });
      return;
    }
    if (act === 'disconnect') {
      void run(async () => {
        await disconnectMCPServer(settings, name);
        await refresh();
        setMessage(`已断开 ${name}`, 'ok');
      });
      return;
    }
    if (act === 'delete') {
      if (!window.confirm(`删除 MCP server「${name}」？配置会从 mcp_servers.json 移除。`)) return;
      void run(async () => {
        await deleteMCPServer(settings, name);
        if (editing === name) closeEditor();
        await refresh();
        setMessage(`已删除 ${name}`, 'ok');
      });
    }
  });

  void refresh();

  return {
    el: root,
    destroy: () => { /* 监听都挂在模块内部元素上，无需全局清理 */ },
  };
}
