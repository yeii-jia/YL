/* EchoWay · 本地引擎状态：/api/health 轮询、音色列表、离线横幅 */

import { $, copyText, announce } from './util.js';
import {
  fetchHealth, errorMessage, getAccessToken, setAccessToken,
} from './api.js';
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
// 语音模型阶段：health 返回 status=ok 不代表 Whisper 已就绪（首次启动要先下载约 460MB）。
let asrPhase = 'unknown'; // unknown | loading | ready | error

/** 语音模型是否仍在加载（加载/下载期间不应向 /api/utterance 发起必等待的请求）。 */
export function asrBusy() {
  return asrPhase === 'loading';
}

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

function setPill(phase) {
  const pill = $('#engine-status');
  const label = $('#engine-label');
  if (!pill) return;
  const ready = phase === 'ready';
  const offline = phase === 'offline' || phase === 'error';
  pill.dataset.state = phase === 'error' ? 'offline' : phase;
  pill.classList.toggle('is-ready', ready);
  pill.classList.toggle('is-offline', offline);
  const aria = {
    ready: '可用，点击重新检测',
    offline: '未连接，点击重新检测',
    loading: '准备中，点击重新检测',
    error: '暂不可用，点击重新检测',
  }[phase] || '未连接，点击重新检测';
  pill.setAttribute('aria-label', aria);
  const text = {
    ready: '可用',
    offline: '未连接',
    loading: '准备中…',
    error: '暂不可用',
  }[phase] || '未连接';
  if (label) label.textContent = text;
  pill.title = phase === 'loading'
    ? '准备中，稍候即可使用。点击重新检测'
    : phase === 'error'
      ? '暂不可用，请稍后重试。点击重新检测'
      : '点击重新检测';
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
      p.textContent = '请稍后再点「重新检测」。仍无法使用时，联系管理员处理。';
    }
  }
}

function setAuthBanner(auth) {
  const banner = $('#auth-banner');
  if (!banner) return;
  const required = !!(auth && auth.required && !auth.ok);
  banner.hidden = !required;
  if (!required) return;
  const err = $('#auth-error');
  if (err) {
    err.textContent = getAccessToken()
      ? '访问令牌不正确或已失效，请重新输入。'
      : '此服务已启用访问令牌，请输入后继续；令牌只保存在本次浏览器会话。';
  }
}

function setOffline(prev, err) {
  lastError = err ? errorMessage(err, '连接失败') : '';
  state.engine = 'offline';
  asrPhase = 'unknown';
  setPill('offline');
  setBanner(false);
  emitChange(prev);
}

function setReady(health, prev) {
  lastError = '';
  state.health = health || null;
  if (health && Array.isArray(health.voices) && health.voices.length) {
    state.voices = health.voices.filter((v) => v && v.id);
  }
  populateVoiceSelect(state.voice);
  setAuthBanner(health && health.auth);
  // 服务已可达 ≠ Whisper 已就绪：区分「模型加载中 / 加载失败 / 就绪」，避免页面误报就绪
  const asr = health && health.asr ? health.asr : null;
  let phase = 'ready';
  if (asr && asr.ready !== true) phase = asr.error ? 'error' : 'loading';
  const was = asrPhase;
  asrPhase = phase;
  state.engine = phase;
  setPill(phase);
  setBanner(true);
  if (phase === 'loading' && was !== 'loading') {
    toast('准备中，稍候即可开始；期间可先用「拍照翻译」。', { kind: 'info', title: '准备中', duration: 6000 });
  } else if (phase === 'ready' && (was === 'loading' || was === 'error')) {
    toast('可以开始了。', { kind: 'success', title: '已就绪', duration: 3000 });
    announce('已就绪');
  } else if (phase === 'error' && was !== 'error') {
    toast('暂不可用，请稍后重试。', { kind: 'error', title: '暂不可用', duration: 6000 });
  }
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
    if (!silent && prev === 'loading') toast('未连接，请稍后重试。', { kind: 'info', duration: 2400 });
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
  const pill = $('#engine-status');
  if (pill) {
    pill.addEventListener('click', () => {
      checkHealth({ silent: false });
    });
  }
  const authForm = $('#auth-form');
  if (authForm) {
    authForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const input = $('#auth-token');
      const err = $('#auth-error');
      const btn = authForm.querySelector('button[type="submit"]');
      if (!setAccessToken(input ? input.value : '')) {
        if (err) err.textContent = '请输入访问令牌。';
        if (input) input.focus();
        return;
      }
      if (btn) { btn.disabled = true; btn.textContent = '验证中…'; }
      try {
        const health = await fetchHealth();
        setReady(health, state.engine);
        if (state.health && state.health.auth && state.health.auth.ok === true) {
          if (input) input.value = '';
          if (err) err.textContent = '';
          announce('访问令牌已验证');
          // 重新加载页面，让需要令牌的示例清单 / 照片示例也按新令牌初始化。
          window.setTimeout(() => window.location.reload(), 120);
        } else if (err) {
          err.textContent = '访问令牌不正确或已失效，请重新输入。';
        }
      } catch {
        if (err) err.textContent = '暂时无法验证，请确认本地服务正在运行。';
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = '保存并验证'; }
      }
    });
  }
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && state.engine !== 'ready') checkHealth({ silent: true });
  });
}
