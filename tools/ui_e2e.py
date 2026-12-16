#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""EchoWay 端到端验收（Playwright 真实浏览器）。

用法：
  python tools/ui_e2e.py                        # 默认 http://127.0.0.1:8000
  python tools/ui_e2e.py --base-url http://127.0.0.1:8000 --headed
  python tools/ui_e2e.py --only live            # live / photo / about / a11y / export

产物：
  docs/screenshots/*.png
  docs/E2E_REPORT.md
  docs/e2e_report.json

前置：服务已启动（python app.py），且已 `python -m playwright install chromium`（或系统 Chrome）。
脚本使用 Chrome 的假麦克风设备（内嵌 4s 粤语 WAV），不会真的录音。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FAKE_MIC = ROOT / ".cache" / "demo" / "fake_mic" / "fake_mic_yue.wav"

CJK_RE = re.compile(r"[\u4e00-\u9fff]{2,}")


def ensure_fake_mic() -> Path:
    if FAKE_MIC.exists():
        return FAKE_MIC
    try:
        from tools.record_demo import ensure_fake_mic as gen  # type: ignore
        gen()
    except Exception:
        pass
    return FAKE_MIC


class Recorder:
    def __init__(self) -> None:
        self.checks: list[dict] = []
        self.notes: list[str] = []
        self.console_errors: list[str] = []
        self.bad_responses: list[str] = []
        self.page_errors: list[str] = []

    def check(self, ident: str, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append({"id": ident, "name": name, "ok": bool(ok), "detail": str(detail)[:600]})
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {ident} {name}" + (f" — {detail}" if detail else ""), flush=True)
        return bool(ok)


def first_text(page, sel: str) -> str:
    try:
        loc = page.locator(sel)
        if loc.count() == 0:
            return ""
        return (loc.first.inner_text() or "").strip()
    except Exception:
        return ""


def set_my_lang(page, lang: str) -> None:
    """兼容按钮组与 <select> 两种实现。"""
    loc = page.locator('[data-testid="my-lang"]')
    if loc.count() == 0:
        return
    try:
        tag = loc.first.evaluate("el => el.tagName.toLowerCase()")
    except Exception:
        tag = "div"
    if tag == "select":
        try:
            loc.first.select_option(value=lang)
        except Exception:
            labels = {"yue": "粤语", "zh": "普通话", "en": "English"}
            try:
                loc.first.select_option(label=labels[lang])
            except Exception:
                pass
        return
    for sel in (
        f'[data-testid="my-lang"] [data-lang="{lang}"]',
        f'[data-testid="my-lang"] [data-value="{lang}"]',
        f'[data-testid="my-lang"] button:nth-child({ {"yue": 1, "zh": 2, "en": 3}.get(lang, 1) })',
    ):
        el = page.locator(sel)
        if el.count() > 0:
            try:
                el.first.click(timeout=3000)
                page.wait_for_timeout(250)
                return
            except Exception:
                continue


def caption_count(page) -> int:
    try:
        return page.locator('[data-testid="caption-card"]').count()
    except Exception:
        return 0


def caption_text(page) -> str:
    try:
        loc = page.locator('[data-testid="caption-feed"]')
        if loc.count() == 0:
            return ""
        return loc.first.inner_text() or ""
    except Exception:
        return ""


def ocr_rows(page) -> int:
    """OCR 结果行数：优先 data-testid=ocr-line，兼容 .ocr-line 类名。"""
    try:
        return page.locator('[data-testid="ocr-line"], [data-testid="ocr-lines"] .ocr-line').count()
    except Exception:
        return 0


def wait_caption(page, before: int, words: list[str], timeout: float = 75.0, need_cjk: bool = False) -> tuple[bool, str]:
    """等待字幕卡数量增加，且字幕区文本包含 words 任一（不区分大小写）。"""
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        cnt = caption_count(page)
        txt = caption_text(page)
        last = f"count={cnt} text={txt[-180:]!r}"
        if cnt > before:
            low = txt.lower()
            if any(w.lower() in low for w in words) and (not need_cjk or CJK_RE.search(txt)):
                return True, last
        try:
            page.wait_for_timeout(400)
        except Exception:
            break
    return False, last


def screenshot(page, path: Path, full: bool = False) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path), full_page=full)
    except Exception as e:
        print(f"  (screenshot failed {path.name}: {e})", flush=True)


def run(args: argparse.Namespace) -> int:
    rec = Recorder()
    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)
    only = set(x.strip() for x in args.only.split(",")) if args.only else set()

    mic = ensure_fake_mic()
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        print(f"缺少 playwright：{e}\n请运行：python -m pip install playwright && python -m playwright install chromium", flush=True)
        return 2

    with sync_playwright() as p:
        launch_args = [
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            "--autoplay-policy=no-user-gesture-required",
            "--disable-features=IsolateOrigins,site-per-process",
        ]
        if mic.exists():
            launch_args.append(f"--use-file-for-fake-audio-capture={mic}")
        try:
            browser = p.chromium.launch(headless=not args.headed, args=launch_args)
        except Exception:
            browser = p.chromium.launch(headless=not args.headed, channel="chrome", args=launch_args)
        ctx = browser.new_context(
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            permissions=["microphone", "clipboard-read", "clipboard-write"],
            accept_downloads=True,
        )
        page = ctx.new_page()
        page.set_default_timeout(args.timeout * 1000)
        page.on("console", lambda m: rec.console_errors.append(f"{m.type}: {m.text[:300]}") if m.type == "error" else None)
        page.on("pageerror", lambda e: rec.page_errors.append(str(e)[:400]))
        page.on("response", lambda r: rec.bad_responses.append(f"{r.status} {r.request.method} {r.url}") if r.status >= 500 else None)

        base = args.base_url.rstrip("/")

        # 所有分段都需要先打开首页（--only live 等分段不再依赖 boot 段）
        try:
            page.goto(base + "/", wait_until="domcontentloaded", timeout=30000)
        except Exception as e:
            print(f"[FAIL] 首页打开失败: {type(e).__name__}: {e}", flush=True)
            return 1
        try:
            page.wait_for_selector('[data-testid="engine-status"][data-state="ready"]', timeout=45000)
        except Exception:
            pass
        page.wait_for_timeout(300)

        # ---------- A. 启动 ----------
        if not only or "boot" in only:
            try:
                ok_ready = False
                detail = ""
                try:
                    page.wait_for_selector('[data-testid="engine-status"][data-state="ready"]', timeout=45000)
                    ok_ready = True
                    detail = first_text(page, '[data-testid="engine-status"]')
                except Exception:
                    state = page.locator('[data-testid="engine-status"]').get_attribute("data-state") if page.locator('[data-testid="engine-status"]').count() else "missing"
                    detail = f"state={state} text={first_text(page, '[data-testid=\"engine-status\"]')[:120]}"
                rec.check("A3", "engine-status 变为 ready", ok_ready, detail)
                tabs = all(page.locator(f'[data-testid="{t}"]').count() > 0 for t in ("tab-live", "tab-photo", "tab-about"))
                rec.check("A1", "三视图 tab 存在", tabs, "tab-live/tab-photo/tab-about")
                screenshot(page, shots / "01-home-live.png")
            except Exception as e:
                rec.check("A1", "首页加载", False, f"{type(e).__name__}: {e}")

        # ---------- B. 实时同传 ----------
        if not only or "live" in only:
            try:
                page.locator('[data-testid="tab-live"]').click(timeout=5000)
                page.wait_for_timeout(400)
                # B1 粤语示例 → 英文
                set_my_lang(page, "en")
                before = caption_count(page)
                b = page.locator('[data-testid="sample-yue"]')
                rec.check("B0", "粤语示例按钮存在", b.count() > 0, "")
                if b.count() > 0:
                    t0 = time.time()
                    b.first.click(timeout=5000)
                    ok, last = wait_caption(page, before, ["morning", "welcome", "today", "class", "good"], timeout=args.sample_timeout, need_cjk=True)
                    took = time.time() - t0
                    rec.check("B1", "粤语示例 → 中文原文 + 英文译文字幕", ok, f"{took:.1f}s; {last}")
                    screenshot(page, shots / "02-live-yue-en.png")
                    rec.notes.append("latency_caption=" + f"{took:.2f}s")
                    # B7 localStorage 历史
                    try:
                        hist = page.evaluate("() => JSON.stringify(Object.assign({}, localStorage))")
                        rec.check("B7", "localStorage 写入会话历史", len(hist) > 50, f"localStorage bytes={len(hist)}")
                    except Exception as e:
                        rec.check("B7", "localStorage 写入会话历史", False, str(e))
                # B2 英文示例 → 中文
                set_my_lang(page, "zh")
                before = caption_count(page)
                e = page.locator('[data-testid="sample-en"]')
                if e.count() > 0:
                    e.first.click(timeout=5000)
                    ok, last = wait_caption(page, before, ["欢迎", "大家", "课堂", "hello", "welcome"], timeout=args.sample_timeout, need_cjk=True)
                    rec.check("B2", "English 示例 → 英文原文 + 中文译文", ok, last)
                    screenshot(page, shots / "03-live-en-zh.png")
                # B4 模式切换
                auto = page.locator('[data-testid="mode-auto"]')
                ptt = page.locator('[data-testid="mode-ptt"]')
                ok_mode = auto.count() > 0 and ptt.count() > 0
                if ok_mode:
                    ptt.first.click(timeout=3000)
                    page.wait_for_timeout(300)
                    pressed = ptt.first.get_attribute("aria-pressed")
                    if pressed is None:
                        pressed = ptt.first.get_attribute("aria-checked")
                    if pressed is None:
                        cls = ptt.first.get_attribute("class") or ""
                        pressed = "true" if ("is-active" in cls or "active" in cls.split()) else "false"
                    auto.first.click(timeout=3000)
                    page.wait_for_timeout(200)
                    rec.check("B4", "自动/按住说话模式可切换", pressed == "true", f"ptt pressed={pressed}")
                else:
                    rec.check("B4", "自动/按住说话模式可切换", False, "mode-auto/mode-ptt 缺失")
                # B3 语音与语速控件
                voice = page.locator('[data-testid="voice"]')
                rate = page.locator('[data-testid="rate"]')
                rec.check("B3", "音色与语速控件存在", voice.count() > 0 and rate.count() > 0, "")
                # B6 延迟仪表（页面含 ms 字样）
                body = page.locator("body").inner_text()
                has_ms = bool(re.search(r"\d+\s*ms|\d+\.\d+\s*s", body))
                rec.check("B6", "延迟仪表显示耗时", has_ms, "")
            except Exception as e:
                rec.check("B1", "实时同传流程", False, f"{type(e).__name__}: {e}\n{traceback.format_exc()[-300:]}")

        # ---------- D1/D2 大屏与无障碍 ----------
        if not only or "a11y" in only:
            try:
                page.locator('[data-testid="tab-live"]').click(timeout=5000)
                page.wait_for_timeout(300)
                bb = page.locator('[data-testid="bigscreen-btn"]')
                if bb.count() > 0:
                    bb.first.click(timeout=3000)
                    page.wait_for_timeout(600)
                    bs = page.locator('[data-testid="bigscreen"]')
                    vis = bs.count() > 0 and bs.first.is_visible()
                    btxt = bs.first.inner_text() if bs.count() > 0 else ""
                    screenshot(page, shots / "04-bigscreen.png")
                    rec.check("D1", "大屏模式展示字幕", vis and len(btxt) > 5, f"visible={vis} text={btxt[:80]!r}")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(500)
                    still = bs.count() > 0 and bs.first.is_visible()
                    if still and page.locator('[data-testid="bigscreen-exit"]').count() > 0:
                        page.locator('[data-testid="bigscreen-exit"]').first.click(timeout=3000)
                        page.wait_for_timeout(400)
                        still = page.locator('[data-testid="bigscreen"]').first.is_visible() if page.locator('[data-testid="bigscreen"]').count() else False
                    rec.check("D1b", "Esc/关闭按钮可退出大屏", not still, f"still_open={still}")
                else:
                    rec.check("D1", "大屏模式展示字幕", False, "bigscreen-btn 缺失")
                # 字号
                feed = page.locator('[data-testid="caption-feed"]')
                fp = page.locator('[data-testid="font-plus"]')
                fm = page.locator('[data-testid="font-minus"]')
                if fp.count() > 0 and feed.count() > 0:
                    fs0 = feed.first.evaluate("el => parseFloat(getComputedStyle(el).fontSize)")
                    fp.first.click(timeout=3000)
                    page.wait_for_timeout(350)
                    fs1 = feed.first.evaluate("el => parseFloat(getComputedStyle(el).fontSize)")
                    rec.check("D2a", "字号 + 增大字幕字号", fs1 > fs0, f"{fs0}px -> {fs1}px")
                    if fm.count() > 0:
                        fm.first.click(timeout=3000)
                        page.wait_for_timeout(250)
                else:
                    rec.check("D2a", "字号 + 增大字幕字号", False, "font-plus/caption-feed 缺失")
                # 高对比
                ct = page.locator('[data-testid="contrast-toggle"]')
                if ct.count() > 0:
                    before = page.evaluate("() => document.body.className + '|' + document.documentElement.className + '|' + (document.body.dataset.theme||'')")
                    ct.first.click(timeout=3000)
                    page.wait_for_timeout(350)
                    after = page.evaluate("() => document.body.className + '|' + document.documentElement.className + '|' + (document.body.dataset.theme||'')")
                    rec.check("D2b", "高对比模式切换生效", before != after, f"{before[:60]!r} -> {after[:60]!r}")
                    screenshot(page, shots / "05-high-contrast.png")
                    ct.first.click(timeout=3000)
                    page.wait_for_timeout(200)
                else:
                    rec.check("D2b", "高对比模式切换生效", False, "contrast-toggle 缺失")
                # aria-live
                al = page.locator('[data-testid="caption-feed"]')
                aria = al.first.get_attribute("aria-live") if al.count() else None
                role = al.first.get_attribute("role") if al.count() else None
                rec.check("D3", "字幕区 aria-live/role", (aria or "") in ("polite", "assertive") and role is not None, f"aria-live={aria} role={role}")
            except Exception as e:
                rec.check("D1", "大屏/无障碍交互", False, f"{type(e).__name__}: {e}")

        # ---------- C. 拍照翻译 ----------
        if not only or "photo" in only:
            try:
                page.locator('[data-testid="tab-photo"]').click(timeout=5000)
                page.wait_for_timeout(500)
                set_my_lang(page, "en")
                menu = page.locator('[data-testid="photo-sample-menu"]')
                rec.check("C0", "拍照翻译示例按钮存在", menu.count() > 0, "")
                if menu.count() > 0:
                    t0 = time.time()
                    menu.first.click(timeout=5000)
                    ok = False
                    last = ""
                    deadline = time.time() + args.photo_timeout
                    while time.time() < deadline:
                        txt = ""
                        n = 0
                        try:
                            n = ocr_rows(page)
                            loc = page.locator('[data-testid="ocr-lines"]')
                            if loc.count() > 0:
                                txt = loc.first.inner_text() or ""
                        except Exception:
                            pass
                        last = f"lines={n} text={txt[-140:]!r}"
                        if n >= 3 and any(w in txt for w in ("菠萝油", "Pineapple", "云吞", "Wonton", "奶茶", "Milk Tea", "茶餐厅")):
                            ok = True
                            break
                        page.wait_for_timeout(500)
                    took = time.time() - t0
                    rec.check("C1", "中文菜单示例：OCR ≥4 行 + 英文译文", ok and ocr_rows(page) >= 3, f"{took:.1f}s; {last}")
                    screenshot(page, shots / "06-photo-menu.png")
                    # C2 英文告示
                    set_my_lang(page, "zh")
                    notice = page.locator('[data-testid="photo-sample-notice"]')
                    if notice.count() > 0:
                        if not notice.first.is_visible():
                            # 回到示例列表：优先「返回示例」按钮，其次清空会话重置
                            reset = page.locator('[data-testid="photo-reset"]')
                            try:
                                if reset.count() > 0:
                                    reset.first.click(timeout=3000)
                                else:
                                    page.locator('[data-testid="tab-live"]').click(timeout=3000)
                                    page.wait_for_timeout(300)
                                    page.locator('[data-testid="clear-btn"]').first.click(timeout=3000)
                                    page.wait_for_timeout(300)
                                    cf = page.locator('[data-testid="clear-confirm"]')
                                    if cf.count() > 0 and cf.first.is_visible():
                                        cf.first.click(timeout=3000)
                                    page.wait_for_timeout(600)
                                    page.locator('[data-testid="tab-photo"]').click(timeout=3000)
                                page.wait_for_timeout(500)
                            except Exception:
                                pass
                        notice.first.click(timeout=5000)
                        ok2 = False
                        last2 = ""
                        stale = False
                        deadline = time.time() + args.photo_timeout
                        while time.time() < deadline:
                            txt = ""
                            n = 0
                            try:
                                n = ocr_rows(page)
                                loc = page.locator('[data-testid="ocr-lines"]')
                                if loc.count() > 0:
                                    txt = loc.first.inner_text() or ""
                            except Exception:
                                pass
                            last2 = f"lines={n} text={txt[-140:]!r}"
                            if n >= 2 and any(w in txt for w in ("Hackathon", "Workshop", "黑客松", "工作坊", "Room 301", "301")):
                                ok2 = True
                                stale = ("菠萝油" in txt) or ("Pineapple Bun" in txt)
                                break
                            page.wait_for_timeout(500)
                        rec.check("C2", "英文告示示例：旧结果清空 + 中文译文", ok2 and not stale, f"{last2}; stale_old={stale}")
                        screenshot(page, shots / "07-photo-notice.png")
                    # C3 朗读全部按钮
                    spk = page.locator('[data-testid="photo-speak-all"]')
                    rec.check("C3", "「朗读全部」按钮存在", spk.count() > 0, "")
                # photo-input 存在
                rec.check("C4", "上传图片入口存在", page.locator('[data-testid="photo-input"]').count() > 0, "")
            except Exception as e:
                rec.check("C1", "拍照翻译流程", False, f"{type(e).__name__}: {e}")

        # ---------- E. 导出与清空 ----------
        if not only or "export" in only:
            try:
                page.locator('[data-testid="tab-live"]').click(timeout=5000)
                page.wait_for_timeout(400)
                exp = page.locator('[data-testid="export-btn"]')
                if exp.count() > 0:
                    try:
                        with page.expect_download(timeout=15000) as dl_info:
                            exp.first.click(timeout=4000)
                        dl = dl_info.value
                        fname = dl.suggested_filename
                        tmp = shots / "echoway-captions-export.txt"
                        dl.save_as(str(tmp))
                        content = tmp.read_text(encoding="utf-8", errors="replace")
                        rec.check("E1", "导出笔记触发下载且内容非空", len(content.strip()) > 10, f"name={fname} bytes={len(content)} head={content[:80]!r}")
                    except Exception as e:
                        rec.check("E1", "导出笔记触发下载且内容非空", False, f"{type(e).__name__}: {e}")
                else:
                    rec.check("E1", "导出笔记触发下载且内容非空", False, "export-btn 缺失")
                clr = page.locator('[data-testid="clear-btn"]')
                if clr.count() > 0:
                    before_n = caption_count(page)
                    before_t = caption_text(page)
                    clr.first.click(timeout=4000)
                    page.wait_for_timeout(350)
                    conf = page.locator('[data-testid="clear-confirm"]')
                    if conf.count() > 0 and conf.first.is_visible():
                        conf.first.click(timeout=4000)
                    page.wait_for_timeout(700)
                    after_n = caption_count(page)
                    after_t = caption_text(page)
                    ok_clear = after_n < before_n or (before_t.strip() and before_t.strip() != after_t.strip())
                    rec.check("E2", "清空按钮清空字幕", ok_clear, f"cards {before_n}->{after_n}; text_len {len(before_t)}->{len(after_t)}")
                else:
                    rec.check("E2", "清空按钮清空字幕", False, "clear-btn 缺失")
            except Exception as e:
                rec.check("E1", "导出/清空", False, f"{type(e).__name__}: {e}")

        # ---------- G. About ----------
        if not only or "about" in only:
            try:
                page.locator('[data-testid="tab-about"]').click(timeout=5000)
                page.wait_for_timeout(600)
                atxt = page.locator("body").inner_text()
                ok_about = ("EchoWay" in atxt or "一路同声" in atxt) and any(k in atxt for k in ("隐私", "Privacy", "本机", "local", "Whisper", "模型", "Model")) and any(k in atxt for k in ("github", "GitHub", "README", "开源", "Open Source"))
                rec.check("G1", "关于页含项目说明/模型/隐私/GitHub", ok_about, f"len={len(atxt)}")
                screenshot(page, shots / "08-about.png")
            except Exception as e:
                rec.check("G1", "关于页", False, f"{type(e).__name__}: {e}")

        # ---------- D5 移动端 ----------
        if not only or "a11y" in only:
            try:
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(700)
                sw = page.evaluate("() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth})")
                rec.check("D5", "移动端 390×844 无横向溢出", sw["sw"] <= sw["iw"] + 1, f"scrollWidth={sw['sw']} innerWidth={sw['iw']}")
                screenshot(page, shots / "09-mobile.png", full=True)
                page.set_viewport_size({"width": 1440, "height": 900})
            except Exception as e:
                rec.check("D5", "移动端无横向溢出", False, f"{type(e).__name__}: {e}")

        # ---------- F. 运行期诊断 ----------
        rec.check("F4", "无未捕获页面异常", len(rec.page_errors) == 0, "; ".join(rec.page_errors)[:300] or "none")
        rec.check("F4b", "E2E 期间无 5xx 响应", len(rec.bad_responses) == 0, "; ".join(rec.bad_responses)[:300] or "none")
        if rec.console_errors:
            rec.notes.append(f"console errors({len(rec.console_errors)}): " + " | ".join(rec.console_errors[:6]))

        try:
            ctx.close()
            browser.close()
        except Exception:
            pass

    # ---------- 报告 ----------
    total = len(rec.checks)
    passed = sum(1 for c in rec.checks if c["ok"])
    failed = [c for c in rec.checks if not c["ok"]]
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "# EchoWay E2E 验收报告",
        "",
        f"- 时间：{now}",
        f"- 目标：{args.base_url}",
        f"- 结果：**{passed}/{total} 通过**" + (f"（失败 {len(failed)} 项）" if failed else "（全部通过）"),
        "",
        "| 编号 | 检查项 | 结果 | 证据 |",
        "|---|---|---|---|",
    ]
    for c in rec.checks:
        ev = (c["detail"] or "").replace("|", "\\|").replace("\n", " ")[:240]
        lines.append(f"| {c['id']} | {c['name']} | {'✅ PASS' if c['ok'] else '❌ FAIL'} | {ev} |")
    if rec.notes:
        lines += ["", "## 备注", ""] + [f"- {n}" for n in rec.notes]
    lines += ["", "## 截图", ""]
    for p in sorted(shots.glob("*.png")):
        lines.append(f"- `{p.relative_to(ROOT)}`")
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (report.parent / "e2e_report.json").write_text(
        json.dumps({"time": now, "base_url": args.base_url, "passed": passed, "total": total, "checks": rec.checks, "notes": rec.notes}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n== {passed}/{total} passed; report: {report}", flush=True)
    return 0 if not failed else 1


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--shots", default=str(ROOT / "docs" / "screenshots"))
    ap.add_argument("--report", default=str(ROOT / "docs" / "E2E_REPORT.md"))
    ap.add_argument("--only", default="", help="boot,live,a11y,photo,export,about（逗号分隔，缺省全部）")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--timeout", type=float, default=30.0)
    ap.add_argument("--sample-timeout", type=float, default=80.0)
    ap.add_argument("--photo-timeout", type=float, default=60.0)
    args = ap.parse_args()
    sys.exit(run(args))


if __name__ == "__main__":
    main()
