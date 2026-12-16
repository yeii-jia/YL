/* EchoWay · 轻提示（toast） */

import { $, escapeHtml } from './util.js';

function iconFor(kind) {
  if (kind === 'success') return 'i-check';
  if (kind === 'error') return 'i-x';
  return 'i-info';
}

/**
 * 统一提示：kind = info | success | error
 * 最多同时显示 3 条；自动消失，可手动关闭。
 */
export function toast(message, { kind = 'info', title = '', duration } = {}) {
  const wrap = $('#toasts');
  if (!wrap) return null;
  // 去重：相同文案的提示不重复堆叠
  const text = String(message == null ? '' : message);
  for (const child of Array.from(wrap.children)) {
    if (child.dataset.msg === text && !child.classList.contains('is-out')) {
      return child;
    }
  }
  while (wrap.children.length >= 3) {
    const first = wrap.firstElementChild;
    if (first) first.remove();
  }
  const el = document.createElement('div');
  el.className = `toast${kind === 'success' ? ' is-success' : kind === 'error' ? ' is-error' : ''}`;
  el.dataset.msg = text;
  el.setAttribute('role', kind === 'error' ? 'alert' : 'status');
  el.innerHTML = `<svg class="t-ico" aria-hidden="true"><use href="#${iconFor(kind)}"/></svg>`
    + `<span class="t-msg">${title ? `<b>${escapeHtml(title)}</b> · ` : ''}${escapeHtml(text)}</span>`
    + '<button type="button" class="t-close" aria-label="关闭提示"><svg class="ico" aria-hidden="true"><use href="#i-x"/></svg></button>';
  const close = () => {
    if (!el.isConnected || el.classList.contains('is-out')) return;
    el.classList.add('is-out');
    window.setTimeout(() => { try { el.remove(); } catch { /* noop */ } }, 280);
  };
  const closeBtn = el.querySelector('.t-close');
  if (closeBtn) closeBtn.addEventListener('click', close);
  wrap.appendChild(el);
  const ms = duration ?? (kind === 'error' ? 6500 : 4000);
  window.setTimeout(close, ms);
  return el;
}
