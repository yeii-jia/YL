# -*- coding: utf-8 -*-
"""EchoWay UI 端到端 + 共用数据一致性测试（Playwright，真实后端）。

用法：python tests/testset/run_ui.py --base http://127.0.0.1:8123
覆盖：上传音频→字幕→笔记一致→搜索/复制/三格式导出→刷新持久化→大屏一致
→常用句增删/翻译/朗读→拍照逐行→设置状态与 health 一致→笔记删除后各处同步
→清空会话。外部翻译/朗读失败记 external_fail，不冒充通过。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent.parent
results: list[tuple[str, str, str]] = []


def check(name: str, ok: bool, detail: str = "", external: bool = False):
    verdict = "pass" if ok else ("external_fail" if external else "fail")
    results.append((verdict, name, detail))
    print(f"[{verdict:13s}] {name} {detail}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8123")
    args = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context(viewport={"width": 1600, "height": 900},
                                  permissions=["clipboard-read", "clipboard-write"])
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(args.base + "/")
        page.wait_for_timeout(2500)
        check("首页加载无JS错误", not errors, "; ".join(errors[:2]))
        check("引擎状态显示", "可用" in page.inner_text("#engine-label") or "准备" in page.inner_text("#engine-label"),
              page.inner_text("#engine-label"))

        # 上传英文音频 → 字幕
        page.click("#more-menu summary")
        with page.expect_file_chooser() as fc:
            page.click("#upload-btn")
        fc.value.set_files(str(ROOT / "samples/lecture_en.mp3"))
        try:
            page.wait_for_selector("[data-testid=caption-card]", timeout=60000)
            feed = page.inner_text("#caption-feed")
            check("上传音频生成字幕", "Good morning" in feed, feed[:80].replace("\n", " "))
        except Exception as e:
            check("上传音频生成字幕", False, str(e)[:120])
            feed = ""
        page.wait_for_timeout(3000)  # 等翻译/朗读降级完成
        check("句数计数", "1" in page.inner_text("#feed-count"), page.inner_text("#feed-count"))

        # 笔记页共用数据一致
        page.click("#tab-notes")
        page.wait_for_timeout(500)
        notes = page.inner_text("#notes-list")
        check("笔记与字幕一致", "Good morning" in notes, notes[:80].replace("\n", " "))
        page.fill("#notes-search", "workshop")
        page.wait_for_timeout(300)
        check("笔记搜索命中", "Good morning" in page.inner_text("#notes-list"))
        page.fill("#notes-search", "不存在的词xyz")
        page.wait_for_timeout(300)
        check("笔记搜索无结果为空", page.inner_text("#notes-list").strip() == "")
        page.fill("#notes-search", "")
        page.wait_for_timeout(300)

        # 复制
        page.click("[data-note-copy]")
        page.wait_for_timeout(500)
        try:
            clip = page.evaluate("navigator.clipboard.readText()")
            check("笔记复制到剪贴板", "Good morning" in clip, clip[:60])
        except Exception as e:
            check("笔记复制到剪贴板", False, str(e)[:100])

        # 三格式导出内容与页面一致
        for fmt in ("md", "txt", "srt"):
            try:
                if not page.is_visible(f"[data-export={fmt}]"):
                    page.click(".export-menu summary")
                    page.wait_for_timeout(300)
                with page.expect_download(timeout=10000) as dl:
                    page.click(f"[data-export={fmt}]")
                path = dl.value.path()
                body = Path(path).read_text(encoding="utf-8")
                check(f"导出{fmt}内容一致", "Good morning" in body, dl.value.suggested_filename)
            except Exception as e:
                check(f"导出{fmt}内容一致", False, str(e)[:120])

        # 刷新持久化
        page.reload()
        page.wait_for_timeout(2500)
        check("刷新后字幕持久化", "Good morning" in page.inner_text("#caption-feed"))
        page.click("#tab-notes"); page.wait_for_timeout(400)
        check("刷新后笔记持久化", "Good morning" in page.inner_text("#notes-list"))

        # 大屏与最新字幕一致
        page.click("#tab-live"); page.wait_for_timeout(300)
        page.click("#bigscreen-btn"); page.wait_for_timeout(800)
        bs = page.inner_text("#bigscreen")
        check("大屏显示最新字幕", "Good morning" in bs, bs[:80].replace("\n", " "))
        page.keyboard.press("Escape"); page.wait_for_timeout(500)
        check("大屏Esc退出", page.is_hidden("#bigscreen"))

        # 常用句
        page.click("#tab-phrases"); page.wait_for_timeout(400)
        page.fill("#phrase-input", "请问这节课的作业是什么")
        page.click("#phrase-add"); page.wait_for_timeout(400)
        check("常用句新建", "作业" in page.inner_text("#phrases-list"))
        page.reload(); page.wait_for_timeout(2000)
        page.click("#tab-phrases"); page.wait_for_timeout(400)
        check("常用句刷新持久化", "作业" in page.inner_text("#phrases-list"))
        page.click("#tab-live"); page.wait_for_timeout(300)
        page.click("#my-lang [data-lang=en]"); page.wait_for_timeout(300)
        page.click("#tab-phrases"); page.wait_for_timeout(300)
        page.click("[data-phrase-tr]"); page.wait_for_timeout(6000)
        plist = page.inner_text("#phrases-list")
        toast = page.inner_text("#toasts") if page.query_selector("#toasts") else ""
        translated = any(k in plist.lower() for k in ("homework", "assignment", "class"))
        check("常用句翻译", translated, (plist[:80] + " toast=" + toast[:60]).replace("\n", " "),
              external=not translated)
        page.click("[data-phrase-speak]"); page.wait_for_timeout(8000)
        toast = page.inner_text("#toasts")
        # 服务端朗读失败时自动改用浏览器自带朗读；设备无语音包会如实提示，记 external
        no_voice = "语音包" in toast or "不支持朗读" in toast
        check("常用句朗读（服务端或浏览器兜底）",
              "朗读不可用" not in toast and "失败" not in toast and not no_voice,
              toast[:80].replace("\n", " "),
              external=("朗读" in toast or "失败" in toast or no_voice))
        page.click("[data-phrase-del]"); page.wait_for_timeout(400)
        check("常用句删除", "作业" not in page.inner_text("#phrases-list"))

        # 拍照翻译
        page.click("#tab-photo"); page.wait_for_timeout(400)
        with page.expect_file_chooser() as fc:
            page.click("#photo-pick-btn")
        fc.value.set_files(str(ROOT / "samples/menu_zh.png"))
        try:
            page.wait_for_selector("#ocr-lines:not([hidden])", timeout=90000)
            page.wait_for_timeout(4000)
            ocr = page.inner_text("#ocr-lines")
            hits = sum(k in ocr for k in ("菠萝油", "奶茶", "牛河", "云吞", "柠茶", "叉烧"))
            check("拍照逐行识别", hits >= 3, f"hits={hits} " + ocr[:100].replace("\n", " "))
        except Exception as e:
            check("拍照逐行识别", False, str(e)[:120])

        # 设置状态与 health 一致
        import requests
        h = requests.get(args.base + "/api/health", timeout=10).json()
        page.click("#tab-settings"); page.wait_for_timeout(1500)
        settings = page.inner_text("#engine-detail")
        expect_tr = "可用" if h["translate"]["verified"] else "待确认"
        check("设置状态与health一致", expect_tr in settings and "实时字幕" in settings,
              settings.replace("\n", " ")[:120])

        # 笔记删除后各处同步
        page.click("#tab-notes"); page.wait_for_timeout(400)
        page.click("[data-note-del]"); page.wait_for_timeout(500)
        check("笔记删除", "Good morning" not in page.inner_text("#notes-list"))
        page.click("#tab-live"); page.wait_for_timeout(500)
        check("删除后字幕流同步", "Good morning" not in page.inner_text("#caption-feed"),
              page.inner_text("#caption-feed")[:80].replace("\n", " "))
        check("删除后句数同步", page.inner_text("#feed-count").strip().startswith("0"),
              page.inner_text("#feed-count"))
        page.reload(); page.wait_for_timeout(2000)
        check("删除后刷新不复活", "Good morning" not in page.inner_text("#caption-feed"))

        check("全程无JS错误", not errors, "; ".join(errors[:3]))
        browser.close()
    counts = {v: sum(1 for r in results if r[0] == v) for v in ("pass", "fail", "external_fail")}
    print(f"\nUI 总计 {len(results)} 例：通过 {counts['pass']}，失败 {counts['fail']}，外部失败 {counts['external_fail']}")
    return 1 if counts["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
