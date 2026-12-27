/* EchoWay · 实时同传主视图：控制台、麦克风 VAD、串行队列、字幕流、大屏、导出/清空 */
import {
  $, $$, normalizeLang, langMeta, langName, fmtClock, fmtDateTime, fmtSec,
  escapeHtml, uid, rateParam, rateText, announce, downloadFile, copyText, clamp, trapFocus,
  pickText, readPlan,
} from './util.js';
import {
  state, saveSettings, saveSession, clearSessionStorage, BS_FONT_STEPS, MY_LANGS, applyAppearance,
} from './store.js';
import { postUtterance, postTts, postTranslate, errorMessage, isOfflineError } from './api.js';
import { toast } from './ui.js';
import { Speaker, MicEngine } from './audio.js';
import { populateVoiceSelect, checkHealth, allVoices, asrBusy } from './engine.js';

export const speaker = new Speaker();

const mic = new MicEngine({
  onSegment: (seg) => handleMicSegment(seg),
  onLevel: (v) => handleMicLevel(v),
  onStatus: (s) => handleMicStatus(s),
  onError: (e) => handleMicError(e),
});

const SAMPLES = {
  yue: { label: '粤语课堂', source: 'yue', url: '/samples/lecture_yue.mp3', filename: 'lecture_yue.mp3' },
  zh: { label: '普通话课堂', source: 'zh', url: '/samples/lecture_zh.mp3', filename: 'lecture_zh.mp3' },
  en: { label: 'English lecture', source: 'en', url: '/samples/lecture_en.mp3', filename: 'lecture_en.mp3' },
  mixed: { label: '中英混说', source: 'auto', url: '/samples/lecture_mixed.mp3', filename: 'lecture_mixed.mp3' },
};
const SOURCE_LABEL = { auto: '自动检测', yue: '粤语', zh: '普通话', en: 'English' };
const LANG_CLASS = { yue: 'yue', zh: 'zh', en: 'en' };
const BARS = '<i></i><i></i><i></i><i></i><i></i><i></i><i></i>';
const LEVEL_BARS = Array.from({ length: 12 }, () => '<i></i>').join('');

/* ---------------- 模块状态 ---------------- */
let wired = false;
let micAuto = false;
let pttHeld = false;
let micStatus = 'idle'; // idle | requesting | listening | recording
let queue = [];
let currentJob = null;
let pumping = false;
let pendingError = null;
let sessionEpoch = 0;
let ttsChain = Promise.resolve(); // 12-27 朗读后置：按字幕顺序串行合成 /api/tts
const manualPlay = new Set();      // 用户手动点过「朗读」的字幕：后置合成完成时不再自动播放覆盖
let lastFocusBs = null;
let bsTimer = 0;
let bsRenderedId = null;
let modalFocus = null;
let enteredOnce = false; // 首次渲染（恢复会话）时抑制入场动画批量闪烁

/* ---------------- 小工具 ---------------- */
function lcOf(lang) {
  const l = normalizeLang(lang) || 'zh';
  return LANG_CLASS[l] || 'zh';
}
function phase() {
  if (currentJob || queue.length) return 'processing';
  if (micStatus === 'listening' || micStatus === 'recording' || micStatus === 'requesting') return 'listening';
  if (pendingError) return 'error';
  return 'idle';
}
function voiceLabel(id) {
  if (!id) return '';
  const v = allVoices().find((x) => x.id === id);
  return v ? (v.label || v.id) : id;
}
function numOrNull(v) {
  return typeof v === 'number' && Number.isFinite(v) ? v : null;
}
function mtMs(tr) {
  const vals = Object.values(tr || {}).map((e) => (e && numOrNull(e.ms) != null ? e.ms : null)).filter((v) => v != null);
  return vals.length ? Math.max(...vals) : null;
}
function normalizeTranslations(raw) {
  const out = {};
  if (!raw || typeof raw !== 'object') return out;
  for (const k of ['zh', 'en', 'yue']) {
    if (!(k in raw)) continue;
    const e = raw[k];
    if (typeof e === 'string') out[k] = { text: e, ms: null, provider: '' };
    else if (e && typeof e === 'object') {
      out[k] = {
        text: typeof e.text === 'string' ? e.text : null,
        ms: typeof e.ms === 'number' ? e.ms : null,
        provider: e.provider || '',
        error: e.error || '',
      };
    } else out[k] = { text: null, error: 'empty' };
  }
  return out;
}

/* ---------------- 字幕卡渲染 ---------------- */
function transRowHtml(tag, text) {
  const label = tag === 'en' ? 'EN' : '中文';
  return `<div class="trans-row" data-target="${tag}"><span class="trans-tag ${tag}">${label}</span><span class="trans-text" lang="${tag === 'en' ? 'en' : 'zh'}">${escapeHtml(text)}</span></div>`;
}
function transErrRowHtml(tag, capId) {
  const label = tag === 'en' ? 'EN' : '中文';
  return `<div class="trans-row is-error" data-target="${tag}"><span class="trans-tag ${tag}">${label}</span><span class="trans-text">翻译暂不可用<button type="button" class="trans-retry" data-action="retry-mt" data-id="${capId}" data-target="${tag}">重试</button></span></div>`;
}
function rowList(cap) {
  const lang = normalizeLang(cap.lang) || 'zh';
  const tr = cap.translations || {};
  const rows = [];
  const src = cap.text.trim();
  // 中文行：英文源必出（成功或失败）；粤语源若有不同中文译文则出；普通话源不重复原文
  if (lang === 'en') {
    const e = tr.zh;
    if (e && pickText(e)) rows.push(transRowHtml('zh', e.text));
    else if (e && e.text == null) rows.push(transErrRowHtml('zh', cap.id));
  } else if (lang === 'yue') {
    const e = tr.zh;
    if (e && pickText(e) && e.text.trim() !== src) rows.push(transRowHtml('zh', e.text));
  } else if (lang === 'zh') {
    const e = tr.zh;
    if (e && pickText(e) && e.text.trim() !== src) rows.push(transRowHtml('zh', e.text));
  }
  // English 行：非英文源必出（成功或失败）；英文源不重复原文
  if (lang !== 'en') {
    const e = tr.en;
    if (e && pickText(e)) {
      if (e.text.trim() !== src) rows.push(transRowHtml('en', e.text));
    } else if (e && e.text == null) {
      rows.push(transErrRowHtml('en', cap.id));
    }
  }
  return rows;
}
function detailHtml(cap) {
  const lang = normalizeLang(cap.lang) || 'zh';
  const readCfg = `${langName(state.myLang)}${state.voice ? ` · ${voiceLabel(state.voice)}` : ''} · ${rateText(state.rate)}`;
  const srcLabel = SOURCE_LABEL[cap.sourceParam] || '自动检测';
  const rows = [
    `<div class="d-row"><span class="d-k">时间</span><span class="d-v">${fmtDateTime(cap.ts)}</span></div>`,
    `<div class="d-row"><span class="d-k">识别</span><span class="d-v">${langName(lang)}${cap.label ? ` · ${escapeHtml(cap.label)}` : ''}</span></div>`,
    `<div class="d-row"><span class="d-k">来源</span><span class="d-v">${srcLabel}</span></div>`,
    `<div class="d-row"><span class="d-k">当前朗读</span><span class="d-v">${escapeHtml(readCfg)}</span></div>`,
  ].join('');
  const actions = [
    `<button type="button" class="d-chip" data-action="replay" data-id="${cap.id}"><svg class="ico" aria-hidden="true"><use href="#i-volume"/></svg><span>朗读</span></button>`,
    `<button type="button" class="d-chip" data-action="copy" data-id="${cap.id}"><svg class="ico" aria-hidden="true"><use href="#i-copy"/></svg><span>复制本句</span></button>`,
  ].join('');
  return `<div class="cap-detail" id="detail-${cap.id}">${rows}<div class="d-actions">${actions}</div></div>`;
}
function ttsStateOf(cap) {
  if (!cap) return 'none';
  if (cap.ttsPending) return 'pending';
  if (cap.tts) return 'done';
  if (cap.ttsError) return 'error';
  return 'none';
}
function footHtml(cap) {
  const t = cap.timing || {};
  const mtTxt = t.mtCache ? '缓存' : fmtSec(t.mt);
  // 12-27 字幕先行：字幕上屏 = ASR + 翻译；TTS 后置，完成后再补 TTS 与端到端
  const parts = [
    `<span>ASR ${fmtSec(t.asr)}</span>`,
    `<span title="${t.mtCache ? '翻译命中缓存，无需重新翻译' : '机器翻译耗时'}">MT ${mtTxt}</span>`,
    `<span title="字幕上屏耗时（识别 + 翻译，不含朗读；朗读后置合成）">字幕 ${fmtSec(t.caption)}</span>`,
  ];
  let extra = '';
  if (cap.ttsPending) {
    extra += `<span class="cap-state" data-tts="pending" title="字幕已上屏，语音正在后台合成；完成后自动朗读"><svg class="ico" aria-hidden="true"><use href="#i-info"/></svg>TTS 合成中</span>`;
  } else if (cap.tts) {
    const ttsTxt = t.ttsCache ? '缓存' : fmtSec(t.tts);
    parts.push(`<span title="${t.ttsCache ? '语音合成命中缓存' : '语音合成耗时（后置，不阻塞字幕）'}">TTS ${ttsTxt}</span>`);
    parts.push(`<span class="cap-total">端到端 ${fmtSec(t.total)}</span>`);
  } else if (cap.ttsError) {
    const why = cap.ttsError ? `（${cap.ttsError}）` : '';
    extra += `<span class="cap-state warn" data-tts="error" title="TTS 合成失败${escapeHtml(why)}，字幕不受影响"><svg class="ico" aria-hidden="true"><use href="#i-info"/></svg>TTS 不可用</span>`;
  } else {
    extra += `<span class="cap-state warn" data-tts="none" title="这句没有可朗读的文本（或页面刷新时朗读尚未完成）"><svg class="ico" aria-hidden="true"><use href="#i-info"/></svg>无朗读音频</span>`;
  }
  if (cap.playErr) {
    extra += `<span class="cap-state warn" title="${escapeHtml(cap.playErr)}"><svg class="ico" aria-hidden="true"><use href="#i-info"/></svg>朗读播放失败</span>`;
  }
  return `<div class="cap-foot">${parts.join('<i>·</i>')}${extra}</div>`;
}
function capHtml(cap, { latest = false, animate = true } = {}) {
  const lang = normalizeLang(cap.lang) || 'zh';
  const lc = lcOf(lang);
  const meta = langMeta(lang);
  const rows = rowList(cap);
  const trans = rows.length ? `<div class="cap-trans">${rows.join('')}</div>` : '';
  const label = cap.label ? ` · ${escapeHtml(cap.label)}` : '';
  return `<li class="cap${latest ? ' is-latest' : ''}${animate ? '' : ' is-enter'}" data-lang="${lc}" data-id="${cap.id}" data-tts-state="${ttsStateOf(cap)}" data-testid="caption-card" tabindex="0" role="article" aria-label="第 ${state.captions.length - state.captions.findIndex((c) => c.id === cap.id)} 句，${langName(lang)}：${escapeHtml(cap.text.slice(0, 40))}">
  <div class="cap-head">
    <span class="lang-badge ${lc}">${meta.badge}</span>
    <span class="cap-meta">${langName(lang)}${label}</span>
    <time class="cap-time" datetime="${new Date(cap.ts).toISOString()}">${fmtClock(cap.ts)}</time>
    <span class="cap-actions">
      <button type="button" class="cap-btn" data-action="replay" data-id="${cap.id}" aria-label="朗读这句" title="朗读 / 重播（按当前收听语言）"><svg class="ico" aria-hidden="true"><use href="#i-volume"/></svg></button>
      <button type="button" class="cap-btn" data-action="copy" data-id="${cap.id}" aria-label="复制这句" title="复制原文与译文"><svg class="ico" aria-hidden="true"><use href="#i-copy"/></svg></button>
      <button type="button" class="cap-btn cap-detail-btn" data-action="detail" data-id="${cap.id}" aria-expanded="false" aria-controls="detail-${cap.id}" aria-label="展开这句的详情" title="更多信息"><svg class="ico" aria-hidden="true"><use href="#i-chevron"/></svg></button>
    </span>
  </div>
  <p class="cap-src" lang="${lc === 'en' ? 'en' : 'zh'}">${escapeHtml(cap.text)}</p>
  ${trans}
  ${footHtml(cap)}
  ${detailHtml(cap)}
</li>`;
}

/* ---------------- 字幕流渲染 ---------------- */
function scrollToLatest(behavior = 'instant') {
  const sc = $('#feed-scroll');
  if (!sc) return;
  const top = sc.scrollHeight;
  const reduce = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (behavior === 'smooth' && !reduce && typeof sc.scrollTo === 'function') sc.scrollTo({ top, behavior: 'smooth' });
  else sc.scrollTop = top;
}
function isNearBottom() {
  const sc = $('#feed-scroll');
  if (!sc) return true;
  return sc.scrollHeight - sc.scrollTop - sc.clientHeight < 140;
}
function showJump(show) {
  const jump = $('#jump-latest');
  if (jump) jump.hidden = !show;
}
function renderFeed() {
  const feed = $('#caption-feed');
  if (!feed) return;
  const caps = [...state.captions].slice(0, 50).reverse();
  feed.innerHTML = caps.map((c, i) => {
    const html = capHtml(c, { latest: i === caps.length - 1, animate: false });
    return html;
  }).join('');
  state.follow = true;
  showJump(false);
  if (caps.length) scrollToLatest('instant');
  renderFeedChrome();
  updatePlaybackUI();
}
function appendCaption(cap) {
  const feed = $('#caption-feed');
  if (!feed) return;
  const prev = feed.lastElementChild;
  if (prev) prev.classList.remove('is-latest');
  // 限制 DOM 数量
  while (feed.children.length >= 50) feed.removeChild(feed.firstElementChild);
  feed.insertAdjacentHTML('beforeend', capHtml(cap, { latest: true }));
  const el = feed.lastElementChild;
  if (el && !enteredOnce) el.classList.add('is-enter');
  enteredOnce = true;
  if (state.follow) {
    scrollToLatest('smooth');
    showJump(false);
  } else {
    showJump(true);
  }
  renderFeedChrome();
  updatePlaybackUI();
}
function renderFeedChrome() {
  const n = state.captions.length;
  const count = $('#feed-count');
  if (count) count.textContent = `${n} 句`;
  const ph = phase();
  const empty = $('#feed-empty');
  if (empty) empty.hidden = !(n === 0 && !pendingError && ph === 'idle');
  const tail = $('#feed-tail');
  if (tail) tail.hidden = n === 0;
  const jump = $('#jump-latest');
  if (jump) {
    const near = isNearBottom();
    jump.hidden = near || n === 0 || state.follow;
  }
}

/* ---------------- 处理中 / 聆听中 / 错误占位 ---------------- */
function pendingErrorHtml(pe) {
  const actions = [];
  if (pe.retry || pe.retryMic) {
    actions.push(`<button type="button" class="btn btn-primary" data-pending-action="retry"><svg class="ico" aria-hidden="true"><use href="#i-refresh"/></svg>${pe.retryMic ? '重新尝试' : '重试'}</button>`);
  }
  if (pe.showExamples) {
    actions.push(`<button type="button" class="btn btn-ghost" data-pending-action="sample"><span class="mini-badge yue" aria-hidden="true">粤</span>试试粤语课堂示例</button>`);
    actions.push(`<button type="button" class="btn btn-ghost" data-pending-action="upload"><svg class="ico" aria-hidden="true"><use href="#i-upload"/></svg>上传音频</button>`);
  }
  actions.push(`<button type="button" class="btn btn-ghost" data-pending-action="dismiss">关闭</button>`);
  return `<div class="fp-error">
    <span class="fp-error-ico" aria-hidden="true"><svg class="ico"><use href="#i-info"/></svg></span>
    <div class="fp-error-body">
      <strong>${escapeHtml(pe.title || '出错了')}</strong>
      <p>${escapeHtml(pe.message || '')}</p>
      <div class="fp-error-actions">${actions.join('')}</div>
    </div>
  </div>`;
}
function renderPending() {
  const el = $('#feed-pending');
  if (!el) return;
  const ph = phase();
  let html = '';
  if (ph === 'error' && pendingError) {
    el.dataset.kind = 'error';
    html = pendingErrorHtml(pendingError);
  } else if (ph === 'processing' && currentJob) {
    el.dataset.kind = 'processing';
    const label = currentJob.label ? ` · ${escapeHtml(currentJob.label)}` : '';
    const q = queue.length;
    html = `<div class="fp-head"><span class="fp-badge">识别</span><span class="fp-text">正在识别与翻译${label}…</span><span class="fp-bars" aria-hidden="true">${BARS}</span><span class="fp-sub">${q ? `还有 ${q} 段排队` : '语音识别 → 翻译 → 合成'}</span></div>
      <div class="fp-sk" aria-hidden="true"><span class="sk w72"></span><span class="sk w52"></span></div>`;
  } else if (ph === 'listening') {
    el.dataset.kind = 'listening';
    const requesting = micStatus === 'requesting';
    const ptt = pttHeld || (micStatus === 'recording' && !micAuto);
    html = `<div class="fp-head"><span class="fp-badge">聆听</span><span class="fp-text">${requesting ? '正在请求麦克风权限…' : ptt ? '正在聆听 · 松开即发送' : '正在聆听，请开始说话…'}</span><span class="fp-bars" aria-hidden="true">${BARS}</span><span class="fp-sub">${ptt ? '按住说话' : '静音 0.9s 自动断句'}</span></div>
      <div class="fp-wave"><span class="fp-wave-note">${requesting ? '请在浏览器弹窗中允许使用麦克风；允许后即可开始说话' : ptt ? '说完松开按钮或空格，这一段会立刻送去识别与翻译' : '正在捕捉你的声音；停下来约 0.9 秒会自动断句并上屏，最长 7 秒'}</span><span class="fp-level" aria-hidden="true">${LEVEL_BARS}</span></div>`;
  }
  if (!html) {
    el.hidden = true;
    el.innerHTML = '';
    el.dataset.kind = '';
    renderFeedChrome();
    return;
  }
  el.hidden = false;
  el.innerHTML = html;
  renderFeedChrome();
}

/* ---------------- 延迟仪表 ---------------- */
const METRICS = [
  { key: 'asr', field: 'asr', max: 900 },
  { key: 'mt', field: 'mt', max: 1200 },
  { key: 'caption', field: 'caption', max: 1800 },
  { key: 'e2e', field: 'total', max: 3600 },
];
function updateMetrics() {
  const caps = state.captions;
  const latest = caps[0] || null;
  const root = $('#metrics');
  if (!root) return;
  for (const m of METRICS) {
    const box = root.querySelector(`[data-metric="${m.key}"]`);
    if (!box) continue;
    const nowEl = box.querySelector('[data-now]');
    const avgEl = box.querySelector('[data-avg]');
    const barEl = box.querySelector('[data-bar]');
    const now = latest && latest.timing ? numOrNull(latest.timing[m.field]) : null;
    const vals = caps.map((c) => (c.timing ? numOrNull(c.timing[m.field]) : null)).filter((v) => v != null);
    const avg = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
    if (nowEl) nowEl.textContent = now == null ? '—' : fmtSec(now);
    if (avgEl) avgEl.textContent = avg == null ? '均 —' : `均 ${fmtSec(avg)}`;
    if (barEl) {
      const pct = now == null ? 0 : clamp((now / m.max) * 100, 4, 100);
      barEl.style.width = `${pct.toFixed(1)}%`;
    }
  }
}

/* ---------------- 状态条 / 麦克风 UI ---------------- */
function updateTalkHint() {
  const hint = $('#talk-hint');
  if (!hint) return;
  if (state.mode === 'ptt') {
    hint.textContent = micStatus === 'recording' ? '正在录音，松开即发送；单段最长 12 秒。' : '按住麦克风或空格说话，松开即发送；单段最长 12 秒。';
  } else {
    hint.textContent = micAuto
      ? '正在聆听：静音约 0.9 秒自动断句，最长 7 秒；再点麦克风结束。'
      : '点击麦克风开始；静音约 0.9 秒自动断句，最长 7 秒。';
  }
}
function updateMicUI() {
  const wrap = $('.mic-wrap');
  const btn = $('#mic-btn');
  if (!btn) return;
  const live = micStatus === 'listening' || micStatus === 'requesting';
  const rec = micStatus === 'recording';
  if (wrap) wrap.classList.toggle('is-live', live);
  btn.classList.toggle('is-live', live);
  btn.classList.toggle('is-recording', rec);
  const pressed = state.mode === 'ptt' ? (pttHeld || rec) : micAuto;
  btn.setAttribute('aria-pressed', pressed ? 'true' : 'false');
  btn.setAttribute('aria-label', state.mode === 'ptt' ? (pttHeld || rec ? '松开结束说话' : '按住说话') : (micAuto ? '停止聆听' : '开始聆听'));
  updateTalkHint();
}
function applyListenUI() {
  const ph = phase();
  const requesting = micStatus === 'requesting';
  const ls = $('#listen-state');
  if (ls) ls.dataset.state = ph === 'listening' && requesting ? 'processing' : ph;
  let text;
  if (ph === 'processing') text = `正在识别与翻译…${queue.length ? `（还有 ${queue.length} 段排队）` : ''}`;
  else if (ph === 'listening') text = requesting ? '正在请求麦克风权限…' : micStatus === 'recording' ? '正在聆听 · 松开即发送' : '正在聆听 · 静音 0.9s 自动断句';
  else if (ph === 'error') text = (pendingError && pendingError.short) || '出错了 · 请查看下方提示';
  else text = state.captions.length ? '待机 · 点击麦克风继续' : '待机 · 点击麦克风开始';
  const st = $('#state-text');
  if (st) st.textContent = text;
  const dot = $('#feed-live-dot');
  if (dot) {
    dot.classList.toggle('is-on', ph === 'listening');
    dot.classList.toggle('is-busy', ph === 'processing');
  }
  const ms = $('#mobile-status');
  if (ms) ms.textContent = text;
  const bsLive = $('#bs-live');
  if (bsLive) bsLive.dataset.state = ph === 'processing' ? 'processing' : (ph === 'idle' || ph === 'error') ? 'idle' : 'live';
  const bsSub = $('#bs-live-sub');
  if (bsSub) bsSub.textContent = ph === 'processing' ? '识别与翻译中…' : ph === 'listening' ? '正在聆听' : state.captions.length ? '最新一句' : '待机';
}
function refresh() {
  updateMicUI();
  renderPending();
  applyListenUI();
  renderFeedChrome();
}

/* ---------------- 播放状态同步 ---------------- */
function updateBsTtsState() {
  const el = $('#bs-tts-state');
  if (!el) return;
  const cap = state.captions[0] || null;
  const playing = speaker.isPlaying() && state.speak;
  el.classList.toggle('is-on', !!playing);
  let text = '';
  if (!state.speak) text = '朗读已关闭';
  else if (state.speakPaused) text = '朗读已暂停';
  else if (playing) text = '正在朗读';
  else if (cap && cap.ttsPending) text = '朗读合成中…';
  else if (cap && cap.ttsError) text = 'TTS 不可用';
  else if (cap && !cap.tts) text = '无朗读音频';
  else text = cap ? '待朗读' : '';
  el.textContent = text;
}
function updatePlaybackUI() {
  const cur = speaker.currentId;
  const paused = speaker.isPaused();
  const feed = $('#caption-feed');
  if (feed) {
    for (const li of feed.querySelectorAll('.cap')) {
      const id = li.dataset.id;
      const cap = state.captions.find((c) => c.id === id);
      if (!cap) continue;
      const mine = !!cur && (cur === `auto:${id}` || cur === `replay:${id}`);
      const label = mine ? (paused ? '继续' : '停止') : (cap.played ? '重播' : '朗读');
      for (const btn of li.querySelectorAll('[data-action="replay"]')) {
        btn.classList.toggle('is-playing', mine);
        btn.setAttribute('aria-label', mine ? (paused ? '继续朗读这句' : '停止朗读这句') : (cap.played ? '重播这句' : '朗读这句'));
        if (btn.classList.contains('d-chip')) {
          const sp = btn.querySelector('span');
          if (sp) sp.textContent = label;
        } else {
          btn.setAttribute('title', `${label}（按当前收听语言）`);
        }
      }
    }
  }
  updateBsTtsState();
}

/* ---------------- 作业队列 ---------------- */
function enqueueJob(job) {
  if (!job || !job.kind) return;
  if (asrBusy()) {
    toast('语音模型还在加载中（首次启动会先下载约 460MB，可能数分钟到十几分钟），稍候再试；期间可先用「拍照翻译」与朗读。', { kind: 'info', title: '模型加载中', duration: 4200 });
    return;
  }
  job.epoch = sessionEpoch;
  pendingError = null;
  queue.push(job);
  refresh();
  pump();
}
function syncBusy() {
  const activeSamples = new Set();
  if (currentJob && currentJob.kind === 'sample' && currentJob.sampleKey) activeSamples.add(currentJob.sampleKey);
  for (const j of queue) if (j.kind === 'sample' && j.sampleKey) activeSamples.add(j.sampleKey);
  for (const b of $$('.sample[data-sample]')) {
    const on = activeSamples.has(b.dataset.sample);
    b.classList.toggle('is-loading', on);
    b.setAttribute('aria-busy', on ? 'true' : 'false');
  }
  const upBusy = (currentJob && currentJob.kind === 'upload') || queue.some((j) => j.kind === 'upload');
  const ul = $('#upload-label');
  if (ul) ul.textContent = upBusy ? '正在处理上传音频…' : '上传本地音频';
}
async function pump() {
  if (pumping) return;
  pumping = true;
  try {
    while (queue.length) {
      const job = queue.shift();
      currentJob = job;
      syncBusy();
      refresh();
      try {
        await runJob(job);
      } catch (err) {
        handleJobError(job, err);
      } finally {
        currentJob = null;
        syncBusy();
        refresh();
      }
    }
  } finally {
    pumping = false;
  }
}
function enqueueSample(key) {
  const def = SAMPLES[key];
  if (!def) return;
  if ((currentJob && currentJob.kind === 'sample' && currentJob.sampleKey === key) || queue.some((j) => j.kind === 'sample' && j.sampleKey === key)) {
    toast(`「${def.label}」已在处理中，马上就好。`, { kind: 'info', duration: 1600 });
    return;
  }
  enqueueJob({
    kind: 'sample', sampleKey: key, label: def.label, source: def.source,
    fetchUrl: def.url, filename: def.filename,
    myLang: state.myLang, voice: state.voice || '', rate: rateParam(state.rate),
  });
}
async function runJob(job) {
  let blob = job.audio || null;
  const filename = job.filename || 'audio.webm';
  if (!blob && job.fetchUrl) {
    let res;
    try {
      res = await fetch(job.fetchUrl, { cache: 'no-store' });
    } catch {
      const err = new Error('示例音频载入失败，请确认 samples/ 目录已生成示例文件，或改用上传音频 / 麦克风。');
      err.code = 'sample_fetch';
      throw err;
    }
    if (!res.ok) {
      const err = new Error(`示例音频不可用（HTTP ${res.status}），请确认 samples/ 目录已生成示例文件。`);
      err.code = 'sample_fetch';
      err.status = res.status;
      throw err;
    }
    blob = await res.blob();
  }
  if (!blob) throw new Error('没有可识别的音频内容。');
  const fd = new FormData();
  fd.append('audio', blob, filename);
  fd.append('source', job.source || 'auto');
  // 12-27 字幕先行：此处显式 my_lang=off 让服务端只做 ASR + 翻译（不内联 TTS）；朗读后置走 /api/tts
  fd.append('my_lang', 'off');
  fd.append('targets', 'zh,en');
  if (job.voice) fd.append('voice', job.voice);
  fd.append('rate', job.rate || '+0%');
  const resp = await postUtterance(fd);
  if (job.epoch !== sessionEpoch) return; // 会话已清空：丢弃过期结果
  await handleUtteranceResponse(job, resp || {});
}

const MIC_TITLES = {
  mic_denied: ['麦克风权限被拒绝', '浏览器没有允许本页使用麦克风。请点击地址栏左侧的站点图标，把「麦克风」改为「允许」后再试；也可以直接用示例或上传音频体验完整流程。'],
  mic_missing: ['没有检测到麦克风', '请连接麦克风设备后重试；也可以直接用示例或上传音频体验完整流程。'],
  mic_busy: ['麦克风被其他程序占用', '请先关闭正在使用麦克风的程序（如会议软件），然后重试。'],
  mic_unsupported: ['当前浏览器不支持录音', '请使用最新版 Chrome / Edge 打开本页；也可以直接用示例或上传音频体验完整流程。'],
  rec_unsupported: ['当前浏览器不支持录音', '请使用最新版 Chrome / Edge 打开本页；也可以直接用示例或上传音频体验完整流程。'],
  rec_error: ['录音出错了', '录音过程出现异常，请重试；也可以直接用示例或上传音频体验完整流程。'],
  mic_error: ['无法打开麦克风', '麦克风暂时不可用，请稍后重试；也可以直接用示例或上传音频体验完整流程。'],
};
function handleMicError(err) {
  if (err && err.notice) {
    toast(err.message || '请再说一次。', { kind: 'info', duration: 2400 });
    refresh();
    return;
  }
  micAuto = false;
  pttHeld = false;
  micStatus = 'idle';
  const code = (err && err.code) || '';
  const [title, fallback] = MIC_TITLES[code] || MIC_TITLES.mic_error;
  const msg = (code && MIC_TITLES[code]) ? fallback : (err && err.message ? err.message : fallback);
  pendingError = { kind: 'mic', title, short: title, message: msg, showExamples: true, retry: null, retryMic: true };
  toast(`${title}。可直接用示例或上传音频体验。`, { kind: 'error', title, duration: 4200 });
  announce(`麦克风不可用：${title}`);
  refresh();
}
function handleMicStatus(s) {
  micStatus = s;
  if (s === 'idle' && !pttHeld) micAuto = false;
  refresh();
}
function handleMicLevel(level) {
  const v = clamp(level || 0, 0, 1);
  const btn = $('#mic-btn');
  if (btn) btn.style.setProperty('--level', v.toFixed(3));
  const wrap = $('.mic-wrap');
  if (wrap) wrap.style.setProperty('--level', v.toFixed(3));
  const bars = $$('#feed-pending .fp-level i');
  if (bars.length) {
    const t = performance.now() / 90;
    bars.forEach((b, i) => {
      const h = 3 + v * 13 * (0.45 + 0.55 * Math.abs(Math.sin(t + i * 0.7)));
      b.style.height = `${h.toFixed(1)}px`;
    });
  }
  const eq = $$('.mic-eq i');
  if (eq.length) {
    const t = performance.now() / 130;
    eq.forEach((b, i) => {
      b.style.transform = `scaleY(${(0.5 + v * 1.6 * (0.55 + 0.45 * Math.abs(Math.sin(t + i * 0.9)))).toFixed(2)})`;
    });
  }
}
function handleMicSegment(seg) {
  enqueueJob({
    kind: 'mic', label: '麦克风', source: state.source,
    filename: `voice-${Date.now()}.${seg.ext || 'webm'}`,
    audio: seg.blob, mime: seg.mime,
    myLang: state.myLang, voice: state.voice || '', rate: rateParam(state.rate),
  });
}

/* ---------------- 请求结果 → 字幕 ---------------- */
function handleJobError(job, err) {
  if (job && job.epoch !== sessionEpoch) return;
  const msg = errorMessage(err, '识别失败，请稍后重试。');
  if (isOfflineError(err)) {
    pendingError = { kind: 'offline', title: '无法连接本地引擎', short: '引擎未连接', message: '字幕与拍照翻译需要本机引擎。请在项目目录运行 python app.py（或确认后端已启动），然后重试；也可直接关闭提示。', retry: job, showExamples: false };
    toast('本地引擎未连接，请先运行 python app.py。', { kind: 'error', title: '连接失败', duration: 4200 });
    checkHealth({ silent: true });
  } else if (err && err.code === 'sample_fetch') {
    pendingError = { kind: 'sample', title: '示例音频不可用', short: '示例不可用', message: msg, retry: job, showExamples: true };
    toast('示例音频载入失败，可改用上传音频或麦克风。', { kind: 'error', title: '示例不可用' });
  } else if (err && err.status === 413) {
    pendingError = { kind: 'toolarge', title: '音频太大了', short: '音频过大', message: msg, retry: job, showExamples: false };
    toast('音频超过大小限制，请压缩或截取后重试。', { kind: 'error', title: '音频过大' });
  } else if (err && err.status === 429) {
    pendingError = { kind: 'server', title: '请求太频繁', short: '请稍后重试', message: msg, retry: job, showExamples: false };
    toast('请稍等片刻再重试。', { kind: 'error', title: '太频繁了' });
  } else {
    pendingError = { kind: 'server', title: '这段语音没处理好', short: '识别失败', message: msg, retry: job, showExamples: false };
    toast(msg, { kind: 'error', title: '识别失败' });
  }
  refresh();
}
async function handleUtteranceResponse(job, resp) {
  const asr = resp.asr || {};
  const text = String(asr.text || '').trim();
  if (!text) {
    pendingError = {
      kind: 'empty', title: '没有识别到语音内容', short: '未识别到语音',
      message: '可能是音量太小、环境太吵或这段没有有效人声。请靠近麦克风再说一次，或直接点示例体验完整流程。',
      retry: job, showExamples: true,
    };
    toast('没有识别到语音内容，请再说一次。', { kind: 'info', duration: 2600 });
    refresh();
    return;
  }
  const detected = normalizeLang(asr.language) || normalizeLang(job.source) || 'zh';
  const translations = normalizeTranslations(resp.translations);
  // 12-27 字幕先行：/api/utterance（my_lang=off）只返回 ASR + 翻译，朗读在字幕上屏后后置合成
  const timing = {
    asr: numOrNull(asr.asr_ms),
    mt: mtMs(translations),
    caption: numOrNull(resp.total_ms),
    tts: null,
    total: null,
    mtCache: Object.values(translations).some((e) => e && e.provider === 'cache'),
    ttsCache: false,
  };
  if (timing.caption == null) {
    const parts = [timing.asr, timing.mt].filter((v) => v != null);
    timing.caption = parts.length ? parts.reduce((a, b) => a + b, 0) : null;
  }
  const cap = {
    id: uid('cap'),
    ts: Date.now(),
    text,
    lang: detected,
    myLang: job.myLang || state.myLang,
    voice: job.voice || '',
    rate: job.rate || '+0%',
    sourceParam: job.source || 'auto',
    label: job.label || '',
    translations,
    tts: null,
    ttsPending: true,
    ttsError: '',
    timing,
    played: false,
    playErr: '',
  };
  state.captions.unshift(cap);
  if (state.captions.length > 50) state.captions.length = 50;
  saveSession();
  appendCaption(cap); // 字幕立刻上屏，不等 TTS
  updateMetrics();
  applyListenUI();
  announce(`第 ${state.captions.length} 句，${langName(detected)}：${text}`);
  if (state.bsOpen) renderBigscreen(cap.id);
  // 朗读后置：按字幕顺序串行合成 /api/tts，不阻塞下一句的识别与翻译
  ttsChain = ttsChain.then(() => synthesizeCaption(cap)).catch(() => {});
}

/** 仅刷新某张字幕卡的 TTS 脚注与状态，不重建整个字幕流（不打断详情展开 / 滚动） */
function refreshCaptionCard(cap) {
  const el = $(`#caption-feed .cap[data-id="${cap.id}"]`);
  if (el) {
    el.dataset.ttsState = ttsStateOf(cap);
    const foot = el.querySelector('.cap-foot');
    if (foot) foot.outerHTML = footHtml(cap);
  }
  updateMetrics();
  if (state.bsOpen) updateBsTtsState();
}

/** 后置朗读合成：字幕已上屏后调用 /api/tts → 更新脚注 → 按设置自动播放 */
async function synthesizeCaption(cap, { autoplay = true } = {}) {
  if (!cap || !state.captions.includes(cap)) return;
  const myLang = cap.myLang || state.myLang || 'zh';
  const plan = readPlan(cap, myLang);
  const epoch = sessionEpoch;
  if (!plan || !plan.text) {
    cap.ttsPending = false;
    cap.tts = null;
    cap.ttsError = '';
    saveSession();
    refreshCaptionCard(cap);
    return;
  }
  try {
    const { blob, ms, cached } = await postTts({
      text: plan.text, lang: myLang, voice: cap.voice || undefined, rate: cap.rate || '+0%',
    });
    if (epoch !== sessionEpoch || !state.captions.includes(cap)) return; // 会话已清空：丢弃过期结果
    cap.ttsPending = false;
    cap.ttsError = '';
    cap.tts = { lang: myLang, voice: cap.voice || '', ms, text: plan.text, cached: !!cached };
    cap.timing.tts = numOrNull(ms);
    cap.timing.ttsCache = !!cached;
    const captionMs = cap.timing.caption != null ? cap.timing.caption : 0;
    cap.timing.total = captionMs + (numOrNull(ms) || 0);
    saveSession();
    refreshCaptionCard(cap);
    if (autoplay && state.speak && !state.speakPaused && !manualPlay.has(cap.id) && epoch === sessionEpoch) {
      try {
        await speaker.playBlob(blob, { id: `auto:${cap.id}` });
      } catch (err) {
        cap.playErr = errorMessage(err, '朗读播放失败');
        refreshCaptionCard(cap);
      }
    }
  } catch (err) {
    if (epoch !== sessionEpoch || !state.captions.includes(cap)) return;
    cap.ttsPending = false;
    cap.tts = null;
    cap.ttsError = errorMessage(err, '朗读暂不可用');
    saveSession();
    refreshCaptionCard(cap);
    if (state.speak) toast('朗读暂不可用，字幕已正常显示。', { kind: 'info', duration: 2200 });
    if (isOfflineError(err)) checkHealth({ silent: true });
  }
}

/* ---------------- 朗读 / 复制 / 重试 ---------------- */
function currentReadTarget(cap) {
  const plan = readPlan(cap, state.myLang);
  return plan ? { ...plan, myLang: state.myLang, voice: state.voice || '', rate: rateParam(state.rate) } : null;
}
async function replayCaption(id) {
  const cap = state.captions.find((c) => c.id === id);
  if (!cap) return;
  manualPlay.add(id); // 手动朗读优先：后置自动合成完成时不再覆盖手动播放
  const cur = speaker.currentId;
  const reading = cur === `auto:${id}` || cur === `replay:${id}`;
  if (reading) {
    speaker.stop();
    return;
  }
  // 显式点击朗读按钮总是生效（静音只影响新句自动朗读），与用户预期一致
  if (state.speakPaused) {
    state.speakPaused = false;
    updatePauseUI();
  }
  const plan = readPlan(cap, state.myLang);
  if (!plan) {
    toast(`这句还没有可朗读的${langName(state.myLang)}文本，请切换收听语言或稍后重试。`, { kind: 'error', duration: 2800 });
    return;
  }
  const li = $(`#caption-feed .cap[data-id="${id}"]`);
  const btns = li ? [...li.querySelectorAll('[data-action="replay"]')] : [];
  btns.forEach((b) => b.classList.add('is-busy'));
  try {
    const { blob } = await postTts({ text: plan.text, lang: state.myLang, voice: state.voice || undefined, rate: rateParam(state.rate) });
    btns.forEach((b) => b.classList.remove('is-busy'));
    await speaker.playBlob(blob, { id: `replay:${id}` });
  } catch (err) {
    btns.forEach((b) => b.classList.remove('is-busy'));
    toast(errorMessage(err, '朗读失败，请稍后重试。'), { kind: 'error', title: '朗读失败' });
    if (isOfflineError(err)) checkHealth({ silent: true });
  }
}
async function copyCaption(id) {
  const cap = state.captions.find((c) => c.id === id);
  if (!cap) return;
  const lang = normalizeLang(cap.lang) || 'zh';
  const tr = cap.translations || {};
  const lines = [`【原文 · ${langName(lang)}】${cap.text}`];
  if (lang !== 'en' && tr.en && pickText(tr.en)) lines.push(`【English】${tr.en.text}`);
  if (lang !== 'zh' && tr.zh && pickText(tr.zh) && tr.zh.text.trim() !== cap.text.trim()) lines.push(`【中文】${tr.zh.text}`);
  try {
    await copyText(lines.join('\n'));
    toast('已复制这句字幕（原文 + 译文）。', { kind: 'success', duration: 1800 });
  } catch {
    toast('复制失败，请手动选择文本复制。', { kind: 'error' });
  }
}
async function retryTranslation(capId, target) {
  const cap = state.captions.find((c) => c.id === capId);
  if (!cap) return;
  const lang = normalizeLang(cap.lang) || 'zh';
  const btn = $(`#caption-feed .cap[data-id="${capId}"] [data-action="retry-mt"][data-target="${target}"]`);
  if (btn) {
    btn.disabled = true;
    btn.textContent = '重试中…';
  }
  try {
    const res = await postTranslate({ text: cap.text, source: lang, targets: [target] });
    const entry = res && res.translations ? res.translations[target] : null;
    let next = null;
    if (entry && typeof entry === 'object' && typeof entry.text === 'string' && entry.text.trim()) {
      next = { text: entry.text, ms: typeof entry.ms === 'number' ? entry.ms : null, provider: entry.provider || '' };
    }
    if (!next) throw new Error('翻译服务暂时没有返回结果，请稍后重试。');
    cap.translations = { ...(cap.translations || {}), [target]: next };
    if (cap.timing) {
      const mt = mtMs(cap.translations);
      if (mt != null) {
        const delta = cap.timing.mt != null ? Math.max(0, mt - cap.timing.mt) : mt;
        cap.timing.mt = mt;
        if (cap.timing.caption != null) cap.timing.caption += delta; // 字幕上屏 = ASR + 翻译，补译文后同步
        if (cap.timing.total != null) cap.timing.total += delta;
      }
    }
    saveSession();
    renderFeed();
    updateMetrics();
    if (state.bsOpen) renderBigscreen();
    toast('译文已补上。', { kind: 'success', duration: 1800 });
  } catch (err) {
    if (btn) {
      btn.disabled = false;
      btn.textContent = '重试';
    }
    toast(errorMessage(err, '翻译重试失败，请稍后再试。'), { kind: 'error', title: '翻译失败' });
    if (isOfflineError(err)) checkHealth({ silent: true });
  }
}

/* ---------------- 字幕流交互 ---------------- */
function toggleDetail(li, force) {
  if (!li) return;
  const open = typeof force === 'boolean' ? force : !li.classList.contains('is-open');
  li.classList.toggle('is-open', open);
  const db = li.querySelector('.cap-detail-btn');
  if (db) {
    db.setAttribute('aria-expanded', open ? 'true' : 'false');
    db.setAttribute('aria-label', open ? '收起这句的详情' : '展开这句的详情');
  }
}
function onFeedClick(e) {
  const actEl = e.target.closest('[data-action]');
  const li = e.target.closest('.cap');
  if (actEl && li) {
    const action = actEl.dataset.action;
    const id = actEl.dataset.id || li.dataset.id;
    if (action === 'replay') {
      e.preventDefault();
      e.stopPropagation();
      replayCaption(id);
      return;
    }
    if (action === 'copy') {
      e.preventDefault();
      e.stopPropagation();
      copyCaption(id);
      return;
    }
    if (action === 'detail') {
      e.preventDefault();
      e.stopPropagation();
      toggleDetail(li);
      return;
    }
    if (action === 'retry-mt') {
      e.preventDefault();
      e.stopPropagation();
      retryTranslation(id, actEl.dataset.target || 'en');
      return;
    }
  }
  if (li) toggleDetail(li);
}
function onFeedKeydown(e) {
  const li = e.target.closest && e.target.closest('.cap');
  if (!li) return;
  if (e.target !== li) return;
  if (e.key === 'Enter' || e.key === ' ') {
    e.preventDefault();
    e.stopPropagation();
    toggleDetail(li);
  }
}
function onPendingClick(e) {
  const actEl = e.target.closest('[data-pending-action]');
  if (!actEl) return;
  const action = actEl.dataset.pendingAction;
  if (action === 'retry') {
    retryPending();
  } else if (action === 'dismiss') {
    pendingError = null;
    refresh();
    announce('已关闭提示');
  } else if (action === 'sample') {
    pendingError = null;
    refresh();
    enqueueSample('yue');
  } else if (action === 'upload') {
    pendingError = null;
    refresh();
    const input = $('#audio-input');
    if (input) input.click();
  }
}
function retryPending() {
  const pe = pendingError;
  pendingError = null;
  if (!pe) {
    refresh();
    return;
  }
  if (pe.retryMic) {
    micAuto = false;
    micStatus = 'idle';
    refresh();
    if (state.mode === 'ptt') {
      toast('请按住麦克风或空格说话。', { kind: 'info', duration: 2200 });
    } else {
      startAuto();
    }
    return;
  }
  if (pe.retry) {
    enqueueJob({ ...pe.retry, epoch: sessionEpoch });
    return;
  }
  refresh();
}

/* ---------------- 麦克风控制 ---------------- */
async function startAuto() {
  if (micStatus !== 'idle') return;
  if (asrBusy()) {
    toast('语音模型还在加载中（首次启动会先下载约 460MB，可能数分钟到十几分钟），稍候再试；期间可先用「拍照翻译」与朗读。', { kind: 'info', title: '模型加载中', duration: 4200 });
    return;
  }
  pendingError = null;
  micAuto = true;
  micStatus = 'requesting';
  refresh();
  try {
    await mic.startAuto();
  } catch (err) {
    micAuto = false;
    micStatus = 'idle';
    handleMicError(err);
  }
}
function toggleAuto() {
  if (micAuto || micStatus === 'listening') {
    micAuto = false;
    mic.stopAuto();
    return;
  }
  if (state.mode === 'ptt') {
    setMode('auto');
  }
  startAuto();
}
function pttStart() {
  if (micStatus === 'listening' || micStatus === 'requesting') return;
  if (pttHeld || micStatus === 'recording') return;
  if (asrBusy()) {
    toast('语音模型还在加载中（首次启动会先下载约 460MB，可能数分钟到十几分钟），稍候再试；期间可先用「拍照翻译」与朗读。', { kind: 'info', title: '模型加载中', duration: 4200 });
    return;
  }
  pendingError = null;
  pttHeld = true;
  refresh();
  mic.startPtt();
}
function pttStop() {
  if (!pttHeld) return;
  pttHeld = false;
  mic.stopPtt();
  refresh();
}

/* ---------------- 控制台设置 ---------------- */
function dispatchReadConfig() {
  document.dispatchEvent(new CustomEvent('echoway:read-config'));
}
function setMyLang(lang) {
  if (!MY_LANGS.includes(lang) || state.myLang === lang) return;
  state.myLang = lang;
  syncControls();
  saveSettings();
  dispatchReadConfig();
  if (state.bsOpen) renderBigscreen();
  announce(`我的收听语言已切换为${langName(lang)}`);
}
function setSource(src) {
  state.source = src;
  syncControls();
  saveSettings();
}
function setMode(mode) {
  if (mode !== 'auto' && mode !== 'ptt') return;
  if (state.mode === mode) return;
  if (mode === 'ptt' && (micAuto || micStatus === 'listening')) {
    micAuto = false;
    mic.stopAuto();
  }
  if (mode === 'auto' && pttHeld) {
    pttHeld = false;
    mic.stopPtt();
  }
  state.mode = mode;
  saveSettings();
  syncControls();
  refresh();
  announce(mode === 'ptt' ? '已切换到按住说话模式' : '已切换到自动聆听模式');
}
function toggleSpeak(force) {
  const next = typeof force === 'boolean' ? force : !state.speak;
  if (next === state.speak) return;
  state.speak = next;
  saveSettings();
  const sw = $('#speak-toggle');
  if (sw) sw.setAttribute('aria-checked', next ? 'true' : 'false');
  if (!next) {
    speaker.stop();
    if (state.speakPaused) {
      state.speakPaused = false;
      updatePauseUI();
    }
  }
  updatePlaybackUI();
  dispatchReadConfig();
  toast(next ? '已开启自动朗读。' : '已静音：字幕照常更新，但不再自动朗读。', { kind: 'info', duration: 2200 });
  announce(next ? '自动朗读已开启' : '自动朗读已静音');
}
function syncControls() {
  for (const c of $$('#source-group .chip')) {
    const on = c.dataset.source === state.source;
    c.classList.toggle('is-active', on);
    c.setAttribute('aria-pressed', on ? 'true' : 'false');
  }
  for (const c of $$('#my-lang .chip')) {
    const on = c.dataset.lang === state.myLang;
    c.classList.toggle('is-active', on);
    c.setAttribute('aria-pressed', on ? 'true' : 'false');
  }
  populateVoiceSelect(state.voice);
  const rate = $('#rate');
  if (rate) {
    rate.value = String(state.rate);
    rate.setAttribute('aria-valuetext', rateText(state.rate));
  }
  const rv = $('#rate-value');
  if (rv) rv.textContent = rateText(state.rate);
  const sw = $('#speak-toggle');
  if (sw) sw.setAttribute('aria-checked', state.speak ? 'true' : 'false');
  for (const b of $$('.mode-btn')) {
    const on = b.dataset.mode === state.mode;
    b.classList.toggle('is-active', on);
    b.setAttribute('aria-checked', on ? 'true' : 'false');
  }
  updateTalkHint();
}

/* ---------------- 音频上传 ---------------- */
function onUploadPicked(file) {
  if (!file) return;
  const name = file.name || 'audio';
  const isAudio = (file.type && file.type.startsWith('audio/')) || /\.(mp3|wav|m4a|aac|ogg|webm|mp4|flac)$/i.test(name);
  if (!isAudio) {
    toast('请选择音频文件（mp3 / wav / m4a 等）。', { kind: 'error', title: '文件类型不支持' });
    return;
  }
  if (file.size > 25 * 1024 * 1024) {
    toast('音频超过 25 MB，请压缩或截取后再上传。', { kind: 'error', title: '文件太大' });
    return;
  }
  enqueueJob({
    kind: 'upload', label: name.length > 24 ? `${name.slice(0, 21)}…` : name,
    source: state.source, audio: file, filename: name,
    myLang: state.myLang, voice: state.voice || '', rate: rateParam(state.rate),
  });
}

/* ---------------- 导出 / 清空 ---------------- */
function exportNotes() {
  const caps = [...state.captions].reverse();
  if (!caps.length) {
    toast('还没有字幕可导出，先说一句或试一个示例吧。', { kind: 'info', duration: 2400 });
    return;
  }
  const lines = [];
  lines.push('# 一路同声 EchoWay · 同传笔记', '');
  lines.push(`- 导出时间：${fmtDateTime(Date.now())}`);
  lines.push(`- 记录句数：${caps.length} 句`);
  lines.push(`- 我的收听语言：${langName(state.myLang)}${state.voice ? `（${voiceLabel(state.voice)} · 语速 ${rateText(state.rate)}）` : ''}`);
lines.push('- 链路：本机 Whisper ASR → 在线翻译 → edge 神经 TTS；音频不离开设备', '');
  lines.push('---', '');
  caps.forEach((cap, i) => {
    const lang = normalizeLang(cap.lang) || 'zh';
    const tr = cap.translations || {};
    const t = cap.timing || {};
    lines.push(`## ${String(i + 1).padStart(2, '0')} · ${fmtClock(cap.ts)} · ${langName(lang)}${cap.label ? ` · ${cap.label}` : ''}`, '');
    lines.push('**原文**', '', `> ${cap.text.replace(/\r?\n+/g, ' ')}`, '');
    if (lang !== 'en' && tr.en && pickText(tr.en)) lines.push('**English**', '', `> ${tr.en.text.replace(/\r?\n+/g, ' ')}`, '');
    if (lang !== 'zh' && tr.zh && pickText(tr.zh) && tr.zh.text.trim() !== cap.text.trim()) lines.push('**中文**', '', `> ${tr.zh.text.replace(/\r?\n+/g, ' ')}`, '');
    const ttsNote = cap.ttsError ? ' · TTS 不可用' : (cap.ttsPending ? ' · 朗读合成中' : (!cap.tts ? ' · 无朗读音频' : ''));
    lines.push(`*ASR ${fmtSec(t.asr)} · MT ${fmtSec(t.mt)} · 字幕上屏 ${fmtSec(t.caption)} · TTS ${fmtSec(t.tts)} · 端到端 ${fmtSec(t.total)}${ttsNote}*`, '');
    lines.push('---', '');
  });
  lines.push('> 由一路同声 EchoWay 在本机生成 · 听力无障碍 · 粤 · 普 · 英');
  const filename = 'echoway-captions.txt';
  try {
    downloadFile(filename, `${lines.join('\n')}\n`, 'text/markdown;charset=utf-8');
    toast(`已导出 ${caps.length} 句字幕到 ${filename}。`, { kind: 'success', title: '导出成功' });
  } catch {
    toast('导出失败，请检查浏览器下载权限后重试。', { kind: 'error', title: '导出失败' });
  }
}
function openClearModal() {
  if (!state.captions.length) {
    toast('当前会话还是空的，无需清空。', { kind: 'info', duration: 1800 });
    return;
  }
  const m = $('#clear-modal');
  if (!m) return;
  modalFocus = document.activeElement;
  m.hidden = false;
  window.setTimeout(() => {
    const c = $('#clear-cancel');
    if (c) c.focus({ preventScroll: true });
  }, 30);
}
function closeClearModal() {
  const m = $('#clear-modal');
  if (!m || m.hidden) return;
  m.hidden = true;
  if (modalFocus && typeof modalFocus.focus === 'function' && document.contains(modalFocus)) modalFocus.focus({ preventScroll: true });
  modalFocus = null;
}
function confirmClear() {
  closeClearModal();
  sessionEpoch += 1;
  queue = [];
  ttsChain = Promise.resolve();
  manualPlay.clear();
  pendingError = null;
  micAuto = false;
  pttHeld = false;
  try { speaker.stop(); } catch { /* noop */ }
  state.captions = [];
  state.follow = true;
  clearSessionStorage();
  renderFeed();
  updateMetrics();
  refresh();
  renderBigscreen();
  document.dispatchEvent(new CustomEvent('echoway:cleared'));
  toast('会话已清空，可以重新开始。', { kind: 'success', duration: 2200 });
  announce('会话已清空');
}

/* ---------------- 课堂大屏 ---------------- */
function bsPlan(cap) {
  const myLang = state.myLang;
  const lang = normalizeLang(cap.lang) || 'zh';
  const tr = cap.translations || {};
  if (myLang === 'en') {
    if (lang === 'en') return { target: 'en', label: 'English · 原文', text: cap.text, note: false };
    const en = pickText(tr.en);
    if (en) return { target: 'en', label: 'English', text: en, note: false };
    return { target: 'en', label: 'English', text: '英文译文暂不可用，请查看原文或稍后重试。', note: true };
  }
  if (lang === 'zh' || lang === 'yue') {
    return { target: lang, label: `${langName(lang)} · 原文`, text: cap.text, note: false };
  }
  const zh = pickText(tr.zh);
  if (zh) return { target: 'zh', label: '中文', text: zh, note: false };
  return { target: 'zh', label: '中文', text: '中文译文暂不可用，请查看原文或稍后重试。', note: true };
}
function renderBigscreen(forceId) {
  const bs = $('#bigscreen');
  if (!bs || bs.hidden) return;
  const latest = state.captions[0] || null;
  const empty = $('#bs-empty');
  const content = $('#bs-content');
  if (empty) empty.hidden = !!latest;
  if (content) content.hidden = !latest;
  if (!latest) {
    const prev = $('#bs-prev');
    if (prev) prev.innerHTML = '';
    updateBsTtsState();
    return;
  }
  const lang = normalizeLang(latest.lang) || 'zh';
  const lc = lcOf(lang);
  const meta = langMeta(lang);
  const badge = $('#bs-badge');
  if (badge) {
    badge.textContent = meta.badge;
    badge.className = `lang-badge ${lc}`;
  }
  const metaText = $('#bs-meta-text');
  if (metaText) metaText.textContent = `${langName(lang)}${latest.label ? ` · ${latest.label}` : ''}`;
  const clock = $('#bs-clock');
  if (clock) clock.textContent = fmtClock(latest.ts);
  const plan = bsPlan(latest);
  const trans = $('#bs-trans');
  if (trans) trans.dataset.target = plan.target;
  const label = $('#bs-trans-label');
  if (label) label.textContent = plan.label;
  const trEl = $('#bs-tr');
  if (trEl) {
    trEl.textContent = plan.text;
    trEl.classList.toggle('is-note', !!plan.note);
    trEl.setAttribute('lang', plan.target === 'en' ? 'en' : 'zh');
  }
  const src = $('#bs-src');
  if (src) {
    src.textContent = latest.text;
    src.setAttribute('lang', lang === 'en' ? 'en' : 'zh');
  }
  // 上几句
  const prevEl = $('#bs-prev');
  if (prevEl) {
    const prev = state.captions.slice(1, 4).reverse();
    prevEl.innerHTML = prev.map((c) => {
      const l = normalizeLang(c.lang) || 'zh';
      const m = langMeta(l);
      const p = bsPlan(c);
      return `<li><span class="lp-badge ${lcOf(l)}">${m.badge}</span><span class="lp-src">${escapeHtml(c.text)}</span><span class="lp-tr">${escapeHtml(p.text)}</span></li>`;
    }).join('');
  }
  // 新句入场动画：重放 .bs-current 的动画
  const cur = $('#bs-current');
  if (cur && forceId && forceId !== bsRenderedId) {
    bsRenderedId = forceId;
    cur.style.animation = 'none';
    void cur.offsetWidth; // reflow
    cur.style.animation = '';
  } else if (!bsRenderedId) {
    bsRenderedId = latest.id;
  }
  updateBsTtsState();
}
function syncBsFontButtons() {
  const val = $('#bs-font-val');
  if (val) val.textContent = `${state.bsFont}%`;
  const minus = $('#bs-font-minus');
  const plus = $('#bs-font-plus');
  if (minus) minus.disabled = state.bsFont <= BS_FONT_STEPS[0];
  if (plus) plus.disabled = state.bsFont >= BS_FONT_STEPS[BS_FONT_STEPS.length - 1];
}
function adjustBsFont(delta) {
  const idx = BS_FONT_STEPS.indexOf(state.bsFont);
  const base = idx >= 0 ? idx : BS_FONT_STEPS.indexOf(100);
  const next = BS_FONT_STEPS[clamp(base + delta, 0, BS_FONT_STEPS.length - 1)];
  if (next === state.bsFont) return;
  state.bsFont = next;
  saveSettings();
  applyAppearance();
  syncBsFontButtons();
}
function showBsControls() {
  const bs = $('#bigscreen');
  if (!bs || bs.hidden) return;
  bs.classList.add('controls-on');
  window.clearTimeout(bsTimer);
  bsTimer = window.setTimeout(() => {
    if (state.bsOpen) bs.classList.remove('controls-on');
  }, 2800);
}
function openBigscreen() {
  const bs = $('#bigscreen');
  if (!bs || state.bsOpen) return;
  state.bsOpen = true;
  state.speakPaused = false;
  lastFocusBs = document.activeElement;
  bsRenderedId = null;
  bs.hidden = false;
  document.body.style.overflow = 'hidden';
  renderBigscreen();
  syncBsFontButtons();
  updatePauseUI();
  showBsControls();
  window.setTimeout(() => {
    const exit = $('#bs-exit');
    if (exit) exit.focus({ preventScroll: true });
  }, 40);
  if (state.captions[0]) announce(`课堂大屏已打开。最新一句：${state.captions[0].text}`);
  else announce('课堂大屏已打开，等待第一句话');
}
function closeBigscreen() {
  if (!state.bsOpen) return;
  state.bsOpen = false;
  const bs = $('#bigscreen');
  if (bs) {
    bs.hidden = true;
    bs.classList.remove('controls-on');
  }
  document.body.style.overflow = '';
  window.clearTimeout(bsTimer);
  if (state.speakPaused) {
    state.speakPaused = false;
    speaker.resume();
  }
  updatePauseUI();
  if (lastFocusBs && typeof lastFocusBs.focus === 'function' && document.contains(lastFocusBs)) lastFocusBs.focus({ preventScroll: true });
  lastFocusBs = null;
  window.setTimeout(() => {
    if (state.captions[0]) announce(`已退出课堂大屏。最新一句：${state.captions[0].text}`);
  }, 30);
}
function updatePauseUI() {
  const btn = $('#bs-pause');
  const label = $('#bs-pause-label');
  if (btn) btn.setAttribute('aria-pressed', state.speakPaused ? 'true' : 'false');
  if (label) label.textContent = state.speakPaused ? '继续朗读' : '暂停朗读';
  updateBsTtsState();
}
function togglePause() {
  state.speakPaused = !state.speakPaused;
  if (state.speakPaused) {
    if (speaker.isPlaying() || speaker.isPaused()) speaker.pause();
  } else {
    if (speaker.isPaused()) speaker.resume();
    else {
      const latest = state.captions[0];
      if (latest && (latest.tts || latest.ttsPending)) void replayCaption(latest.id);
    }
  }
  updatePauseUI();
  announce(state.speakPaused ? '已暂停朗读' : '已恢复朗读');
}

/* ---------------- 快捷键入口（由 app.js 路由） ---------------- */
function spaceDown() {
  // 自动聆听进行中时不触发按住说话
  if (micAuto || micStatus === 'listening' || micStatus === 'requesting') return;
  if (pttHeld || micStatus === 'recording') return;
  pttStart();
}
function spaceUp() {
  if (pttHeld) pttStop();
}

/* ---------------- 事件绑定 ---------------- */
function wire() {
  // 听到的语言
  const sg = $('#source-group');
  if (sg) {
    sg.addEventListener('click', (e) => {
      const b = e.target.closest('.chip');
      if (b && b.dataset.source) setSource(b.dataset.source);
    });
  }
  // 我的收听语言
  const ml = $('#my-lang');
  if (ml) {
    ml.addEventListener('click', (e) => {
      const b = e.target.closest('.chip');
      if (b && b.dataset.lang) setMyLang(b.dataset.lang);
    });
  }
  // 拍照页的本地语言切换 → 同步「我的收听语言」
  document.addEventListener('echoway:set-lang', (e) => {
    const lang = e && e.detail && e.detail.lang;
    if (lang) setMyLang(lang);
  });
  // 音色
  const vs = $('#voice-select');
  if (vs) {
    vs.addEventListener('change', () => {
      state.voice = vs.value || '';
      saveSettings();
      dispatchReadConfig();
    });
  }
  // 语速
  const rate = $('#rate');
  if (rate) {
    rate.addEventListener('input', () => {
      state.rate = clamp(Number(rate.value) || 0, -20, 20);
      const rv = $('#rate-value');
      if (rv) rv.textContent = rateText(state.rate);
      rate.setAttribute('aria-valuetext', rateText(state.rate));
      saveSettings();
      dispatchReadConfig();
    });
  }
  // 朗读开关
  const sw = $('#speak-toggle');
  if (sw) sw.addEventListener('click', () => toggleSpeak());
  // 模式
  for (const b of $$('.mode-btn')) {
    b.addEventListener('click', () => setMode(b.dataset.mode));
  }
  // 麦克风
  const micBtn = $('#mic-btn');
  if (micBtn) {
    micBtn.addEventListener('pointerdown', (e) => {
      if (state.mode !== 'ptt') return;
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      e.preventDefault();
      pttStart();
    });
    micBtn.addEventListener('click', (e) => {
      if (state.mode === 'ptt') return; // 按住说话：click 不处理
      e.preventDefault();
      toggleAuto();
    });
    micBtn.addEventListener('keydown', (e) => {
      if (state.mode !== 'ptt') return;
      if (e.key === ' ' || e.key === 'Enter') {
        e.preventDefault();
        e.stopPropagation();
        if (!e.repeat) pttStart();
      }
    });
    micBtn.addEventListener('keyup', (e) => {
      if (state.mode !== 'ptt') return;
      if (e.key === ' ' || e.key === 'Enter') {
        e.preventDefault();
        e.stopPropagation();
        pttStop();
      }
    });
    micBtn.addEventListener('blur', () => {
      if (pttHeld) pttStop();
    });
  }
  window.addEventListener('pointerup', () => {
    if (pttHeld && state.mode === 'ptt') pttStop();
  });
  window.addEventListener('pointercancel', () => {
    if (pttHeld && state.mode === 'ptt') pttStop();
  });
  // 示例按钮
  for (const b of $$('.sample[data-sample]')) {
    b.addEventListener('click', () => enqueueSample(b.dataset.sample));
  }
  // 上传音频
  const upBtn = $('#upload-btn');
  const upInput = $('#audio-input');
  if (upBtn && upInput) {
    upBtn.addEventListener('click', () => upInput.click());
    upInput.addEventListener('change', () => {
      const f = upInput.files && upInput.files[0];
      upInput.value = '';
      if (f) onUploadPicked(f);
    });
  }
  // 空状态按钮
  const emptyStart = $('#empty-start');
  if (emptyStart) {
    emptyStart.addEventListener('click', () => {
      if (state.mode === 'ptt') {
        const mb = $('#mic-btn');
        if (mb) mb.focus({ preventScroll: true });
        toast('当前是「按住说话」模式：按住麦克风或空格说话。', { kind: 'info', duration: 2400 });
        return;
      }
      toggleAuto();
    });
  }
  const emptySample = $('#empty-sample');
  if (emptySample) emptySample.addEventListener('click', () => enqueueSample('yue'));
  // 字幕流交互
  const feed = $('#caption-feed');
  if (feed) {
    feed.addEventListener('click', onFeedClick);
    feed.addEventListener('keydown', onFeedKeydown);
  }
  const pend = $('#feed-pending');
  if (pend) pend.addEventListener('click', onPendingClick);
  // 滚动跟随 / 回到最新
  const sc = $('#feed-scroll');
  if (sc) {
    sc.addEventListener('scroll', () => {
      const near = isNearBottom();
      const jump = $('#jump-latest');
      if (near) {
        state.follow = true;
        if (jump) jump.hidden = true;
      } else {
        state.follow = false;
        if (jump) jump.hidden = state.captions.length === 0;
      }
    }, { passive: true });
  }
  const jump = $('#jump-latest');
  if (jump) {
    jump.addEventListener('click', () => {
      state.follow = true;
      scrollToLatest('smooth');
      jump.hidden = true;
    });
  }
  // 导出 / 清空 / 弹窗
  const ex = $('#export-btn');
  if (ex) ex.addEventListener('click', exportNotes);
  const clr = $('#clear-btn');
  if (clr) clr.addEventListener('click', openClearModal);
  const cancel = $('#clear-cancel');
  if (cancel) cancel.addEventListener('click', closeClearModal);
  const confirm = $('#clear-confirm');
  if (confirm) confirm.addEventListener('click', confirmClear);
  const modal = $('#clear-modal');
  if (modal) {
    modal.addEventListener('click', (e) => {
      if (e.target.closest('[data-close-modal]')) closeClearModal();
    });
    modal.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        closeClearModal();
      } else if (e.key === 'Tab') {
        const card = modal.querySelector('.modal-card');
        if (card) trapFocus(card, e);
      }
    });
  }
  // 大屏
  const bs = $('#bigscreen');
  if (bs) {
    bs.addEventListener('pointermove', showBsControls, { passive: true });
    bs.addEventListener('pointerdown', showBsControls, { passive: true });
    bs.addEventListener('focusin', showBsControls);
    bs.addEventListener('keydown', (e) => {
      if (e.key === 'Tab') trapFocus(bs, e);
    });
  }
  const bsExit = $('#bs-exit');
  if (bsExit) bsExit.addEventListener('click', closeBigscreen);
  const bsMinus = $('#bs-font-minus');
  if (bsMinus) bsMinus.addEventListener('click', () => adjustBsFont(-1));
  const bsPlus = $('#bs-font-plus');
  if (bsPlus) bsPlus.addEventListener('click', () => adjustBsFont(1));
  const bsPause = $('#bs-pause');
  if (bsPause) bsPause.addEventListener('click', togglePause);
  // 窄屏控制台折叠
  const cToggle = $('#console-toggle');
  if (cToggle) {
    cToggle.addEventListener('click', () => {
      const c = $('#console');
      if (!c) return;
      const collapsed = c.classList.toggle('is-collapsed');
      cToggle.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
      const lbl = $('#console-toggle-label');
      if (lbl) lbl.textContent = collapsed ? '展开控制台' : '收起控制台';
    });
  }
  // 播放器状态
  speaker.subscribe((info) => {
    if (lastPlayId && !info.playing && !info.paused) {
      const cid = String(lastPlayId).split(':')[1];
      const cap = state.captions.find((c) => c.id === cid);
      if (cap) cap.played = true;
    }
    if (info.playing || info.paused) lastPlayId = info.id;
    else lastPlayId = null;
    updatePlaybackUI();
  });
}
let lastPlayId = null;

/* ---------------- 初始化 ---------------- */
export function initLive() {
  if (!wired) {
    wired = true;
    wire();
  }
  syncControls();
  syncBusy();
  renderFeed();
  updateMetrics();
  refresh();
  renderBigscreen();
  syncBsFontButtons();
  updatePauseUI();
  return api;
}

export const api = {
  toggleSpeak,
  setMyLang,
  spaceDown,
  spaceUp,
  pttStart,
  pttStop,
  openBigscreen,
  closeBigscreen,
  isBigscreenOpen: () => state.bsOpen,
  isClearModalOpen: () => {
    const m = $('#clear-modal');
    return !!m && !m.hidden;
  },
  closeClearModal,
  openClearModal,
  exportNotes,
  enqueueSample,
  stopAll() {
    micAuto = false;
    pttHeld = false;
    mic.stopAuto();
    speaker.stop();
  },
  speaker,
};
