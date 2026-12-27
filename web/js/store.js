/* EchoWay · 本地状态与持久化（localStorage：会话最多 50 句 + 设置） */

export const MAX_CAPTIONS = 50;
export const FONT_STEPS = [90, 100, 112, 126, 140];
export const BS_FONT_STEPS = [86, 100, 114, 128];
export const MY_LANGS = ['yue', 'zh', 'en'];
export const SOURCES = ['auto', 'yue', 'zh', 'en'];

const SESSION_KEY = 'echoway.session.v2';
const SETTINGS_KEY = 'echoway.settings.v1';

export const state = {
  /* 设置 */
  source: 'auto',
  myLang: 'zh',
  voice: '',
  rate: 0,
  speak: true,
  mode: 'auto',
  fontStep: 2,
  contrast: false,
  bsFont: 100,

  /* 运行期 */
  engine: 'loading', // loading | ready | offline | error（error=服务可达但语音模型加载失败）
  health: null,
  voices: [],
  captions: [],
  view: 'live',
  bsOpen: false,
  speakPaused: false,
  follow: true,
};

export function loadSettings() {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) return;
    const s = JSON.parse(raw) || {};
    if (SOURCES.includes(s.source)) state.source = s.source;
    if (MY_LANGS.includes(s.myLang)) state.myLang = s.myLang;
    if (typeof s.voice === 'string') state.voice = s.voice;
    if (Number.isFinite(Number(s.rate))) state.rate = Math.max(-20, Math.min(20, Math.round(Number(s.rate) / 5) * 5));
    if (typeof s.speak === 'boolean') state.speak = s.speak;
    if (s.mode === 'auto' || s.mode === 'ptt') state.mode = s.mode;
    if (Number.isInteger(s.fontStep)) state.fontStep = Math.max(0, Math.min(FONT_STEPS.length - 1, s.fontStep));
    if (typeof s.contrast === 'boolean') state.contrast = s.contrast;
    if (Number.isFinite(Number(s.bsFont))) {
      const n = Number(s.bsFont);
      state.bsFont = BS_FONT_STEPS.includes(n) ? n : 100;
    }
  } catch { /* 损坏的设置直接忽略 */ }
}

export function saveSettings() {
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify({
      source: state.source,
      myLang: state.myLang,
      voice: state.voice,
      rate: state.rate,
      speak: state.speak,
      mode: state.mode,
      fontStep: state.fontStep,
      contrast: state.contrast,
      bsFont: state.bsFont,
    }));
  } catch { /* 隐私模式 / 配额满：忽略 */ }
}

export function applyAppearance() {
  const html = document.documentElement;
  html.dataset.font = String(FONT_STEPS[state.fontStep] ?? 100);
  html.dataset.contrast = state.contrast ? 'high' : 'normal';
  // 同步 class / body theme，方便样式扩展与自动化验收感知（视觉仍由 data-contrast 驱动）
  html.classList.toggle('high-contrast', !!state.contrast);
  if (document.body) {
    document.body.classList.toggle('high-contrast', !!state.contrast);
    document.body.dataset.theme = state.contrast ? 'high-contrast' : 'default';
  }
  const bs = document.getElementById('bigscreen');
  if (bs) bs.style.setProperty('--bs-scale', String((state.bsFont || 100) / 100));
}

function isValidCaption(cap) {
  return !!(cap && typeof cap === 'object' && typeof cap.id === 'string' && typeof cap.text === 'string' && cap.text.trim());
}

export function loadSession() {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    if (!raw) return;
    const data = JSON.parse(raw);
    const list = Array.isArray(data?.captions) ? data.captions.filter(isValidCaption) : [];
    // 12-27：朗读改为后置合成。刷新页面时仍在「合成中」的字幕无法续播（音频未完成），
    // 恢复为「无朗读音频」而不是永久显示「TTS 合成中」；已完成的 tts 元数据保留。
    state.captions = list.slice(-MAX_CAPTIONS).map((cap) => (
      cap.ttsPending ? { ...cap, ttsPending: false } : cap
    ));
  } catch {
    state.captions = [];
  }
}

export function saveSession() {
  try {
    localStorage.setItem(SESSION_KEY, JSON.stringify({ v: 2, savedAt: Date.now(), captions: state.captions.slice(-MAX_CAPTIONS) }));
  } catch { /* 配额满时静默失败，不影响字幕展示 */ }
}

export function clearSessionStorage() {
  try { localStorage.removeItem(SESSION_KEY); } catch { /* noop */ }
}
