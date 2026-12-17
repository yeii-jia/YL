// EchoWay 前端纯函数单元测试（Node，无浏览器依赖）。
// 通过 data: URL 直接加载 web/js/util.js（ES 模块），只测不触碰 DOM 的函数。
// 运行：node tests/test_web_utils.mjs
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import assert from 'node:assert/strict';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const src = readFileSync(path.join(ROOT, 'web/js/util.js'), 'utf8');
const util = await import('data:text/javascript;base64,' + Buffer.from(src, 'utf8').toString('base64'));
const {
  LANG_META, normalizeLang, langMeta, langName, pad2, fmtSec, clamp,
  escapeHtml, rateParam, rateText, uid,
} = util;

let passed = 0;
const failures = [];
function check(name, fn) {
  try {
    fn();
    passed += 1;
    console.log(`  ✓ ${name}`);
  } catch (err) {
    failures.push({ name, err });
    console.error(`  ✗ ${name}\n    ${err.message}`);
  }
}

console.log('== web/js/util.js 纯函数 ==');

check('normalizeLang 归一粤语/普通话/English', () => {
  assert.equal(normalizeLang('yue'), 'yue');
  assert.equal(normalizeLang('zh-HK'), 'yue');
  assert.equal(normalizeLang('zh_hk_thing'), 'yue');
  assert.equal(normalizeLang('Cantonese'), 'yue');
  assert.equal(normalizeLang('hk'), 'yue');
  assert.equal(normalizeLang('zh-CN'), 'zh');
  assert.equal(normalizeLang('cmn'), 'zh');
  assert.equal(normalizeLang('Mandarin'), 'zh');
  assert.equal(normalizeLang('chinese'), 'zh');
  assert.equal(normalizeLang('en-US'), 'en');
  assert.equal(normalizeLang('English'), 'en');
  assert.equal(normalizeLang(''), '');
  assert.equal(normalizeLang(null), '');
  assert.equal(normalizeLang(undefined), '');
  assert.equal(normalizeLang('ja'), '');
});

check('langName / langMeta 默认回退普通话', () => {
  assert.equal(langName('yue'), '粤语');
  assert.equal(langName('zh'), '普通话');
  assert.equal(langName('en'), 'English');
  assert.equal(langName(''), '未知语言');
  assert.equal(langName('ja'), '未知语言');
  assert.deepEqual(langMeta('en'), { badge: 'EN', name: 'English', tag: 'English' });
  assert.deepEqual(langMeta('unknown'), { badge: '普', name: '普通话', tag: '中文' });
  for (const key of ['yue', 'zh', 'en']) {
    for (const field of ['badge', 'name', 'tag']) {
      assert.ok(LANG_META[key][field], `LANG_META.${key}.${field} 不能为空`);
    }
  }
});

check('pad2', () => {
  assert.equal(pad2(0), '00');
  assert.equal(pad2(7), '07');
  assert.equal(pad2(42), '42');
  assert.equal(pad2(100), '100');
});

check('fmtSec 毫秒 → 秒，缺失/非法 → 破折号', () => {
  assert.equal(fmtSec(0), '0.0s');
  assert.equal(fmtSec(1200), '1.2s');
  assert.equal(fmtSec(1234), '1.2s');
  assert.equal(fmtSec(9999), '10.0s');
  assert.equal(fmtSec(-50), '0.0s');
  assert.equal(fmtSec(null), '—');
  assert.equal(fmtSec(undefined), '—');
  assert.equal(fmtSec(''), '—');
  assert.equal(fmtSec('abc'), '—');
  assert.equal(fmtSec(NaN), '—');
});

check('clamp', () => {
  assert.equal(clamp(5, 0, 10), 5);
  assert.equal(clamp(-1, 0, 10), 0);
  assert.equal(clamp(99, 1, 3), 3);
  assert.equal(clamp(0.5, 0.25, 0.75), 0.5);
});

check('escapeHtml 防注入', () => {
  assert.equal(escapeHtml(`<b>"x"&'y'</b>`), '&lt;b&gt;&quot;x&quot;&amp;&#39;y&#39;&lt;/b&gt;');
  assert.equal(escapeHtml(null), '');
  assert.equal(escapeHtml(undefined), '');
  assert.equal(escapeHtml(0), '0');
  assert.equal(escapeHtml('plain text'), 'plain text');
});

check('rateParam / rateText 限制在 -20%..+20% 且带符号', () => {
  assert.equal(rateParam(0), '+0%');
  assert.equal(rateParam(10), '+10%');
  assert.equal(rateParam(-5), '-5%');
  assert.equal(rateParam(30), '+20%');
  assert.equal(rateParam(-99), '-20%');
  assert.equal(rateParam('7'), '+7%');
  assert.equal(rateParam(null), '+0%');
  assert.equal(rateText(-10), '-10%');
  assert.equal(rateText(25), '+20%');
});

check('uid 带前缀且可区分', () => {
  const a = uid('c');
  const b = uid('c');
  assert.match(a, /^c_[a-z0-9]+$/);
  assert.ok(a.length > 8);
  assert.notEqual(a, b);
  assert.match(uid('m'), /^m_[a-z0-9]+$/);
});

console.log(`\n== 结果：${passed} 通过，${failures.length} 失败 ==`);
if (failures.length) process.exitCode = 1;
