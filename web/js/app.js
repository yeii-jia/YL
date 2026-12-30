/* EchoWay · 应用入口：设置/会话恢复、标签页、无障碍设置、全局快捷键、引擎轮询 */
import { $, $$, announce, isEditableTarget, isInteractiveTarget, overlayOpen } from './util.js';
import {
  state, FONT_STEPS, loadSettings, saveSettings, loadSession, applyAppearance,
} from './store.js';
import {
  bindEngineUI, startHealthPolling, onEngineChange,
} from './engine.js';
import { initLive, api as live } from './live.js';
import { initPhoto } from './photo.js';
import { initPages } from './pages.js';
import { toast } from './ui.js';

const TABS = ['live', 'notes', 'phrases', 'photo', 'settings', 'about'];
const TAB_LABEL = { live: '实时字幕', notes: '课堂笔记', phrases: '常用句', photo: '拍照翻译', settings: '设置', about: '关于' };
const KEY_TAB = { 1: 'live', 2: 'notes', 3: 'phrases', 4: 'photo', 5: 'settings', 6: 'about' };

/* ---------------- 标签页 ---------------- */
function setTab(name, { focus = false, silent = false } = {}) {
  if (!TABS.includes(name)) return;
  state.view = name;
  document.body.dataset.view = name;
  for (const t of $$('.tab[data-tab]')) {
    const on = t.dataset.tab === name;
    t.classList.toggle('is-active', on);
    t.setAttribute('aria-selected', on ? 'true' : 'false');
    t.tabIndex = on ? 0 : -1;
  }
  for (const v of $$('.view[data-view]')) {
    const on = v.dataset.view === name;
    v.classList.toggle('is-active', on);
    v.hidden = !on;
  }
  if (name === 'about') {
    const sc = $('#about-scroll');
    if (sc) sc.scrollTop = 0;
  }
  document.dispatchEvent(new CustomEvent(`echoway:view-${name}`));
  if (!silent) announce(`已切换到${TAB_LABEL[name]}页`);
  if (focus) {
    const tab = document.getElementById(`tab-${name}`);
    if (tab) tab.focus({ preventScroll: true });
  }
}
function bindTabs() {
  const tablist = document.querySelector('.tabs');
  if (!tablist) return;
  tablist.addEventListener('click', (e) => {
    const tab = e.target.closest('.tab[data-tab]');
    if (tab) setTab(tab.dataset.tab);
  });
  tablist.addEventListener('keydown', (e) => {
    const tab = e.target.closest('.tab[data-tab]');
    if (!tab) return;
    const idx = TABS.indexOf(tab.dataset.tab);
    let next = -1;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = (idx + 1) % TABS.length;
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') next = (idx - 1 + TABS.length) % TABS.length;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = TABS.length - 1;
    if (next >= 0) {
      e.preventDefault();
      setTab(TABS[next], { focus: true });
    }
  });
}

/* ---------------- 字号 / 高对比 ---------------- */
function updateA11yUI() {
  const minus = $('#font-minus');
  const plus = $('#font-plus');
  const cur = FONT_STEPS[state.fontStep] ?? 100;
  if (minus) {
    minus.disabled = state.fontStep <= 0;
    minus.setAttribute('aria-label', `缩小字幕字号（当前 ${cur}%）`);
    minus.title = `缩小字幕字号（当前 ${cur}%）`;
  }
  if (plus) {
    plus.disabled = state.fontStep >= FONT_STEPS.length - 1;
    plus.setAttribute('aria-label', `放大字幕字号（当前 ${cur}%）`);
    plus.title = `放大字幕字号（当前 ${cur}%）`;
  }
  const c = $('#contrast-toggle');
  if (c) {
    c.setAttribute('aria-pressed', state.contrast ? 'true' : 'false');
    c.classList.toggle('is-on', state.contrast);
    c.title = state.contrast ? '关闭高对比模式' : '高对比模式';
  }
}
function stepFont(delta) {
  const next = Math.max(0, Math.min(FONT_STEPS.length - 1, state.fontStep + delta));
  if (next === state.fontStep) {
    announce(delta > 0 ? '已经是最大字号' : '已经是最小字号');
    return;
  }
  state.fontStep = next;
  applyAppearance();
  saveSettings();
  updateA11yUI();
  const pct = FONT_STEPS[state.fontStep];
  announce(`字幕字号 ${pct}%`);
  toast(`字幕字号已调整为 ${pct}%`, { kind: 'info', duration: 1400 });
}
function toggleContrast() {
  state.contrast = !state.contrast;
  applyAppearance();
  saveSettings();
  updateA11yUI();
  announce(state.contrast ? '已开启高对比模式' : '已关闭高对比模式');
  toast(state.contrast ? '已开启高对比模式，字幕更清晰。' : '已恢复标准配色。', { kind: 'info', duration: 1800 });
}
function bindA11y() {
  const minus = $('#font-minus');
  if (minus) minus.addEventListener('click', () => stepFont(-1));
  const plus = $('#font-plus');
  if (plus) plus.addEventListener('click', () => stepFont(1));
  const c = $('#contrast-toggle');
  if (c) c.addEventListener('click', toggleContrast);
  const bsBtn = $('#bigscreen-btn');
  if (bsBtn) bsBtn.addEventListener('click', () => live.openBigscreen());
  updateA11yUI();
}

/* ---------------- 全局快捷键 ---------------- */
function onKeyDown(e) {
  const key = e.key;
  // Esc：先关确认弹窗，再退出大屏
  if (key === 'Escape' || key === 'Esc') {
    if (live.isClearModalOpen()) {
      e.preventDefault();
      live.closeClearModal();
      return;
    }
    if (live.isBigscreenOpen()) {
      e.preventDefault();
      live.closeBigscreen();
      return;
    }
    return;
  }
  // 浮层打开时，只响应 Esc（其余交给浮层内控件）
  if (overlayOpen()) return;
  // 输入框 / 文本域 / 下拉 / 可编辑区域聚焦时，不触发单键快捷键
  if (isEditableTarget(e.target)) return;
  if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
  // 空格：按住说话（不抢交互控件 / 自动聆听进行中由 live 层判断）
  if (e.code === 'Space' || key === ' ') {
    if (state.view !== 'live') return;
    if (isInteractiveTarget(e.target)) return;
    e.preventDefault();
    if (e.repeat) return;
    live.spaceDown();
    return;
  }
  if (key === 'm' || key === 'M') {
    e.preventDefault();
    live.toggleSpeak();
    return;
  }
  if (KEY_TAB[key]) {
    e.preventDefault();
    setTab(KEY_TAB[key]);
  }
}
function onKeyUp(e) {
  if (e.code === 'Space' || e.key === ' ') {
    live.spaceUp();
  }
}
function bindKeys() {
  window.addEventListener('keydown', onKeyDown);
  window.addEventListener('keyup', onKeyUp);
  window.addEventListener('blur', () => live.spaceUp());
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) live.spaceUp();
  });
}

/* ---------------- 引擎状态联动 ---------------- */
function bindEngineFeedback() {
  onEngineChange((now, prev) => {
    if (now === 'ready' && prev === 'offline') {
      toast('已连接，可以开始了。', { kind: 'success', title: '已连接', duration: 2600 });
      announce('已连接');
    } else if (now === 'offline' && prev === 'ready') {
      toast('连接中断，正在重新连接…', { kind: 'error', title: '未连接', duration: 3000 });
      announce('连接中断');
    }
  });
}

/* ---------------- 启动 ---------------- */
function boot() {
  try {
    loadSettings();
  } catch { /* noop */ }
  try {
    loadSession();
  } catch { /* noop */ }
  applyAppearance();
  // 引擎与两个视图
  try { bindEngineUI(); } catch (err) { console.error('[EchoWay] 引擎 UI 初始化失败', err); }
  try { initLive(); } catch (err) { console.error('[EchoWay] 实时同传初始化失败', err); }
  try { initPages(); } catch (err) { console.error('[EchoWay] 笔记/常用句/设置初始化失败', err); }
  try { initPhoto(); } catch (err) { console.error('[EchoWay] 拍照翻译初始化失败', err); }
  try { bindTabs(); } catch (err) { console.error('[EchoWay] 标签页初始化失败', err); }
  try { bindA11y(); } catch (err) { console.error('[EchoWay] 无障碍设置初始化失败', err); }
  try { bindKeys(); } catch (err) { console.error('[EchoWay] 快捷键初始化失败', err); }
  try { bindEngineFeedback(); } catch { /* noop */ }
  // 初始视图：实时同传
  setTab('live', { silent: true });
  try { startHealthPolling(); } catch { /* noop */ }
  document.documentElement.dataset.ready = '1';
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot, { once: true });
} else {
  boot();
}
