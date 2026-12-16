#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""EchoWay 降级路径探针（F1 后端离线 / F3 麦克风权限被拒绝）。

只读、可重复：用 Playwright 在真实浏览器里拦截网络或拒绝麦克风权限，
验证页面不白屏、给出可读中文提示与替代路径，并写出 docs/DEGRADED_PROBES.md。

用法：
  python tools/state_probes.py --base-url http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "docs" / "screenshots"
REPORT = ROOT / "docs" / "DEGRADED_PROBES.md"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = ap.parse_args()
    base = args.base_url.rstrip("/")
    from playwright.sync_api import sync_playwright

    rows: list[tuple[str, bool, str]] = []
    details: list[str] = []
    SHOTS.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        # ---------- F1: 后端离线 ----------
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        page = ctx.new_page()
        page_errors: list[str] = []
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.route("**/api/**", lambda route: route.abort())
        page.goto(base + "/", wait_until="domcontentloaded")
        page.wait_for_selector('[data-testid="engine-status"][data-state="offline"]', timeout=15000)
        banner = page.locator("#offline-banner")
        banner.wait_for(state="visible", timeout=5000)
        banner_text = " ".join(banner.inner_text().split())
        pill = " ".join(page.locator('[data-testid="engine-status"]').inner_text().split())
        tabs_visible = page.locator('[data-testid="tab-live"]').is_visible()
        page.screenshot(path=str(SHOTS / "10-offline-state.png"))
        # 离线时点示例入口：应出现可读错误 + 重试/关闭，而不是白屏或未捕获异常
        page.locator('[data-testid="sample-yue"]').click()
        err = page.locator('#feed-pending[data-kind="error"] .fp-error')
        err.wait_for(state="visible", timeout=10000)
        err_title = " ".join(err.locator("strong").inner_text().split())
        err_msg = " ".join(err.locator("p").inner_text().split())
        has_retry = page.locator('#feed-pending [data-pending-action="retry"]').count() > 0
        page.screenshot(path=str(SHOTS / "11-offline-sample-error.png"))
        f1 = (
            tabs_visible
            and "未连接" in pill
            and "本地引擎未启动" in banner_text
            and "无法连接本地引擎" in err_title
            and has_retry
            and not page_errors
        )
        rows.append(("F1 后端离线不白屏 + 可读提示 + 重试", f1, f"pill={pill} | banner={banner_text[:80]}… | feed={err_title} | retry={has_retry} | pageerror={page_errors}"))
        ctx.close()

        # ---------- F3: 麦克风权限被拒绝 ----------
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN", permissions=[])
        page = ctx.new_page()
        page_errors = []
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.goto(base + "/", wait_until="domcontentloaded")
        page.wait_for_selector('[data-testid="engine-status"][data-state="ready"]', timeout=20000)
        page.locator('[data-testid="mic-btn"]').click()
        err = page.locator('#feed-pending[data-kind="error"] .fp-error')
        err.wait_for(state="visible", timeout=15000)
        err_title = " ".join(err.locator("strong").inner_text().split())
        err_msg = " ".join(err.locator("p").inner_text().split())
        has_alt = (
            page.locator('#feed-pending [data-pending-action="sample"]').count() > 0
            or page.locator('#feed-pending [data-pending-action="upload"]').count() > 0
        )
        page.screenshot(path=str(SHOTS / "12-mic-denied.png"))
        f3 = ("麦克风权限被拒绝" in err_title) and ("麦克风" in err_msg) and has_alt and not page_errors
        rows.append(("F3 麦克风无权限可读提示 + 示例/上传替代路径", f3, f"feed={err_title} | {err_msg[:90]}… | 替代入口={has_alt} | pageerror={page_errors}"))
        ctx.close()
        browser.close()

    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "# 降级路径探针记录（F1 离线 / F3 麦克风拒绝）",
        "",
        f"生成时间：{now}　工具：`tools/state_probes.py`　目标：`{base}`",
        "",
        "| 项 | 结果 | 证据（实际页面文本） |",
        "|---|---|---|",
    ]
    for name, ok, ev in rows:
        lines.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {ev.replace('|', '/')} |")
    lines += [
        "",
        "说明：",
        "- F1 用 Playwright `page.route('**/api/**', abort)` 模拟后端不可达（页面静态资源仍由已启动的本地服务提供，等价于引擎进程停止后的浏览器视角）。页面显示离线胶囊与横幅；点示例入口得到「无法连接本地引擎」卡片 +「重试」按钮，无未捕获异常。",
        "- F3 用 `permissions=[]`（不授予麦克风）启动上下文；点麦克风后浏览器拒绝 `getUserMedia`，页面给出「麦克风权限被拒绝」与操作指引，并提供示例/上传替代入口。",
        "- 截图：`docs/screenshots/10-offline-state.png`、`11-offline-sample-error.png`、`12-mic-denied.png`。",
        "- 真实断网（拔网线/断外网）下的翻译/TTS 降级仍属于未演练项：翻译失败契约已由 `docs/EVALUATION.md` §4.4/§8 的模拟测覆盖。",
    ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for name, ok, ev in rows:
        print(("[PASS] " if ok else "[FAIL] ") + name + " — " + ev)
    print(f"report: {REPORT}")
    return 0 if all(ok for _, ok, _ in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
