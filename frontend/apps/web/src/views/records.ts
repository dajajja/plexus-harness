/**
 * records.ts —— 会话记录页
 *
 * 按会话展示每次构建的运行记录（可回看事件轨迹），并有概览统计。
 */

import { icon } from '../icons';
import type { RunRecord } from '../types';

export function renderRecords(records: RunRecord[]): HTMLElement {
  const page = document.createElement('div');
  page.className = 'page';
  page.innerHTML = `
    <div class="page-head">
      <h2>运行记录</h2>
      <p class="page-sub">当前会话内的所有构建，可回看完整轨迹</p>
    </div>
    <div class="stat-row">
      <div class="stat"><span class="num">${records.length}</span><span class="lbl">总构建</span></div>
      <div class="stat"><span class="num">${records.filter((r) => r.status === 'done').length}</span><span class="lbl">已完成</span></div>
      <div class="stat"><span class="num">${records.reduce((n, r) => n + r.events.length, 0)}</span><span class="lbl">事件数</span></div>
    </div>
    <div class="rec-list">
      ${
        records.length
          ? records
              .slice()
              .reverse()
              .map(
                (r) => `
                  <div class="rec" data-id="${r.id}">
                    <div class="rec-top">
                      <span class="rec-status ${r.status}">${statusText(r.status)}</span>
                      <span class="rec-input">${escapeHtml(r.input)}</span>
                      <span class="rec-model">${escapeHtml(r.model)}</span>
                      <span class="rec-time">${fmt(r.at)}</span>
                    </div>
                    <div class="rec-events">
                      ${r.events
                        .map(
                          (e) =>
                            `<span class="rec-evt ${e.kind}">${label(e.kind)} · ${escapeHtml(
                              e.text.slice(0, 40),
                            )}</span>`,
                        )
                        .join('')}
                    </div>
                  </div>
                `,
              )
              .join('')
          : '<div class="empty">暂无构建记录 —— 在「构建」页发起一次任务</div>'
      }
    </div>
  `;
  return page;
}

function statusText(s: string): string {
  return { running: '运行中', done: '完成', stopped: '已停止', error: '出错' }[s] ?? s;
}
function label(kind: string): string {
  return { thinking: '思考', tool_call: '工具', tool_result: '结果', end: '完成' }[kind] ?? kind;
}
function fmt(t: number): string {
  const d = new Date(t);
  return `${d.getHours()}:${String(d.getMinutes()).padStart(2, '0')}`;
}
function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!,
  );
}
