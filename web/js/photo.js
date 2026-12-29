/* EchoWay · 拍照翻译：拖拽/选图/示例 → OCR 坐标框 + 逐行译文 + 朗读 */
import { $, $$, normalizeLang, langName, langMeta, fmtSec, escapeHtml, announce } from './util.js';
import { state } from './store.js';
import { postImageTranslate, postTts, postTranslate, fetchAudioBlob, errorMessage, isOfflineError } from './api.js';
import { toast } from './ui.js';
import { speaker } from './live.js';
import { allVoices, checkHealth } from './engine.js';

const PHOTO_SAMPLES = {
  menu: { url: '/samples/menu_zh.png', filename: 'menu_zh.png', label: '茶餐厅菜单' },
  notice: { url: '/samples/notice_en.png', filename: 'notice_en.png', label: 'English notice' },
};
const SRC_LABEL = { zh: '中文', en: 'English', mixed: '中英混合' };
const MAX_BYTES = 12 * 1024 * 1024;
const LOAD_STAGES = [
  { at: 0, preview: '本机 OCR 识别中…', text: '本机 OCR 识别文字中…', step: 0 },
      { at: 1500, preview: '在线翻译逐行生成中…', text: '在线翻译逐行生成中…', step: 1 },
  { at: 3600, preview: '准备朗读音频…', text: '准备朗读音频…', step: 2 },
];

let wired = false;
let seq = 0;
let controller = null;
let timers = [];
let stageTimer = null;
let photo = {
  status: 'idle', // idle | loading | success | error
  data: null,
  file: null,
  name: '',
  sampleKey: '',
  previewUrl: '',
  readAllBusy: false,
  lang: '', // 本轮识别所用的「我的收听语言」；朗读语言跟随它
};
let lastPlayState = { id: null, playing: false, paused: false };
let reanalyzeTimer = null;

/* ---------------- 小工具 ---------------- */
const el = (id) => document.getElementById(id);
function clearObjectUrl() {
  if (photo.previewUrl && photo.previewUrl.startsWith('blob:')) {
    try { URL.revokeObjectURL(photo.previewUrl); } catch { /* noop */ }
  }
  photo.previewUrl = '';
}
function clearTimers() {
  for (const t of timers) window.clearTimeout(t);
  timers = [];
  if (stageTimer) {
    window.clearTimeout(stageTimer);
    stageTimer = null;
  }
}
function voiceFor(lang) {
  const id = state.voice || '';
  if (!id) return undefined;
  const v = allVoices().find((x) => x.id === id);
  if (v && v.lang && v.lang !== lang) return undefined;
  return id;
}
function detectTextLang(text) {
  return /[\u3400-\u9fff\uf900-\ufaff]/.test(text) ? 'zh' : 'en';
}
function lineTargets(line) {
  const tr = (line && line.translations) || {};
  const out = [];
  if (tr.en) out.push('en');
  if (tr.zh) out.push('zh');
  return out;
}
function primaryTarget(line) {
  const ts = lineTargets(line);
  return ts[0] || 'en';
}
function overlayTarget(lines) {
  const all = new Set();
  for (const l of lines) for (const t of lineTargets(l)) all.add(t);
  if (all.has('en') && !all.has('zh')) return 'en';
  if (all.has('zh') && !all.has('en')) return 'zh';
  return all.has('en') ? 'en' : 'zh';
}
function primaryTargetText(lines) {
  const all = new Set();
  for (const l of lines) for (const t of lineTargets(l)) all.add(t);
  if (all.has('en') && all.has('zh')) return 'English + 中文';
  if (all.has('en')) return 'English';
  if (all.has('zh')) return '中文';
  return '';
}

/* ---------------- 行/框高亮联动 ---------------- */
function setActive(i, { scroll = false } = {}) {
  const lines = el('ocr-lines');
  const overlay = el('ocr-overlay');
  if (!lines || !overlay) return;
  const idx = String(i);
  for (const node of lines.querySelectorAll('.ocr-line')) node.classList.toggle('is-active', node.dataset.i === idx);
  for (const node of overlay.querySelectorAll('.ocr-box')) node.classList.toggle('is-active', node.dataset.i === idx);
  if (scroll) {
    const line = lines.querySelector(`.ocr-line[data-i="${idx}"]`);
    if (line && typeof line.scrollIntoView === 'function') {
      const reduce = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      line.scrollIntoView({ block: 'nearest', behavior: reduce ? 'auto' : 'smooth' });
    }
  }
}
function clearActive() {
  const lines = el('ocr-lines');
  const overlay = el('ocr-overlay');
  if (lines) for (const n of lines.querySelectorAll('.ocr-line.is-active')) n.classList.remove('is-active');
  if (overlay) for (const n of overlay.querySelectorAll('.ocr-box.is-active')) n.classList.remove('is-active');
}

/* ---------------- 渲染：坐标框 ---------------- */
function boxRect(box) {
  if (!Array.isArray(box) || !box.length) return null;
  const xs = [];
  const ys = [];
  for (const p of box) {
    let x;
    let y;
    if (Array.isArray(p)) [x, y] = [Number(p[0]), Number(p[1])];
    else if (p && typeof p === 'object') [x, y] = [Number(p.x ?? p[0]), Number(p.y ?? p[1])];
    else continue;
    if (Number.isFinite(x)) xs.push(x);
    if (Number.isFinite(y)) ys.push(y);
  }
  if (!xs.length || !ys.length) return null;
  return { x1: Math.min(...xs), y1: Math.min(...ys), x2: Math.max(...xs), y2: Math.max(...ys) };
}
function renderBoxes(data) {
  const overlay = el('ocr-overlay');
  if (!overlay) return;
  const lines = Array.isArray(data.lines) ? data.lines : [];
  overlay.innerHTML = '';
  const img = el('photo-img');
  const W = Number(data.width) || (img && img.naturalWidth) || 0;
  const H = Number(data.height) || (img && img.naturalHeight) || 0;
  if (!W || !H) return;
  overlay.dataset.target = overlayTarget(lines);
  const frag = [];
  lines.forEach((line, i) => {
    const r = boxRect(line && line.box);
    if (!r) return;
    const left = Math.max(0, Math.min(100, (r.x1 / W) * 100));
    const top = Math.max(0, Math.min(100, (r.y1 / H) * 100));
    const w = Math.max(0.6, Math.min(100 - left, ((r.x2 - r.x1) / W) * 100));
    const h = Math.max(0.8, Math.min(100 - top, ((r.y2 - r.y1) / H) * 100));
    const target = primaryTarget(line);
    const alpha = i < 9 ? `0${i + 1}` : String(i + 1);
    frag.push(`<button type="button" class="ocr-box" tabindex="-1" data-i="${i}" style="left:${left.toFixed(3)}%;top:${top.toFixed(3)}%;width:${w.toFixed(3)}%;height:${h.toFixed(3)}%;animation-delay:${(i * 36).toFixed(0)}ms" aria-label="第 ${i + 1} 行坐标框"><span class="box-num">${alpha}</span></button>`);
  });
  overlay.innerHTML = frag.join('');
  overlay.dataset.target = overlayTarget(lines);
  for (const b of overlay.querySelectorAll('.ocr-box')) {
    const idx = Number(b.dataset.i);
    b.addEventListener('mouseenter', () => {
      const line = el('ocr-lines') && el('ocr-lines').querySelector(`.ocr-line[data-i="${idx}"]`);
      if (line) line.classList.add('is-active');
    });
    b.addEventListener('mouseleave', () => {
      const line = el('ocr-lines') && el('ocr-lines').querySelector(`.ocr-line[data-i="${idx}"]`);
      if (line) line.classList.remove('is-active');
    });
    b.addEventListener('focus', () => setActive(idx));
    b.addEventListener('click', (e) => {
      e.preventDefault();
      const idx2 = Number(b.dataset.i);
      setActive(idx2, { scroll: true });
      readLine(idx2);
    });
  }
}

/* ---------------- 渲染：结果行 ---------------- */
function transRowHtml(tag, entry, i) {
  const label = tag === 'en' ? 'EN' : '中文';
  const text = entry && typeof entry.text === 'string' ? entry.text : '';
  if (text.trim()) {
    return `<div class="line-trans"><span class="trans-tag ${tag}">${label}</span><span class="line-tr" lang="${tag === 'en' ? 'en' : 'zh'}">${escapeHtml(text)}</span></div>`;
  }
  return `<div class="line-trans"><span class="trans-tag ${tag}">${label}</span><span class="line-tr is-error">译文暂不可用<button type="button" class="trans-retry" data-action="retry-line" data-i="${i}" data-target="${tag}">重试</button></span></div>`;
}
function lineHtml(line, i) {
  const src = String((line && line.source) || '');
  const tr = (line && line.translations) || {};
  const targets = lineTargets(line);
  const rows = targets.length
    ? targets.map((t) => transRowHtml(t, tr[t], i)).join('')
    : '';
  const target = primaryTarget(line);
  const alpha = i < 9 ? `0${i + 1}` : String(i + 1);
  const srcLang = detectTextLang(src) === 'zh' ? 'zh' : 'en';
  return `<li class="ocr-line" data-i="${i}" data-target="${target}" data-testid="ocr-line" tabindex="0" style="animation-delay:${(i * 42).toFixed(0)}ms" aria-label="第 ${i + 1} 行：${escapeHtml(src.slice(0, 40))}。点击或按回车朗读">
  <span class="line-no">${alpha}</span>
  <div class="line-body">
    <p class="line-src" lang="${srcLang}">${escapeHtml(src)}</p>
    ${rows}
  </div>
  <span class="line-actions">
    <button type="button" class="cap-btn" data-action="read-line" data-i="${i}" aria-label="朗读第 ${i + 1} 行" title="朗读这一行（按当前收听语言）"><svg class="ico" aria-hidden="true"><use href="#i-volume"/></svg></button>
  </span>
</li>`;
}
function renderLines(data) {
  const linesEl = el('ocr-lines');
  if (!linesEl) return;
  const lines = Array.isArray(data.lines) ? data.lines : [];
  linesEl.innerHTML = lines.map((l, i) => lineHtml(l, i)).join('');
  linesEl.hidden = lines.length === 0;
  linesEl.scrollTop = 0;
  wireLines();
}
function wireLines() {
  const linesEl = el('ocr-lines');
  if (!linesEl || linesEl.dataset.wired === '1') return;
  linesEl.dataset.wired = '1';
  linesEl.addEventListener('mouseover', (e) => {
    const li = e.target.closest('.ocr-line');
    if (!li) return;
    const box = el('ocr-overlay') && el('ocr-overlay').querySelector(`.ocr-box[data-i="${li.dataset.i}"]`);
    if (box) box.classList.add('is-active');
  });
  linesEl.addEventListener('mouseout', (e) => {
    const li = e.target.closest('.ocr-line');
    if (!li) return;
    if (e.relatedTarget && li.contains(e.relatedTarget)) return;
    const box = el('ocr-overlay') && el('ocr-overlay').querySelector(`.ocr-box[data-i="${li.dataset.i}"]`);
    if (box) box.classList.remove('is-active');
  });
  linesEl.addEventListener('click', (e) => {
    const retry = e.target.closest('[data-action="retry-line"]');
    if (retry) {
      e.preventDefault();
      e.stopPropagation();
      retryLine(Number(retry.dataset.i), retry.dataset.target || 'en', retry);
      return;
    }
    const readBtn = e.target.closest('[data-action="read-line"]');
    const li = e.target.closest('.ocr-line');
    if (!li) return;
    const idx = Number(li.dataset.i);
    if (readBtn) {
      e.preventDefault();
      e.stopPropagation();
    }
    setActive(idx, { scroll: false });
    readLine(idx);
  });
  linesEl.addEventListener('keydown', (e) => {
    const li = e.target.closest('.ocr-line');
    if (!li || e.target !== li) return;
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      e.stopPropagation();
      const idx = Number(li.dataset.i);
      setActive(idx, { scroll: false });
      readLine(idx);
    }
  });
  linesEl.addEventListener('focusin', (e) => {
    const li = e.target.closest('.ocr-line');
    if (li) setActive(Number(li.dataset.i));
  });
}

/* ---------------- 界面状态 ---------------- */
function syncLangPill() {
  const pill = el('photo-lang-pill');
  const txt = el('photo-lang-text');
  const off = state.myLang === 'off';
  if (txt) txt.textContent = off ? '朗读 · 关闭' : `朗读 · ${langName(state.myLang)}`;
  if (pill) {
    pill.title = off
      ? '朗读已关闭（实时同传页的朗读开关）；选择粤语/普通话/English 可开启朗读'
      : `当前朗读语言：${langName(state.myLang)}（与实时同传「我的收听语言」同步）`;
  }
  for (const b of $$('[data-photo-lang]')) {
    const on = b.dataset.photoLang === state.myLang;
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
    b.classList.toggle('is-on', on);
  }
}
function setLoading(on) {
  const frame = el('preview-frame');
  if (frame) frame.classList.toggle('is-loading', on);
  const pl = el('preview-loading');
  if (pl) pl.hidden = !on;
}
function applyStage(stage) {
  const plText = el('preview-loading-text');
  if (plText) plText.textContent = stage.preview;
  const text = el('photo-loading-text');
  if (text) text.textContent = stage.text;
  const steps = el('photo-loading-steps');
  if (steps) {
    [...steps.children].forEach((n, i) => {
      n.classList.toggle('is-done', i < stage.step);
      n.classList.toggle('is-on', i === stage.step);
    });
  }
}
function startStages() {
  clearTimers();
  applyStage(LOAD_STAGES[0]);
  for (const st of LOAD_STAGES.slice(1)) {
    timers.push(window.setTimeout(() => {
      if (photo.status === 'loading') applyStage(st);
    }, st.at));
  }
}
function showPanel(which) {
  const map = { empty: 'photo-empty', loading: 'photo-loading', error: 'photo-error', lines: 'ocr-lines' };
  for (const [key, id] of Object.entries(map)) {
    const node = el(id);
    if (node) node.hidden = key !== which;
  }
  const timings = el('photo-timings');
  if (timings && which !== 'lines') timings.hidden = true;
  const speakAll = el('photo-speak-all');
  if (speakAll) speakAll.disabled = which !== 'lines';
  if (which !== 'lines') {
    const linesEl = el('ocr-lines');
    if (linesEl) linesEl.innerHTML = '';
    const overlay = el('ocr-overlay');
    if (overlay) overlay.innerHTML = '';
  }
}
function resetReadAllUI() {
  const btn = el('photo-speak-all');
  if (!btn) return;
  const playing = speaker.currentId === 'photo:all';
  btn.classList.toggle('is-playing', playing || photo.readAllBusy);
  const label = el('photo-speak-label');
  if (label) label.textContent = photo.readAllBusy ? '准备朗读…' : playing ? '停止朗读' : '朗读全部';
  btn.setAttribute('aria-label', playing ? '停止朗读全部' : '朗读全部译文');
}
function syncLineButtons() {
  const linesEl = el('ocr-lines');
  if (!linesEl) return;
  const cur = speaker.currentId || '';
  const paused = speaker.isPaused();
  for (const btn of linesEl.querySelectorAll('[data-action="read-line"]')) {
    const i = btn.dataset.i;
    const mine = cur === `photo:line:${i}`;
    btn.classList.toggle('is-playing', mine);
    btn.setAttribute('aria-label', mine ? (paused ? '继续朗读这一行' : '停止朗读这一行') : `朗读第 ${Number(i) + 1} 行`);
    btn.title = mine ? (paused ? '继续朗读' : '停止朗读') : '朗读这一行（按当前收听语言）';
  }
}

/* ---------------- 预览图片 ---------------- */
function showPreview(url, name) {
  clearObjectUrl();
  photo.previewUrl = url;
  const img = el('photo-img');
  const drop = el('photo-drop');
  const idle = el('drop-idle');
  const preview = el('drop-preview');
  if (drop) drop.dataset.state = 'preview';
  if (idle) idle.hidden = true;
  if (preview) preview.hidden = false;
  const fn = el('photo-filename');
  if (fn) fn.textContent = name || '图片';
  const dims = el('photo-dims');
  if (dims) dims.textContent = '';
  if (img) {
    img.onload = () => {
      if (dims && img.naturalWidth) dims.textContent = `${img.naturalWidth} × ${img.naturalHeight}`;
    };
    img.alt = `待翻译图片预览：${name || '图片'}`;
    img.src = url;
  }
}
function resetToIdle() {
  seq += 1;
  if (controller) {
    try { controller.abort(); } catch { /* noop */ }
    controller = null;
  }
  clearTimers();
  try { speaker.stop(); } catch { /* noop */ }
  photo = { status: 'idle', data: null, file: null, name: '', sampleKey: '', previewUrl: '', readAllBusy: false };
  const img = el('photo-img');
  if (img) {
    img.onload = null;
    img.removeAttribute('src');
    img.alt = '待翻译图片预览';
  }
  const drop = el('photo-drop');
  if (drop) {
    drop.dataset.state = 'idle';
    drop.classList.remove('is-dragover');
  }
  const idle = el('drop-idle');
  if (idle) idle.hidden = false;
  const preview = el('drop-preview');
  if (preview) preview.hidden = true;
  setLoading(false);
  showPanel('empty');
  const timings = el('photo-timings');
  if (timings) {
    timings.hidden = true;
    timings.innerHTML = '';
  }
  const sub = el('photo-result-sub');
  if (sub) sub.textContent = '等待上传图片…';
  const overlay = el('ocr-overlay');
  if (overlay) {
    overlay.innerHTML = '';
    delete overlay.dataset.target;
  }
  resetReadAllUI();
  syncLineButtons();
  clearObjectUrl();
}

/* ---------------- 分析流程 ---------------- */
function abortCurrent() {
  if (controller) {
    try { controller.abort(); } catch { /* noop */ }
    controller = null;
  }
}
function clearResultsForLoading() {
  // 关键：切换图片时立刻清掉旧结果/坐标框/朗读按钮，避免旧内容残留
  const linesEl = el('ocr-lines');
  if (linesEl) linesEl.innerHTML = '';
  const overlay = el('ocr-overlay');
  if (overlay) overlay.innerHTML = '';
  const timings = el('photo-timings');
  if (timings) {
    timings.hidden = true;
    timings.innerHTML = '';
  }
  const err = el('photo-error');
  if (err) err.hidden = true;
  const empty = el('photo-empty');
  if (empty) empty.hidden = true;
  const loading = el('photo-loading');
  if (loading) loading.hidden = false;
  const speakAll = el('photo-speak-all');
  if (speakAll) {
    speakAll.disabled = true;
    speakAll.classList.remove('is-playing');
  }
  const label = el('photo-speak-label');
  if (label) label.textContent = '朗读全部';
  const sub = el('photo-result-sub');
  if (sub) sub.textContent = '正在识别与翻译…';
}
async function analyze(file, name, { sampleKey = '' } = {}) {
  const my = ++seq;
  abortCurrent();
  clearTimers();
  photo.status = 'loading';
  photo.data = null;
  photo.file = file;
  photo.name = name || 'image';
  photo.sampleKey = sampleKey || '';
  photo.readAllBusy = false;
  photo.lang = state.myLang;
  try { speaker.stop(); } catch { /* noop */ }
  clearResultsForLoading();
  startStages();
  setLoading(true);
  setActive(-1);
  resetReadAllUI();
  const ctrl = new AbortController();
  controller = ctrl;
  try {
    const fd = new FormData();
    fd.append('image', file, photo.name);
    fd.append('my_lang', state.myLang);
    const resp = await postImageTranslate(fd, { signal: ctrl.signal });
    if (my !== seq) return;
    const data = resp || {};
    const lines = Array.isArray(data.lines) ? data.lines : [];
    if (!lines.length) {
      const err = new Error('这张图片里没有识别到文字，换一张更清晰、文字更大的图片试试。');
      err.code = 'empty_ocr';
      throw err;
    }
    photo.status = 'success';
    photo.data = data;
    clearTimers();
    setLoading(false);
    renderLines(data);
    renderBoxes(data);
    showPanel('lines');
    renderTimings(data);
    const overlay = el('ocr-overlay');
    if (overlay) overlay.dataset.target = overlayTarget(lines);
    const sub = el('photo-result-sub');
    if (sub) {
      const src = SRC_LABEL[data.source_lang] || SRC_LABEL[String(data.source_lang || '')] || '图片文字';
      const tgt = primaryTargetText(lines);
      const total = typeof data.total_ms === 'number' ? ` · 合计 ${fmtSec(data.total_ms)}` : '';
      sub.textContent = `${lines.length} 行 · ${src} → ${tgt || '译文'}${total}`;
    }
    resetReadAllUI();
    syncLineButtons();
    if (my === seq) {
      const src = SRC_LABEL[data.source_lang] || '图片文字';
      announce(`已识别 ${lines.length} 行，${src} 已翻译为 ${primaryTargetText(lines) || '目标语言'}。`);
    }
    // 请求期间「我的收听语言」被改过 → 按新语言重新合成（OCR/翻译走缓存）
    if (photo.lang !== state.myLang) scheduleReanalyze();
  } catch (err) {
    if (my !== seq) return;
    if (err && err.name === 'AbortError') return;
    clearTimers();
    setLoading(false);
    photo.status = 'error';
    showPanel('error');
    const msgEl = el('photo-error-msg');
    let msg;
    if (isOfflineError(err)) {
      msg = '无法连接本地引擎。请在项目目录运行 python app.py（或确认后端已启动），然后点击「重试」。';
      checkHealth({ silent: true });
    } else if (err && err.code === 'empty_ocr') {
      msg = err.message;
    } else if (err && err.status === 413) {
      msg = '图片超过大小限制（12 MB），请压缩或截取后再试。';
    } else {
      msg = errorMessage(err, '识别或翻译失败，请稍后重试；也可以换一张更清晰的图片。');
    }
    if (msgEl) msgEl.textContent = msg;
    toast(isOfflineError(err) ? '本地引擎未连接，无法识别图片。' : '这张图片没能识别成功，请重试或换一张。', { kind: 'error', title: '图片识别失败' });
  } finally {
    if (controller === ctrl) controller = null;
  }
}
function renderTimings(data) {
  const elT = el('photo-timings');
  if (!elT) return;
  const parts = [];
  if (typeof data.ocr_ms === 'number') parts.push(`<span>OCR <span class="pt-strong">${fmtSec(data.ocr_ms)}</span></span>`);
  if (typeof data.translate_ms === 'number') parts.push(`<span>翻译 <span class="pt-strong">${fmtSec(data.translate_ms)}</span></span>`);
  if (typeof data.total_ms === 'number') parts.push(`<span>合计 <span class="pt-strong">${fmtSec(data.total_ms)}</span></span>`);
  if (!parts.length) {
    elT.hidden = true;
    return;
  }
  // 朗读语言 = 后端实际合成所用语言（tts.lang）；关闭/未合成时如实标注
  const off = state.myLang === 'off';
  const actual = data.tts && data.tts.lang ? data.tts.lang : '';
  let langPart;
  if (off || !actual) {
    langPart = `<span class="pt-sep">·</span><span class="pt-lang">朗读 · ${off ? '关闭' : '未合成'}</span>`;
  } else {
    const actualMeta = langMeta(actual);
    langPart = `<span class="pt-sep">·</span><span class="pt-lang"><span class="mini-badge ${actual}">${actualMeta.badge}</span>朗读 · ${langName(actual)}</span>`;
  }
  elT.innerHTML = parts.join('<span class="pt-sep">·</span>') + langPart;
  elT.hidden = false;
}

/* ---------------- 选图 / 示例 / 拖拽 ---------------- */
function pickFile() {
  const input = el('photo-input');
  if (input) {
    input.value = '';
    input.click();
  }
}
function validateImage(file) {
  if (!file) return '没有选择图片。';
  const name = file.name || '';
  const typeOk = file.type && file.type.startsWith('image/');
  const extOk = /\.(png|jpe?g|webp|bmp)$/i.test(name);
  if (!typeOk && !extOk) return '请选择图片文件（PNG / JPG / WebP）。';
  if (file.size > MAX_BYTES) return '图片超过 12 MB，请压缩或截取后再上传。';
  if (file.size === 0) return '图片文件为空，请重新选择。';
  return '';
}
function onFile(file) {
  const err = validateImage(file);
  if (err) {
    toast(err, { kind: 'error', title: '图片不可用' });
    return;
  }
  const name = file.name || 'image.png';
  showPreview(URL.createObjectURL(file), name);
  analyze(file, name);
}
async function loadSample(key) {
  const def = PHOTO_SAMPLES[key];
  if (!def) return;
  const my = ++seq;
  abortCurrent();
  clearTimers();
  clearResultsForLoading();
  setLoading(true);
  applyStage(LOAD_STAGES[0]);
  const sub = el('photo-result-sub');
  if (sub) sub.textContent = '正在载入示例图片…';
  // 先用示例 URL 立即预览，避免等待
  clearObjectUrl();
  photo.previewUrl = def.url;
  const drop = el('photo-drop');
  if (drop) drop.dataset.state = 'preview';
  const idle = el('drop-idle');
  if (idle) idle.hidden = true;
  const prev = el('drop-preview');
  if (prev) prev.hidden = false;
  const img = el('photo-img');
  const fn = el('photo-filename');
  if (fn) fn.textContent = `${def.filename} · 示例：${def.label}`;
  const dims = el('photo-dims');
  if (dims) dims.textContent = '';
  if (img) {
    img.onload = () => {
      if (dims && img.naturalWidth) dims.textContent = `${img.naturalWidth} × ${img.naturalHeight}`;
    };
    img.alt = `示例图片：${def.label}`;
    img.src = def.url;
  }
  photo.name = def.filename;
  photo.sampleKey = key;
  photo.status = 'loading';
  try {
    const res = await fetch(def.url, { cache: 'no-store' });
    if (my !== seq) return;
    if (!res.ok) {
      const e = new Error(`示例图片不可用（HTTP ${res.status}），请确认 samples/ 目录已生成示例图片，或点击「选择图片」上传本地图片。`);
      e.code = 'sample_fetch';
      throw e;
    }
    const blob = await res.blob();
    if (my !== seq) return;
    const file = new File([blob], def.filename, { type: blob.type || 'image/png' });
    await analyze(file, `${def.filename} · 示例：${def.label}`, { sampleKey: key });
  } catch (err) {
    if (my !== seq) return;
    if (err && err.name === 'AbortError') return;
    clearTimers();
    setLoading(false);
    photo.status = 'error';
    showPanel('error');
    const msgEl = el('photo-error-msg');
    if (msgEl) {
      msgEl.textContent = isOfflineError(err)
        ? '无法连接本地引擎。请在项目目录运行 python app.py（或确认后端已启动），然后点击「重试」。'
        : (err && err.message) || '示例图片载入失败，请改用上传图片。';
    }
    toast('示例图片载入失败，可点击「选择图片」上传本地图片。', { kind: 'error', title: '示例不可用' });
    if (isOfflineError(err)) checkHealth({ silent: true });
  }
}
function retryCurrent() {
  if (photo.file) {
    analyze(photo.file, photo.name, { sampleKey: photo.sampleKey });
  } else if (photo.sampleKey) {
    loadSample(photo.sampleKey);
  } else {
    pickFile();
  }
}
function scheduleReanalyze() {
  clearTimeout(reanalyzeTimer);
  // 等当前事件落定后再重跑；OCR/逐行翻译通常命中缓存，主要耗时是重新合成 TTS
  reanalyzeTimer = setTimeout(() => {
    if (photo.status === 'success' && photo.data && photo.lang !== state.myLang) retryCurrent();
  }, 150);
}

/* ---------------- 朗读：逐行 / 全部 ---------------- */
function lineReadPlan(line, i) {
  const myLang = normalizeLang(state.myLang) || 'zh';
  const src = String((line && line.source) || '');
  const tr = (line && line.translations) || {};
  const srcLang = detectTextLang(src);
  const en = tr.en && typeof tr.en.text === 'string' && tr.en.text.trim() ? tr.en.text : '';
  const zh = tr.zh && typeof tr.zh.text === 'string' && tr.zh.text.trim() ? tr.zh.text : '';
  if (myLang === 'en') {
    if (en) return { text: en, lang: 'en' };
    if (srcLang === 'en' && src.trim()) return { text: src, lang: 'en' };
    if (zh) return { text: zh, lang: 'zh' };
    return null;
  }
  if (zh) return { text: zh, lang: myLang === 'yue' ? 'yue' : 'zh' };
  if (srcLang === 'zh' && src.trim()) return { text: src, lang: myLang === 'yue' ? 'yue' : 'zh' };
  if (en) return { text: en, lang: 'en' };
  return null;
}
function lineTextForDisplay(line, i) {
  const plan = lineReadPlan(line, i);
  return plan ? plan.text : '';
}
async function readLine(i) {
  const data = photo.data;
  if (!data || !Array.isArray(data.lines)) return;
  const line = data.lines[i];
  if (!line) return;
  if (state.myLang === 'off') {
    toast('朗读已关闭，可在「实时同传」页开启朗读开关或选择收听语言。', { kind: 'info', duration: 2600 });
    return;
  }
  const id = `photo:line:${i}`;
  if (speaker.currentId === id) {
    speaker.stop();
    return;
  }
  const plan = lineReadPlan(line, i);
  if (!plan) {
    toast('这一行暂时没有可朗读的译文，请先重试翻译。', { kind: 'info', duration: 2400 });
    return;
  }
  const btn = el('ocr-lines') && el('ocr-lines').querySelector(`.ocr-line[data-i="${i}"] [data-action="read-line"]`);
  if (btn) btn.classList.add('is-busy');
  try {
    const voice = voiceFor(plan.lang);
    const { blob } = await postTts({ text: plan.text, lang: plan.lang, voice, rate: rateParamSafe() });
    if (btn) btn.classList.remove('is-busy');
    await speaker.playBlob(blob, { id });
  } catch (err) {
    if (btn) btn.classList.remove('is-busy');
    toast(errorMessage(err, '朗读失败，请稍后重试。'), { kind: 'error', title: '朗读失败' });
    if (isOfflineError(err)) checkHealth({ silent: true });
  }
}
function rateParamSafe() {
  const r = Number(state.rate) || 0;
  return `${r >= 0 ? '+' : ''}${r}%`;
}
async function readAll() {
  if (!photo.data) return;
  if (state.myLang === 'off') {
    toast('朗读已关闭，可在「实时同传」页开启朗读开关或选择收听语言。', { kind: 'info', duration: 2600 });
    return;
  }
  if (speaker.currentId === 'photo:all') {
    speaker.stop();
    return;
  }
  const tts = photo.data.tts;
  if (tts && tts.audio_url) {
    photo.readAllBusy = false;
    resetReadAllUI();
    try {
      // audio_url 可能来自需要访问令牌的 /api/audio/{id}；用 fetch 携带令牌后再播放 Blob。
      const blob = await fetchAudioBlob(tts.audio_url);
      await speaker.playBlob(blob, { id: 'photo:all' });
    } catch (err) {
      toast(errorMessage(err, '朗读全部失败，请稍后重试。'), { kind: 'error', title: '朗读失败' });
      resetReadAllUI();
    }
    return;
  }
  // 后端未返回整段 TTS：退化为逐行顺序合成朗读
  const lines = Array.isArray(photo.data.lines) ? photo.data.lines : [];
  photo.readAllBusy = true;
  resetReadAllUI();
  try {
    for (let i = 0; i < lines.length; i += 1) {
      const plan = lineReadPlan(lines[i], i);
      if (!plan) continue;
      const voice = voiceFor(plan.lang);
      const { blob } = await postTts({ text: plan.text, lang: plan.lang, voice, rate: rateParamSafe() });
      const finished = await speaker.playBlob(blob, { id: `photo:line:${i}` });
      if (!finished) break; // 被用户打断
    }
  } catch (err) {
    toast(errorMessage(err, '朗读失败，请稍后重试。'), { kind: 'error', title: '朗读失败' });
    if (isOfflineError(err)) checkHealth({ silent: true });
  } finally {
    photo.readAllBusy = false;
    resetReadAllUI();
  }
}
async function retryLine(i, target, btn) {
  const data = photo.data;
  if (!data || !Array.isArray(data.lines)) return;
  const line = data.lines[i];
  if (!line) return;
  if (btn) {
    btn.disabled = true;
    btn.textContent = '重试中…';
  }
  try {
    const srcLang = detectTextLang(String(line.source || ''));
    const res = await postTranslate({ text: line.source || '', source: srcLang, targets: [target] });
    const entry = res && res.translations ? res.translations[target] : null;
    if (!entry || typeof entry.text !== 'string' || !entry.text.trim()) throw new Error('翻译服务暂时没有返回结果，请稍后重试。');
    line.translations = { ...(line.translations || {}), [target]: entry };
    renderLines(data);
    renderBoxes(data);
    const overlay = el('ocr-overlay');
    if (overlay) overlay.dataset.target = overlayTarget(data.lines);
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
/* ---------------- 事件绑定 ---------------- */
function wire() {
  if (wired) return;
  wired = true;
  const input = el('photo-input');
  if (input) {
    input.addEventListener('change', () => {
      const f = input.files && input.files[0];
      input.value = '';
      if (f) onFile(f);
    });
  }
  const pick = el('photo-pick-btn');
  if (pick) pick.addEventListener('click', pickFile);
  const change = el('photo-change-btn');
  if (change) change.addEventListener('click', pickFile);
  const resetBtn = el('photo-reset-btn');
  if (resetBtn) {
    resetBtn.addEventListener('click', () => {
      resetToIdle();
      announce('已返回示例列表，请选择一张图片或上传。');
      const idle = el('drop-idle');
      const first = idle && idle.querySelector('.photo-sample');
      if (first) first.focus({ preventScroll: true });
    });
  }
  // 拍照页本地语言切换（粤/普/EN）→ 同步「我的收听语言」
  for (const b of $$('[data-photo-lang]')) {
    b.addEventListener('click', () => {
      const lang = b.dataset.photoLang;
      if (!lang) return;
      if (lang === state.myLang) {
        announce(`朗读语言已是${langName(lang)}`);
        return;
      }
      document.dispatchEvent(new CustomEvent('echoway:set-lang', { detail: { lang } }));
    });
  }
  const errPick = el('photo-error-pick');
  if (errPick) errPick.addEventListener('click', pickFile);
  const retry = el('photo-retry');
  if (retry) retry.addEventListener('click', retryCurrent);
  const emptySample = el('photo-empty-sample');
  if (emptySample) emptySample.addEventListener('click', () => loadSample('menu'));
  for (const b of $$('[data-photo-sample]')) {
    b.addEventListener('click', () => loadSample(b.dataset.photoSample));
  }
  const speakAll = el('photo-speak-all');
  if (speakAll) speakAll.addEventListener('click', readAll);
  // 拖拽
  const drop = el('photo-drop');
  if (drop) {
    let depth = 0;
    drop.addEventListener('dragenter', (e) => {
      if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes('Files')) return;
      e.preventDefault();
      depth += 1;
      drop.classList.add('is-dragover');
    });
    drop.addEventListener('dragover', (e) => {
      if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes('Files')) return;
      e.preventDefault();
      try { e.dataTransfer.dropEffect = 'copy'; } catch { /* noop */ }
      drop.classList.add('is-dragover');
    });
    drop.addEventListener('dragleave', (e) => {
      e.preventDefault();
      depth = Math.max(0, depth - 1);
      if (depth === 0) drop.classList.remove('is-dragover');
    });
    drop.addEventListener('drop', (e) => {
      e.preventDefault();
      depth = 0;
      drop.classList.remove('is-dragover');
      const files = e.dataTransfer && e.dataTransfer.files;
      const f = files && files[0];
      if (f) onFile(f);
    });
  }
  // 防止拖到页面其他位置时浏览器直接打开文件
  window.addEventListener('dragover', (e) => {
    if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) e.preventDefault();
  });
  window.addEventListener('drop', (e) => {
    if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) e.preventDefault();
  });
  // 收听语言/朗读配置变化
  document.addEventListener('echoway:read-config', () => {
    syncLangPill();
    if (photo.status === 'success' && photo.data) {
      renderTimings(photo.data);
      syncLineButtons();
      if (photo.lang !== state.myLang) scheduleReanalyze();
    }
  });
  document.addEventListener('echoway:cleared', () => {
    resetToIdle();
  });
  speaker.subscribe((info) => {
    if (info.id !== lastPlayState.id || info.playing !== lastPlayState.playing || info.paused !== lastPlayState.paused) {
      lastPlayState = { id: info.id, playing: info.playing, paused: info.paused };
      resetReadAllUI();
      syncLineButtons();
    }
  });
}
function onPhotoAnnounce() {
  // 预留：供 app.js 触发（如切换标签时播报）
}

/* ---------------- 初始化 ---------------- */
export function initPhoto() {
  wire();
  syncLangPill();
  resetToIdle();
  return photoApi;
}

export const photoApi = {
  loadSample,
  reset: resetToIdle,
  speakAll: readAll,
  isPlaying: () => speaker.currentId === 'photo:all',
};
