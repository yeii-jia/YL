/* EchoWay · 笔记 / 常用句 / 设置页（真实数据：本机会话记录 + 后端翻译/朗读 API） */
import { $, escapeHtml, fmtClock, fmtDateTime, downloadFile, copyText, pickText, langName, normalizeLang, rateParam } from './util.js';
import { state, saveSession } from './store.js';
import { postTranslate, fetchHealth } from './api.js';
import { toast } from './ui.js';
import { speaker } from './live.js';
import { speakWithFallback, browserFallbackReady } from './speak.js';

const PHRASE_KEY = 'echoway.phrases.v1';
let phrases = [];
try { phrases = JSON.parse(localStorage.getItem(PHRASE_KEY) || '[]').filter(p => p && p.text); } catch { phrases = []; }
const savePhrases = () => { try { localStorage.setItem(PHRASE_KEY, JSON.stringify(phrases)); } catch {} };

function capsChron() { return [...state.captions].reverse(); }
function trOf(cap) {
  const tr = cap.translations || {};
  return [tr.zh && pickText(tr.zh), tr.en && pickText(tr.en)].filter(Boolean).join(' / ');
}

export function renderNotes() {
  const list = $('#notes-list'); if (!list) return;
  const q = ($('#notes-search')?.value || '').trim().toLowerCase();
  const caps = capsChron().filter(c => !q || (c.text + trOf(c)).toLowerCase().includes(q));
  $('#notes-count').textContent = `${state.captions.length} 句 · 保存在这台浏览器`;
  $('#notes-empty').hidden = caps.length > 0;
  list.innerHTML = caps.map(c => `<li class="note-row">
    <span class="note-time">${fmtClock(c.ts)}</span>
    <span class="note-body"><strong>${escapeHtml(c.text)}</strong>${trOf(c) ? `<small>${escapeHtml(trOf(c))}</small>` : ''}</span>
    <button type="button" class="tool-btn" data-note-copy="${c.id}">复制</button>
    <button type="button" class="tool-btn tool-btn-danger" data-note-del="${c.id}">删除</button></li>`).join('');
}
function exportNotesAs(fmt) {
  const caps = capsChron();
  if (!caps.length) { toast('还没有字幕记录，先去实时字幕说一句。', { kind: 'info' }); return; }
  let body, name, mime = 'text/plain;charset=utf-8';
  if (fmt === 'srt') {
    body = caps.map((c, i) => {
      const s = i * 4, f = t => `00:${String(Math.floor(t/60)).padStart(2,'0')}:${String(t%60).padStart(2,'0')},000`;
      return `${i+1}\n${f(s)} --> ${f(s+4)}\n${c.text}${trOf(c) ? '\n' + trOf(c) : ''}\n`;
    }).join('\n'); name = 'echoway-captions.srt';
  } else if (fmt === 'txt') {
    body = caps.map(c => `[${fmtClock(c.ts)}] ${c.text}${trOf(c) ? '\n  ' + trOf(c) : ''}`).join('\n');
    name = 'echoway-captions.txt';
  } else {
    body = `# 一路同声 EchoWay · 课堂笔记\n\n- 导出：${fmtDateTime(Date.now())}\n- 共 ${caps.length} 句\n\n` +
      caps.map((c, i) => `## ${i+1} · ${fmtClock(c.ts)} · ${langName(normalizeLang(c.lang) || 'zh')}\n\n> ${c.text}\n${trOf(c) ? `\n> ${trOf(c)}\n` : ''}`).join('\n');
    name = 'echoway-notes.md'; mime = 'text/markdown;charset=utf-8';
  }
  downloadFile(name, body, mime);
  toast(`已导出 ${caps.length} 句到 ${name}。`, { kind: 'success' });
}

function renderPhrases() {
  const list = $('#phrases-list'); if (!list) return;
  $('#phrases-empty').hidden = phrases.length > 0;
  list.innerHTML = phrases.map((p, i) => `<li class="note-row">
    <span class="note-body"><strong>${escapeHtml(p.text)}</strong>${p.translated ? `<small>${escapeHtml(p.translated)}</small>` : ''}</span>
    <button type="button" class="tool-btn" data-phrase-speak="${i}">朗读</button>
    <button type="button" class="tool-btn" data-phrase-tr="${i}">翻译</button>
    <button type="button" class="tool-btn tool-btn-danger" data-phrase-del="${i}">删除</button></li>`).join('');
}
async function speak(text, lang, index) {
  const id = `phrase:${index}`;
  if (speaker.currentId === id) { speaker.stop(); return; }
  try {
    await speakWithFallback(speaker, { text, lang, rate: rateParam(state.rate), id });
  } catch (e) { toast(e.message || '朗读失败，字幕不受影响。', { kind: 'error', title: '朗读不可用' }); }
}

export async function renderSettings() {
  const box = $('#engine-detail'); if (!box) return;
  try {
    const h = await fetchHealth();
    const row = (k, v) => `<div class="set-row"><span>${k}</span><strong>${escapeHtml(String(v))}</strong></div>`;
    const yn = b => b ? '可用' : '待确认';
    // 朗读：服务端可用，或这台设备能自己朗读，都算可用
    const browserReady = h.tts?.verified ? true : (await browserFallbackReady(state.myLang)).ok;
    box.innerHTML =
      row('实时字幕', h.asr?.ready ? '可用' : '准备中') +
      row('拍照翻译', h.ocr?.ready ? '可用' : '准备中') +
      row('翻译', yn(h.translate?.verified)) +
      row('朗读', yn(h.tts?.verified || browserReady));
  } catch { box.innerHTML = '<p class="panel-sub">暂时无法连接，稍后点「重新检测」。</p>'; }
}

export function initPages() {
  $('#notes-search')?.addEventListener('input', renderNotes);
  document.querySelectorAll('[data-export]').forEach(b => b.addEventListener('click', () => exportNotesAs(b.dataset.export)));
  $('#notes-list')?.addEventListener('click', async e => {
    const cp = e.target.closest('[data-note-copy]'), del = e.target.closest('[data-note-del]');
    if (cp) { const c = state.captions.find(x => x.id === cp.dataset.noteCopy); if (c) { await copyText(c.text + (trOf(c) ? '\n' + trOf(c) : '')); toast('已复制。', { kind: 'success' }); } }
    if (del) { state.captions = state.captions.filter(x => x.id !== del.dataset.noteDel); saveSession(); renderNotes(); document.dispatchEvent(new CustomEvent('echoway:captions-changed')); }
  });
  $('#phrase-add')?.addEventListener('click', () => {
    const inp = $('#phrase-input'); const text = inp.value.trim(); if (!text) return;
    phrases.unshift({ text, lang: state.myLang, ts: Date.now() }); savePhrases(); inp.value = ''; renderPhrases();
  });
  $('#phrases-list')?.addEventListener('click', async e => {
    const sp = e.target.closest('[data-phrase-speak]'), tr = e.target.closest('[data-phrase-tr]'), del = e.target.closest('[data-phrase-del]');
    if (del) { phrases.splice(+del.dataset.phraseDel, 1); savePhrases(); renderPhrases(); }
    if (sp) { const p = phrases[+sp.dataset.phraseSpeak]; if (p) speak(p.translated || p.text, p.translated ? (state.myLang === 'en' ? 'en' : 'zh') : (p.lang || 'zh'), +sp.dataset.phraseSpeak); }
    if (tr) {
      const p = phrases[+tr.dataset.phraseTr]; if (!p) return;
      try {
        const target = state.myLang === 'en' ? 'en' : 'zh';
        const r = await postTranslate({ text: p.text, source: 'auto', targets: [target] });
        const out = r.translations?.[target]?.text || '';
        p.translated = out && out !== p.text ? out : '';
        savePhrases(); renderPhrases();
        if (!out) toast('翻译服务暂不可用，原文保留。', { kind: 'error' });
        else if (!p.translated) toast('已是你的收听语言，无需翻译。', { kind: 'info' });
      } catch (err) { toast(err.message || '翻译失败。', { kind: 'error', title: '翻译不可用' }); }
    }
  });
  $('#settings-recheck')?.addEventListener('click', renderSettings);
  document.addEventListener('echoway:view-notes', renderNotes);
  document.addEventListener('echoway:view-phrases', renderPhrases);
  document.addEventListener('echoway:view-settings', renderSettings);
}
