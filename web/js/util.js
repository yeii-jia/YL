/* EchoWay · 通用小工具（无依赖） */

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

export const LANG_META = {
  yue: { badge: '粤', name: '粤语', tag: '中文' },
  zh: { badge: '普', name: '普通话', tag: '中文' },
  en: { badge: 'EN', name: 'English', tag: 'English' },
};

/** 把后端返回的 language 归一到 yue | zh | en（识别不了返回空串） */
export function normalizeLang(value) {
  const v = String(value || '').trim().toLowerCase();
  if (!v) return '';
  if (v.startsWith('yue') || v.includes('cantonese') || v.startsWith('zh-hk') || v.startsWith('zh_hk') || v === 'hk') return 'yue';
  if (v.startsWith('en') || v.includes('english')) return 'en';
  if (v.startsWith('zh') || v.startsWith('cmn') || v.includes('mandarin') || v.includes('chinese')) return 'zh';
  return '';
}

export function langMeta(lang) {
  return LANG_META[normalizeLang(lang)] || LANG_META.zh;
}

export function langName(lang) {
  const l = normalizeLang(lang);
  return l ? LANG_META[l].name : '未知语言';
}

/** 取翻译条目的可用文本（空串表示没有） */
export function pickText(entry) {
  return entry && typeof entry.text === 'string' && entry.text.trim() ? entry.text : '';
}

/**
 * 朗读文本选择（与后端「同族读原文 / 跨族读译文」语义一致）：
 * - myLang = en：英文源读原文；否则读 en 译文；
 * - myLang = zh / yue：源为中文家族（zh / yue）读原文；英文源读 zh 译文。
 * 返回 { text, target, source? } 或 null（没有可朗读文本）。
 */
export function readPlan(cap, myLang) {
  const lang = normalizeLang(cap && cap.lang) || 'zh';
  const tr = (cap && cap.translations) || {};
  const my = normalizeLang(myLang) || 'zh';
  if (my === 'en') {
    if (lang === 'en') return { text: cap.text, target: 'en', source: true };
    const en = pickText(tr.en);
    return en ? { text: en, target: 'en' } : null;
  }
  if (lang === 'zh' || lang === 'yue') return { text: cap.text, target: lang, source: true };
  const zh = pickText(tr.zh);
  return zh ? { text: zh, target: 'zh' } : null;
}

/** 浏览器朗读用的语言标签（粤语用香港粤语包，普通话用大陆包） */
export function browserVoiceLangTag(lang) {
  const l = normalizeLang(lang) || 'zh';
  return { yue: 'yue-Hant-HK', zh: 'zh-CN', en: 'en-US' }[l];
}

/**
 * 从浏览器语音包里挑对应语言的一个；没有返回 null（不拿错语言硬读）。
 * 粤语认 yue / zh-HK，普通话认 zh-CN / cmn 等（避开 zh-HK 粤语包），English 认 en。
 */
export function pickBrowserVoice(voices, lang) {
  const l = normalizeLang(lang) || 'zh';
  const list = Array.isArray(voices) ? voices.filter((v) => v && (v.lang || v.name)) : [];
  const tag = (v) => String(v.lang || '').replace(/_/g, '-').toLowerCase();
  const name = (v) => String(v.name || '').toLowerCase();
  const tiers = {
    yue: [
      (v) => tag(v).startsWith('yue'),
      (v) => tag(v).startsWith('zh-hk'),
      (v) => name(v).includes('cantonese') || name(v).includes('粤'),
    ],
    zh: [
      (v) => tag(v).startsWith('zh-cn') || tag(v).startsWith('cmn-hans-cn'),
      (v) => tag(v).startsWith('zh-hans') || tag(v).startsWith('cmn'),
      (v) => tag(v).startsWith('zh-tw') || tag(v).startsWith('zh-hant'),
      (v) => tag(v).startsWith('zh') && !tag(v).startsWith('zh-hk'),
      (v) => name(v).includes('mandarin') || name(v).includes('普通话'),
    ],
    en: [
      (v) => tag(v).startsWith('en-us'),
      (v) => tag(v).startsWith('en-gb'),
      (v) => tag(v).startsWith('en'),
    ],
  }[l];
  for (const match of tiers) {
    const hits = list.filter(match);
    if (hits.length) return hits.find((v) => v.default) || hits.find((v) => v.localService) || hits[0];
  }
  return null;
}

export const pad2 = (n) => String(n).padStart(2, '0');

export function fmtClock(ts) {
  const d = new Date(Number(ts) || Date.now());
  if (Number.isNaN(d.getTime())) return '--:--:--';
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
}

export function fmtDateTime(ts) {
  const d = new Date(Number(ts) || Date.now());
  if (Number.isNaN(d.getTime())) return '—';
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
}

export function fmtDate(ts) {
  const d = new Date(Number(ts) || Date.now());
  if (Number.isNaN(d.getTime())) return '—';
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

/** 毫秒 → "1.2s"（无数据 → "—"） */
export function fmtSec(ms) {
  if (ms == null || ms === '') return '—';
  const n = Number(ms);
  if (!Number.isFinite(n)) return '—';
  return `${(Math.max(0, n) / 1000).toFixed(1)}s`;
}

export function clamp(n, min, max) {
  return Math.min(max, Math.max(min, n));
}

export function escapeHtml(value) {
  return String(value == null ? '' : value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function uid(prefix = 'c') {
  return `${prefix}_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
}

/** 语速整数（-20..20）→ 契约格式 "+10%" / "-5%" / "+0%" */
export function rateParam(rate) {
  const n = clamp(Math.round(Number(rate) || 0), -20, 20);
  return `${n >= 0 ? '+' : ''}${n}%`;
}

export function rateText(rate) {
  const n = clamp(Math.round(Number(rate) || 0), -20, 20);
  return `${n >= 0 ? '+' : ''}${n}%`;
}

/** 输入框 / 文本域 / 下拉 / 可编辑区域聚焦时，不触发单键快捷键 */
export function isEditableTarget(target) {
  const el = target instanceof Element ? target : null;
  if (!el) return false;
  if (el.isContentEditable) return true;
  const tag = el.tagName;
  if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (tag === 'INPUT') {
    const type = (el.getAttribute('type') || 'text').toLowerCase();
    return !['button', 'checkbox', 'radio', 'range', 'submit', 'reset', 'file'].includes(type);
  }
  return !!el.closest('[contenteditable="true"]');
}

/** 按住空格说话时，影响交互控件默认行为的区域不触发 */
export function isInteractiveTarget(target) {
  const el = target instanceof Element ? target : null;
  if (!el) return false;
  if (isEditableTarget(el)) return true;
  return !!el.closest('button, a[href], summary, [role="button"], [role="tab"], [role="switch"], [role="radio"], [role="slider"], [role="option"], label, video, audio');
}

/** body 之外的浮层是否打开（大屏 / 清空弹窗） */
export function overlayOpen() {
  const bs = document.getElementById('bigscreen');
  const modal = document.getElementById('clear-modal');
  return (bs && !bs.hidden) || (modal && !modal.hidden);
}

/** 读屏播报（同时写入大屏内的 aria-live 区域，若大屏打开） */
export function announce(text) {
  const value = String(text || '').trim();
  if (!value) return;
  const nodes = [document.getElementById('sr-announcer')];
  const bs = document.getElementById('bigscreen');
  if (bs && !bs.hidden) nodes.push(document.getElementById('bs-announcer'));
  for (const node of nodes) {
    if (!node) continue;
    node.textContent = '';
    window.setTimeout(() => {
      if (node.isConnected) node.textContent = value;
    }, 60);
  }
}

/** 触发浏览器下载 */
export function downloadFile(filename, content, mime = 'text/plain;charset=utf-8') {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.rel = 'noopener';
  a.style.display = 'none';
  document.body.appendChild(a);
  a.click();
  window.setTimeout(() => {
    try { a.remove(); } catch { /* noop */ }
    URL.revokeObjectURL(url);
  }, 1500);
}

/** 复制文本（剪贴板 API 失败时回退到 execCommand） */
export async function copyText(text) {
  const value = String(text == null ? '' : text);
  try {
    if (navigator.clipboard && window.isSecureContext !== false) {
      await navigator.clipboard.writeText(value);
      return true;
    }
  } catch { /* fallthrough */ }
  try {
    const ta = document.createElement('textarea');
    ta.value = value;
    ta.setAttribute('readonly', 'readonly');
    ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0;';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    return ok;
  } catch {
    return false;
  }
}

export function sleep(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

export function prefersReducedMotion() {
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch {
    return false;
  }
}

export function trapFocus(container, event) {
  const nodes = $$('a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])', container)
    .filter((el) => el.getClientRects().length > 0 && el.getAttribute('aria-hidden') !== 'true');
  if (!nodes.length) return;
  const first = nodes[0];
  const last = nodes[nodes.length - 1];
  const active = document.activeElement;
  if (event.shiftKey) {
    if (active === first || !container.contains(active)) {
      event.preventDefault();
      last.focus();
    }
  } else if (active === last || !container.contains(active)) {
    event.preventDefault();
    first.focus();
  }
}
