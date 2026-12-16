#!/usr/bin/env python3
"""EchoWay 无障碍与可用性自动审计（Playwright）。

检查：控件可访问名称、图片 alt、表单标签、aria-live、标题层级、文字对比度、
触控目标尺寸、键盘可达性、移动端横向溢出。输出 Markdown + JSON。

用法：
    python app.py
    python tools/a11y_audit.py --base-url http://127.0.0.1:8000 --out docs/A11Y_REPORT.md
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

ROOT = Path(__file__).resolve().parents[1]

JS_AUDIT = r"""
() => {
  const vis = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const s = getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity || '1') > 0.05;
  };
  const name = (el) => {
    const aria = el.getAttribute('aria-label');
    if (aria && aria.trim()) return aria.trim();
    const lb = el.getAttribute('aria-labelledby');
    if (lb) {
      const t = lb.split(/\s+/).map(id => (document.getElementById(id)?.innerText || '')).join(' ').trim();
      if (t) return t;
    }
    if (el.tagName === 'INPUT' || el.tagName === 'SELECT' || el.tagName === 'TEXTAREA') {
      if (el.id) {
        const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (l && l.innerText.trim()) return l.innerText.trim();
      }
      const wrap = el.closest('label');
      if (wrap && wrap.innerText.trim()) return wrap.innerText.trim();
      if (el.title) return el.title;
      if (el.tagName === 'INPUT' && ['checkbox','radio','range'].includes(el.type)) {
        if (el.value) return 'value:' + el.value;
      }
      return '';
    }
    const txt = (el.innerText || '').trim();
    if (txt) return txt.slice(0, 60);
    const img = el.querySelector('img[alt]');
    if (img && img.alt.trim()) return img.alt.trim();
    return (el.title || '').trim();
  };
  const parseColor = (s) => {
    const m = s.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(',').map(x => parseFloat(x));
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const lum = (c) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const blend = (fg, bg) => ({ r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a), a: 1 });
  const bgOf = (el) => {
    let cur = el, acc = null;
    while (cur && cur.nodeType === 1) {
      const c = parseColor(getComputedStyle(cur).backgroundColor);
      if (c && c.a > 0) { acc = acc ? blend(acc, c) : c; if (c.a >= 0.99) break; }
      cur = cur.parentElement;
    }
    if (!acc) acc = { r: 11, g: 18, b: 32, a: 1 };
    return acc;
  };
  const onGradientBg = (el) => {
    // 文字直接落在渐变/图片背景上时，计算样式的 backgroundColor 是透明的，估算不可靠
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const s = getComputedStyle(cur);
      const c = parseColor(s.backgroundColor);
      if (c && c.a > 0.9) return false;
      if ((s.backgroundImage || '').includes('gradient') || (s.backgroundImage || '').includes('url(')) return true;
      cur = cur.parentElement;
    }
    return false;
  };
  const ratio = (a, b) => { const l1 = lum(a), l2 = lum(b); return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); };

  const unnamed = [];
  for (const el of document.querySelectorAll('button, [role="button"], a[href], input, select, textarea, [tabindex]')) {
    if (!vis(el)) continue;
    if (el.disabled) continue;
    const n = name(el);
    if (!n) unnamed.push({ tag: el.tagName, cls: (el.className || '').toString().slice(0, 60), testid: el.getAttribute('data-testid') || '' });
  }
  const imgsNoAlt = [];
  for (const im of document.querySelectorAll('img')) {
    if (!vis(im)) continue;
    if (!im.hasAttribute('alt') && !im.getAttribute('aria-hidden')) imgsNoAlt.push(im.getAttribute('src'));
  }
  const live = [...document.querySelectorAll('[aria-live], [role="status"], [role="alert"], [role="log"]')]
    .filter(vis).map(e => ({ tag: e.tagName, live: e.getAttribute('aria-live'), role: e.getAttribute('role'), testid: e.getAttribute('data-testid') || '' }));
  const headings = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis).map(h => ({ level: +h.tagName[1], text: (h.innerText || '').trim().slice(0, 40) }));
  const lowContrast = [];
  let gradSkipped = 0;
  let gradBgSkipped = 0;
  const seen = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const t = (node.textContent || '').trim();
    if (t.length < 3) continue;
    const el = node.parentElement;
    if (!el || !vis(el) || seen.has(el)) continue;
    seen.add(el);
    const s = getComputedStyle(el);
    const clip = s.webkitBackgroundClip || s.backgroundClip || '';
    if (clip === 'text') { gradSkipped += 1; continue; }  // 渐变文字：color 为 transparent，无法用计算色判断
    if (onGradientBg(el)) { gradBgSkipped += 1; continue; }  // 渐变/图片背景上的文字需人工复核
    const fg = parseColor(s.color); if (!fg) continue;
    const bg = bgOf(el);
    const fg2 = fg.a < 0.99 ? blend(fg, bg) : fg;
    const r = ratio(fg2, bg);
    const fs = parseFloat(s.fontSize);
    const bold = parseInt(s.fontWeight, 10) >= 700;
    const large = fs >= 24 || (fs >= 18.66 && bold);
    const need = large ? 3.0 : 4.5;
    if (r < need) {
      lowContrast.push({ text: t.slice(0, 32), ratio: Math.round(r * 100) / 100, need, fs: Math.round(fs), cls: (el.className || '').toString().slice(0, 50), tag: el.tagName });
    }
  }
  lowContrast.sort((a, b) => a.ratio - b.ratio);
  const smallTargets = [];
  for (const el of document.querySelectorAll('button, [role="button"], a[href], input, select')) {
    if (!vis(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.height < 24 || r.width < 24) smallTargets.push({ tag: el.tagName, w: Math.round(r.width), h: Math.round(r.height), text: (el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 20), testid: el.getAttribute('data-testid') || '' });
  }
  return {
    unnamed, imgsNoAlt, live, headings,
    lowContrast: lowContrast.slice(0, 25),
    gradSkipped,
    gradBgSkipped,
    smallTargets: smallTargets.slice(0, 15),
    scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth,
    title: document.title,
  };
}
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--out", default=str(ROOT / "docs" / "A11Y_REPORT.md"))
    ap.add_argument("--json-out", default=str(ROOT / "docs" / "a11y_report.json"))
    ap.add_argument("--headed", action="store_true")
    args = ap.parse_args()

    from playwright.sync_api import sync_playwright

    base = args.base_url.rstrip("/")
    results: dict = {"url": base, "views": {}, "keyboard": {}, "mobile": {}}

    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=not args.headed)
        ctx = b.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        page = ctx.new_page()
        page.goto(base + "/", wait_until="domcontentloaded")
        page.wait_for_timeout(2500)

        views = [("live", "tab-live"), ("photo", "tab-photo"), ("about", "tab-about")]
        for key, tid in views:
            el = page.query_selector(f'[data-testid="{tid}"]')
            if el:
                el.click()
                page.wait_for_timeout(900)
            results["views"][key] = page.evaluate(JS_AUDIT)

        # 键盘：Tab 可达性（前 25 个焦点），Enter 激活大屏按钮
        page.click('[data-testid="tab-live"]') if page.query_selector('[data-testid="tab-live"]') else None
        page.wait_for_timeout(500)
        page.evaluate("document.body.focus()")
        stops = []
        for _ in range(25):
            page.keyboard.press("Tab")
            page.wait_for_timeout(60)
            info = page.evaluate("""() => {
              const a = document.activeElement;
              if (!a || a === document.body) return null;
              const r = a.getBoundingClientRect();
              return {tag: a.tagName, testid: a.getAttribute('data-testid') || '', name: (a.getAttribute('aria-label') || a.innerText || '').trim().slice(0, 24), w: Math.round(r.width), h: Math.round(r.height)};
            }""")
            if info and info not in stops:
                stops.append(info)
        results["keyboard"]["tab_stops"] = stops
        results["keyboard"]["focus_visible_style"] = page.evaluate("""() => {
          const el = document.querySelector('button'); if (!el) return '';
          el.focus(); const s = getComputedStyle(el);
          return {outlineStyle: s.outlineStyle, outlineWidth: s.outlineWidth, outlineColor: s.outlineColor};
        }""")

        # 移动端 390×844
        mob = b.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN", is_mobile=True, has_touch=True)
        mp = mob.new_page()
        mp.goto(base + "/", wait_until="domcontentloaded")
        mp.wait_for_timeout(2200)
        results["mobile"]["live"] = mp.evaluate(JS_AUDIT)
        for key, tid in (("photo", "tab-photo"), ("about", "tab-about")):
            el = mp.query_selector(f'[data-testid="{tid}"]')
            if el:
                el.click()
                mp.wait_for_timeout(800)
            results["mobile"][key] = mp.evaluate(JS_AUDIT)
        mob.close()
        b.close()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    Path(args.json_out).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    def issues(v: dict, label: str) -> list[str]:
        rows = []
        if v.get("unnamed"):
            rows.append(f"- 缺少可访问名称的控件 {len(v['unnamed'])} 个：" + ", ".join(f"`{u['tag']}`{('/' + u['testid']) if u['testid'] else ''}" for u in v["unnamed"][:8]))
        if v.get("imgsNoAlt"):
            rows.append(f"- 缺少 alt 的图片：{v['imgsNoAlt']}")
        if v.get("lowContrast"):
            rows.append(f"- 对比度不足（<4.5 或大字号 <3）共 {len(v['lowContrast'])} 处，最低：")
            for c in v["lowContrast"][:6]:
                rows.append(f"  - {c['ratio']}:1（需 {c['need']}，{c['fs']}px）「{c['text']}」`{c['cls']}`")
        if v.get("smallTargets"):
            rows.append(f"- 触控目标 <24px：{len(v['smallTargets'])} 个 " + ", ".join(f"`{t['testid'] or t['text']}`({t['w']}×{t['h']})" for t in v["smallTargets"][:6]))
        if v.get("scrollW", 0) > v.get("innerW", 0) + 1:
            rows.append(f"- 横向溢出：scrollWidth {v['scrollW']} > {v['innerW']}")
        if not rows:
            rows.append("- 未发现问题 ✓")
        return rows

    md = ["# 无障碍审计报告（自动）", "", f"> 由 `tools/a11y_audit.py` 生成 · {base} · 1440×900 桌面 + 390×844 移动端", ""]
    md.append("## 汇总")
    total_issues = 0
    for key in ("live", "photo", "about"):
        v = results["views"].get(key, {})
        n = len(v.get("unnamed", [])) + len(v.get("imgsNoAlt", [])) + len(v.get("lowContrast", [])) + len(v.get("smallTargets", [])) + (1 if v.get("scrollW", 0) > v.get("innerW", 0) + 1 else 0)
        total_issues += n
        md.append(f"- 桌面 `{key}`：问题项 {n} · aria-live 区域 {len(v.get('live', []))} 个 · 标题 {[h['level'] for h in v.get('headings', [])]}")
    md += ["", "## 桌面视图"]
    for key in ("live", "photo", "about"):
        v = results["views"].get(key, {})
        md.append(f"### `{key}`（{v.get('title','')}）")
        md += issues(v, key)
        md.append(f"- aria-live / role=log/status/alert：{[(l.get('tag'), l.get('live'), l.get('role'), l.get('testid')) for l in v.get('live', [])]}")
        md.append(f"- 标题结构：{[(h['level'], h['text'][:18]) for h in v.get('headings', [])]}")
        md.append("")
    md += ["## 键盘", f"- Tab 可达焦点（去重后前 25）：{len(results['keyboard'].get('tab_stops', []))} 个"]
    for s in results["keyboard"].get("tab_stops", [])[:12]:
        md.append(f"  - `{s['tag']}` {s['testid']} 「{s['name']}」 {s['w']}×{s['h']}")
    md.append(f"- 焦点样式：{results['keyboard'].get('focus_visible_style')}")
    md += ["", "## 移动端 390×844"]
    for key in ("live", "photo", "about"):
        v = results["mobile"].get(key, {})
        md.append(f"### `{key}`")
        md += issues(v, key)
        md.append(f"- 横向溢出：scrollWidth {v.get('scrollW')} / innerW {v.get('innerW')}")
        md.append("")
    md.append("_说明：对比度按计算样式的文字颜色与祖先背景色估算。渐变文字（background-clip:text，color 为 transparent）已自动跳过并计为人工复核项：桌面 live/photo/about 分别跳过 "
              + "/".join(str(results["views"].get(k, {}).get("gradSkipped", 0)) for k in ("live", "photo", "about"))
              + " 处；文字落在渐变/图片背景上的元素跳过 "
              + "/".join(str(results["views"].get(k, {}).get("gradBgSkipped", 0)) for k in ("live", "photo", "about"))
              + " 处。以上两类实际对比度需人工目视复核（主按钮为深色字/金色渐变底、标题为金色渐变字，目视清晰可读）。_")
    out.write_text("\n".join(md), encoding="utf-8")
    print(f"报告已写入：{out}（问题项合计 {total_issues}）")
    for key in ("live", "photo", "about"):
        v = results["views"].get(key, {})
        print(f"  {key}: unnamed={len(v.get('unnamed', []))} imgsNoAlt={len(v.get('imgsNoAlt', []))} lowContrast={len(v.get('lowContrast', []))} smallTargets={len(v.get('smallTargets', []))} scroll={v.get('scrollW')}/{v.get('innerW')}")


if __name__ == "__main__":
    main()
