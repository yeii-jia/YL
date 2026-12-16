# -*- coding: utf-8 -*-
"""加载期 UI 行为检查：模拟 /api/health 处于「语音模型加载中」→「就绪」→「模型异常」，
验证页面不误报「就绪」、加载期拦截语音请求、就绪后自动恢复。

用法：python tools/loading_ui_check.py [--base-url http://127.0.0.1:8000]
仅用于开发/验收，不影响仓库数据（不写 docs/，日志由调用方重定向）。
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from playwright.sync_api import sync_playwright

VOICES = [
    {"id": "zh-HK-HiuGaaiNeural", "label": "晓佳 · 女声", "lang": "yue"},
    {"id": "zh-CN-XiaoxiaoNeural", "label": "晓晓 · 女声", "lang": "zh"},
    {"id": "en-US-AriaNeural", "label": "Aria · 女声", "lang": "en"},
]


def health(asr: dict) -> dict:
    return {
        "status": "ok",
        "name": "EchoWay",
        "version": "0.1.0",
        "asr": asr,
        "translate": {"provider": "mymemory", "fallback": None, "ready": True, "provider_order": ["mymemory"]},
        "tts": {"provider": "edge-tts", "ready": True},
        "ocr": {"ready": True},
        "voices": VOICES,
        "limits": {"max_audio_mb": 25, "max_image_mb": 12, "max_text_chars": 4000},
        "audio_cache": {"files": 0},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--timeout", type=float, default=9.0)
    args = ap.parse_args()

    state = {"asr": {"engine": "faster-whisper", "model": "small", "device": "cpu", "compute_type": "int8",
                     "ready": False, "loading": True, "load_ms": 0, "loading_ms": 5000}}
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))

    with sync_playwright() as p:
        # 与 ui_e2e / state_probes 一致：用系统 Chrome（本机未安装 Playwright 自带 chromium headless shell）
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        api_requests: list[str] = []
        page.on("request", lambda r: api_requests.append(r.url) if "/api/" in r.url else None)

        def on_health(route):
            route.fulfill(status=200, content_type="application/json", body=json.dumps(health(state["asr"])))

        page.route("**/api/health", on_health)
        page.goto(args.base_url + "/", wait_until="domcontentloaded")
        page.wait_for_selector('[data-testid="tab-live"]', timeout=15000)

        def pill():
            return page.evaluate("() => ({state: document.querySelector('[data-testid=\"engine-status\"]')?.dataset.state, "
                                 "text: document.querySelector('#engine-label')?.textContent || ''})")

        def toast_text() -> str:
            return page.evaluate("() => Array.from(document.querySelectorAll('#toasts .toast:not(.is-out) .t-msg')).map(e => e.textContent).join(' | ')")

        # 1) 加载中：状态不得误报就绪
        deadline = time.time() + 10
        while time.time() < deadline:
            v = pill()
            if "模型加载中" in v["text"]:
                break
            page.wait_for_timeout(250)
        v = pill()
        check("加载期状态显示「模型加载中…」且 data-state=loading", v["state"] == "loading" and "模型加载中" in v["text"], f"{v}")
        check("加载期弹出提示（含首次下载约 460MB 说明）", "正在加载语音模型" in toast_text() and "460MB" in toast_text(), toast_text()[:90])

        # 2) 加载期点击示例：应提示稍候、不发 /api/utterance
        before = len([u for u in api_requests if "/api/utterance" in u])
        page.click('[data-testid="sample-en"]')
        page.wait_for_timeout(900)
        after = len([u for u in api_requests if "/api/utterance" in u])
        cards = page.evaluate("() => document.querySelectorAll('#caption-feed .cap').length")
        t = toast_text()
        check("加载期示例被拦截：提示「模型加载中」且不发 ASR 请求", after == before and "语音模型还在加载中" in t and cards == 0,
              f"utterance 请求 {before}->{after}, 卡片 {cards}, toast={t[:80]}")

        # 3) 模型就绪：自动变为「就绪」并提示
        state["asr"] = {"engine": "faster-whisper", "model": "small", "device": "cpu", "compute_type": "int8",
                        "ready": True, "loading": False, "load_ms": 6379}
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            v = pill()
            if v["state"] == "ready":
                break
            page.wait_for_timeout(300)
        v = pill()
        t = toast_text()
        check("就绪后自动恢复「本地引擎 · 就绪」并提示模型就绪", v["state"] == "ready" and "本地引擎 · 就绪" in v["text"] and "语音模型已就绪" in t, f"{v}; toast={t[:80]}")

        # 4) 模型异常：不误报就绪
        state["asr"] = {"engine": "faster-whisper", "model": "small", "device": "cpu", "compute_type": "int8",
                        "ready": False, "loading": False, "load_ms": 0, "error": "RuntimeError: boom"}
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            v = pill()
            if "模型异常" in v["text"]:
                break
            page.wait_for_timeout(300)
        v = pill()
        t = toast_text()
        check("模型加载失败显示「模型异常」并提示（不误报就绪）", v["state"] == "offline" and "模型异常" in v["text"] and "语音模型加载失败" in t, f"{v}; toast={t[:80]}")

        browser.close()

    passed = sum(1 for _, ok, _ in checks if ok)
    print(f"\n== {passed}/{len(checks)} passed")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
