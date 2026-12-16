/* EchoWay · 本地引擎状态：/api/health 轮询、音色列表、离线横幅 */

import { $, copyText } from './util.js';
import { fetchHealth, errorMessage } from './api.js';
import { state, saveSettings } from './store.js';
import { toast } from './ui.js';

const VOICE_FALLBACK = {
  yue: [
    { id: 'zh-HK-HiuGaaiNeural', label: '晓佳 · 女声', lang: 'yue' },
    { id: 'zh-HK-WanLungNeural', label: '云龙 · 男声', lang: 'yue' },
  ],
  zh: [
    { id: 'zh-CN-XiaoxiaoNeural', label: '晓晓 · 女声', lang: 'zh' },
    { id: 'zh-CN-YunxiNeural', label: '云希 · 男声', lang: 'zh' },
  ],
  en: [
    { id: 'en-US-AriaNeural', label: 'Aria · 女声', lang: 'en' },
    { id: 'en-US-GuyNeural', label: 'Guy · 男声', lang: 'en' },
    { id: 'en-GB-SoniaNeural', label: 'Sonia · 英音女声', lang: 'en' },
  ],
};

const DEFAULT_VOICE = {
  yue: 'zh-HK-HiuGaaiNeural',
  zh: 'zh-CN-XiaoxiaoNeural',
  en: 'en-US-AriaNeural',
};

let timer = null;
let inFlight = false;
let listeners = { change: [] };
let lastError = '';

export function onEngineChange(fn) {
  if (typeof fn === 'function') listeners.change.push(fn);
}

function emitChange(prev) {
  for (const fn of listeners.change) {
    try { fn(state.engine, prev); } catch { /* noop */ }
  }
}

export function voicesFor(lang) {
  const all = Array.isArray(state.voices) && state.voices.length ? state.voices : [];
  const list = all.filter((v) => v && v.lang === lang && v.id);
  return list.length ? list : (VOICE_FALLBACK[lang] || []);
}

export function allVoices() {
  const all = Array.isArray(state.voices) && state.voices.length ? state.voices : [];
  if (all.length) return all;
  return [...VOICE_FALLBACK.yue, ...VOICE_FALLBACK.zh, ...VOICE_FALLBACK.en];
}

/** 某语言默认音色（用于「我的收听语言」切换时的合理默认） */
export function defaultVoiceFor(lang) {
  if (lang === 'off') return '';
  const list = voicesFor(lang);
  if (list.some((v) => v.id === DEFAULT_VOICE[lang])) return DEFAULT_VOICE[lang];
  return list[0] ? list[0].id : (DEFAULT_VOICE[lang] || '');
}

export function populateVoiceSelect(preferred) {
  const sel = $('#voice-select');
  if (!sel) return;
  const lang = state.myLang;
  const list = lang === 'off' ? [] : voicesFor(lang);
  const want = preferred || state.voice || defaultVoiceFor(lang);
  const frag = document.createDocumentFragment();
  if (!list.length) {
    const opt = document.createElement('option');
    opt.value = '';
    opt.textContent = '— 暂不可用 —';
    frag.appendChild(opt);
  } else {
    for (const v of list) {
      const opt = document.createElement('option');
      opt.value = v.id;
      opt.textContent = v.label || v.id;
      frag.appendChild(opt);
    }
  }
  sel.innerHTML = '';
  sel.appendChild(frag);
  const valid = list.some((v) => v.id === want);
  const next = valid ? want : (list[0] ? list[0].id : '');
  sel.value = next;
  sel.disabled = lang === 'off' || !list.length;
  if (state.voice !== next) state.voice = next;
}

function setPill(ready) {
  const pill = $('#engine-status');
  const label = $('#engine-label');
  if (!pill) return;
  pill.dataset.state = ready ? 'ready' : 'offline';
  pill.classList.toggle('is-ready', ready);
  pill.classList.toggle('is-offline', !ready);
  pill.setAttribute('aria-label', ready ? '本地引擎就绪，点击重新检测' : '本地引擎未连接，点击重新检测');
  if (label) label.textContent = ready ? '本地引擎 · 就绪' : '本地引擎 · 未连接';
}

function setBanner(ready) {
  const banner = $('#offline-banner');
  if (!banner) return;
  banner.hidden = ready;
  if (!ready) {
    // 注意：#offline-copy 是「复制启动命令」按钮，文案在 .offline-copy 第一段 <p>
    const p = banner.querySelector('.offline-copy > p');
    if (p) {
      const errText = lastError ? `（${lastError}）` : '';
      p.textContent = `本地引擎未启动${errText}。请在项目目录打开终端运行下面的命令，随后点击「重新检测」；本页会自动重连，无需刷新。`;
    }
  }
}

function setOffline(prev, err) {
  lastError = err ? errorMessage(err, '连接失败') : '';
  state.engine = 'offline';
  setPill(false);
  setBanner(false);
  emitChange(prev);
}

function setReady(health, prev) {
  lastError = '';
  state.engine = 'ready';
  state.health = health || null;
  if (health && Array.isArray(health.voices) && health.voices.length) {
    state.voices = health.voices.filter((v) => v && v.id);
  }
  populateVoiceSelect(state.voice);
  setPill(true);
  setBanner(true);
  saveSettings();
  emitChange(prev);
}

/** 立即探测一次（供重试/启动时调用） */
export async function checkHealth({ silent = false } = {}) {
  if (inFlight) return state.engine;
  inFlight = true;
  const prev = state.engine;
  const btn = $('#offline-retry');
  if (btn) {
    btn.disabled = true;
    btn.classList.add('is-busy');
  }
  try {
    const health = await fetchHealth();
    setReady(health, prev);
    return 'ready';
  } catch (err) {
    setOffline(prev, err);
    if (!silent && prev === 'loading') toast('已切换到离线态：本地引擎尚未启动。', { kind: 'info', duration: 2400 });
    return 'offline';
  } finally {
    inFlight = false;
    if (btn) {
      btn.disabled = false;
      btn.classList.remove('is-busy');
    }
  }
}

export function startHealthPolling() {
  stopHealthPolling();
  checkHealth({ silent: true });
  timer = window.setInterval(() => {
    if (document.hidden) return;
    checkHealth({ silent: true });
  }, 5000);
}

export function stopHealthPolling() {
  if (timer) {
    window.clearInterval(timer);
    timer = null;
  }
}

export function bindEngineUI() {
  const retry = $('#offline-retry');
  if (retry) {
    retry.addEventListener('click', async () => {
      retry.classList.add('is-busy');
      await checkHealth({ silent: false });
      retry.classList.remove('is-busy');
    });
  }
  const copyBtn = $('#offline-copy');
  if (copyBtn) {
    copyBtn.addEventListener('click', async () => {
      try {
        await copyText('python app.py');
        toast('已复制启动命令：python app.py', { kind: 'success', duration: 2000 });
      } catch {
        toast('复制失败，请手动输入命令：python app.py', { kind: 'error' });
      }
    });
  }
  const pill = $('#engine-status');
  if (pill) {
    pill.addEventListener('click', () => {
      checkHealth({ silent: false });
    });
  }
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && state.engine !== 'ready') checkHealth({ silent: true });
  });
}
