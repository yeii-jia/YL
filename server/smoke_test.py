# -*- coding: utf-8 -*-
"""EchoWay 冒烟测试：对运行中的本地服务发真实请求，逐项打印结果与耗时。

用法：
    python server/smoke_test.py                       # 默认 http://127.0.0.1:8000
    python server/smoke_test.py --base http://127.0.0.1:8010
    python server/smoke_test.py --skip-images         # 跳过 OCR 图片翻译（较慢）

只依赖 requests。全部通过退出码 0，否则 1。不写死任何识别/翻译结果，只做结构、
语言、关键词与耗时合理性校验（真实结果全文打印，便于人工核对）。
"""
from __future__ import annotations

import argparse
import io
import sys
import time
import wave
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"

# 结果统计
RESULTS: list[dict] = []


def record(section: str, name: str, ok: bool, ms: float, detail: str = "") -> bool:
    RESULTS.append({"section": section, "name": name, "ok": bool(ok), "ms": ms, "detail": detail})
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {section} / {name} ({ms:.0f} ms) {detail}", flush=True)
    return bool(ok)


def timed(fn):
    t0 = time.perf_counter()
    try:
        return fn(), (time.perf_counter() - t0) * 1000.0, None
    except Exception as e:  # noqa: BLE001
        return None, (time.perf_counter() - t0) * 1000.0, e


def get_json(resp: requests.Response):
    try:
        return resp.json()
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 准备测试音频
# ---------------------------------------------------------------------------
def silence_wav(seconds: float = 1.6, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(b"\x00\x00" * int(seconds * sample_rate))
    return buf.getvalue()


def audio_arg(name: str) -> tuple[str, bytes, str]:
    path = SAMPLES / name
    return (name, path.read_bytes(), "audio/mpeg")


# ---------------------------------------------------------------------------
# 各测试段
# ---------------------------------------------------------------------------
def wait_ready(base: str, timeout: float = 240.0) -> dict:
    """轮询 /api/health 直到 ASR 模型 ready（启动时后台加载）。"""
    t0 = time.perf_counter()
    last = None
    while time.perf_counter() - t0 < timeout:
        try:
            r = requests.get(base + "/api/health", timeout=5)
            if r.status_code == 200:
                last = r.json()
                if last.get("asr", {}).get("ready"):
                    return last
                print(f"  …等待 ASR 模型就绪（已 {time.perf_counter() - t0:.0f}s，"
                      f"loading={last.get('asr', {}).get('loading')}）", flush=True)
        except requests.RequestException as e:
            print(f"  …服务尚未就绪：{e}", flush=True)
        time.sleep(2)
    raise RuntimeError(f"等待服务/模型就绪超时（{timeout:.0f}s）；最后一次 health={last}")


def test_health(base: str):
    print("\n=== 1. 健康检查 / 静态资源 ===")
    r = requests.get(base + "/api/health", timeout=10)
    ms = r.elapsed.total_seconds() * 1000
    h = r.json()
    ok = (
        r.status_code == 200
        and h.get("status") == "ok"
        and h.get("asr", {}).get("ready") is True
        and h.get("asr", {}).get("engine") == "faster-whisper"
        and bool(h.get("asr", {}).get("model"))
        and h.get("ocr", {}).get("ready") is True
        and h.get("translate", {}).get("configured") is True
        and h.get("tts", {}).get("configured") is True
        and len(h.get("voices", [])) == 7
        and h.get("limits", {}).get("max_audio_mb") == 25
    )
    record("health", "GET /api/health", ok, ms,
           f"asr={h.get('asr', {}).get('model')}/{h.get('asr', {}).get('compute_type')} "
           f"load_ms={h.get('asr', {}).get('load_ms')} ocr={h.get('ocr', {}).get('load_ms')}ms "
           f"translate={h.get('translate', {}).get('provider')} local={h.get('translate', {}).get('local', {}).get('ready')} "
           f"opendev={h.get('translate', {}).get('opendev', {}).get('enabled')}/{h.get('translate', {}).get('opendev', {}).get('model')}")
    # health 必须秒回（不得触发模型加载）：本地 < 500ms
    record("health", "GET /api/health 秒回(<500ms)", ms < 500, ms, f"{ms:.0f} ms")

    r = requests.get(base + "/", timeout=10)
    ms = r.elapsed.total_seconds() * 1000
    is_index = "EchoWay" in r.text and ("<html" in r.text.lower() or "<!doctype" in r.text.lower())
    record("static", "GET / (web/index.html 或占位页)", r.status_code == 200 and is_index, ms,
           f"status={r.status_code} bytes={len(r.content)} title={'index' if 'EchoWay' in r.text else '?'}")

    r = requests.get(base + "/samples/lecture_yue.mp3", timeout=15)
    ms = r.elapsed.total_seconds() * 1000
    record("static", "GET /samples/lecture_yue.mp3", r.status_code == 200 and len(r.content) > 10000
           and "audio" in r.headers.get("content-type", ""), ms,
           f"status={r.status_code} bytes={len(r.content)} type={r.headers.get('content-type')}")

    r = requests.get(base + "/samples/menu_zh.png", timeout=15)
    ms = r.elapsed.total_seconds() * 1000
    record("static", "GET /samples/menu_zh.png", r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n", ms,
           f"status={r.status_code} bytes={len(r.content)}")

    r = requests.get(base + "/assets/__not_exist__.js", timeout=10)
    ms = r.elapsed.total_seconds() * 1000
    j = get_json(r)
    record("static", "GET 未知静态文件 → 404 JSON", r.status_code == 404 and isinstance(j, dict)
           and "error" in j, ms, f"status={r.status_code} body={str(j)[:90]}")


def test_asr(base: str):
    print("\n=== 2. 语音识别 /api/asr（4 段示例 + auto + 静音）===")
    cases = [
        ("lecture_yue.mp3", "yue", "yue", ["课堂", "语音", "语言", "同学们"]),
        ("lecture_zh.mp3", "zh", "zh", ["课堂", "语言", "人工智能"]),
        ("lecture_en.mp3", "en", "en", ["workshop", "voice", "multilingual"]),
        ("lecture_mixed.mp3", "auto", "zh", ["large language model", "real-time", "课堂", "翻译"]),
        ("lecture_en.mp3", "auto", "en", ["good morning", "workshop"]),
    ]
    for fname, req_lang, expect_lang, keywords in cases:
        t0 = time.perf_counter()
        try:
            r = requests.post(base + "/api/asr",
                              files={"audio": audio_arg(fname)},
                              data={"language": req_lang}, timeout=180)
            ms = (time.perf_counter() - t0) * 1000
            j = r.json()
        except Exception as e:  # noqa: BLE001
            record("asr", f"{fname} language={req_lang}", False, (time.perf_counter() - t0) * 1000, f"异常 {e}")
            continue
        text = (j.get("text") or "") if isinstance(j, dict) else ""
        low = text.lower()
        hit = [k for k in keywords if k.lower() in low]
        ok = (
            r.status_code == 200
            and j.get("language") == expect_lang
            and len(text) > 5
            and len(hit) >= (1 if fname != "lecture_en.mp3" else 2)
            and isinstance(j.get("asr_ms"), int) and j["asr_ms"] > 0
            and isinstance(j.get("duration_ms"), int) and j["duration_ms"] > 3000
            and isinstance(j.get("segments"), list) and len(j["segments"]) >= 1
            and 0.0 <= float(j.get("language_probability", -1)) <= 1.0
        )
        record("asr", f"{fname} language={req_lang}→{j.get('language') if isinstance(j, dict) else '?'}",
               ok, ms, f"asr_ms={j.get('asr_ms') if isinstance(j, dict) else '?'} "
                       f"prob={j.get('language_probability') if isinstance(j, dict) else '?'} "
                       f"keyword_hits={hit} text={text[:70]!r}")

    # 静音 → text 为空
    wav = silence_wav(1.6)
    t0 = time.perf_counter()
    r = requests.post(base + "/api/asr", files={"audio": ("silence.wav", wav, "audio/wav")},
                      data={"language": "auto"}, timeout=120)
    ms = (time.perf_counter() - t0) * 1000
    j = get_json(r)
    ok = r.status_code == 200 and isinstance(j, dict) and j.get("text") == "" and j.get("language") in ("zh", "yue", "en")
    record("asr", "静音 wav → text 为空", ok, ms,
           f"text={j.get('text')!r} language={j.get('language') if isinstance(j, dict) else '?'} asr_ms={j.get('asr_ms') if isinstance(j, dict) else '?'}")


def test_translate(base: str):
    print("\n=== 3. 翻译 /api/translate ===")
    cases = [
        ("各位同学早晨，欢迎嚟到今日嘅课堂。", "zh", ["en"], "en", ["good morning", "welcome", "class"]),
        ("Good morning everyone, welcome to today's class.", "en", ["zh"], "zh", ["大家", "课堂", "欢迎"]),
        ("今天我们要学习如何使用人工智能帮助同学们跨越语言的障碍。", "auto", None, "en", ["artificial intelligence", "language", "students"]),
        ("茶餐厅 · 是日精选", "zh", ["en"], "en", ["cha chaan", "daily", "special"]),
        ("菠萝油 $12", "zh", ["en"], "en", ["pineapple", "12"]),
    ]
    for text, source, targets, expect_tgt, keywords in cases:
        body = {"text": text, "source": source}
        if targets is not None:
            body["targets"] = targets
        t0 = time.perf_counter()
        try:
            r = requests.post(base + "/api/translate", json=body, timeout=60)
            ms = (time.perf_counter() - t0) * 1000
            j = r.json()
        except Exception as e:  # noqa: BLE001
            record("translate", f"{source}→{expect_tgt or 'auto'} {text[:14]!r}", False, (time.perf_counter() - t0) * 1000, f"异常 {e}")
            continue
        tr = (j.get("translations") or {}).get(expect_tgt) or {} if isinstance(j, dict) else {}
        out = tr.get("text") or ""
        low = out.lower()
        hit = [k for k in keywords if k.lower() in low]
        ok = (
            r.status_code == 200
            and j.get("source") in ("zh", "en", "yue")
            and isinstance(tr.get("ms"), int) and tr.get("provider") in ("mymemory", "local", "cache", "passthrough", "opendev")
            and len(out) > 0 and len(hit) >= 1
            and isinstance(j.get("total_ms"), int)
        )
        record("translate", f"{source}→{expect_tgt or 'auto'} {text[:14]!r}", ok, ms,
               f"src={j.get('source') if isinstance(j, dict) else '?'} provider={tr.get('provider')} "
               f"mt_ms={tr.get('ms')} hits={hit} out={out[:80]!r}")

    # 同语系原样返回 / 自动 targets / 缓存
    r = requests.post(base + "/api/translate", json={"text": "Hello world", "source": "en", "targets": ["en"]}, timeout=30)
    j = get_json(r)
    tr = (j or {}).get("translations", {}).get("en", {})
    record("translate", "en→en 同语系原样返回(ms=0)", r.status_code == 200 and tr.get("text") == "Hello world" and tr.get("ms") == 0,
           r.elapsed.total_seconds() * 1000, f"provider={tr.get('provider')} ms={tr.get('ms')}")

    r = requests.post(base + "/api/translate", json={"text": "今天天气很好。", "source": "zh", "targets": ["en", "zh"]}, timeout=60)
    j = get_json(r)
    trs = (j or {}).get("translations", {})
    ok = (r.status_code == 200 and set(trs.keys()) == {"en", "zh"} and trs["zh"].get("text") == "今天天气很好。"
          and trs["zh"].get("ms") == 0 and bool(trs["en"].get("text")))
    record("translate", "targets=[en, zh]：zh 原样 + en 翻译", ok, r.elapsed.total_seconds() * 1000,
           f"en={trs.get('en', {}).get('text', '')[:50]!r} provider={trs.get('en', {}).get('provider')}")

    # 第二次同一请求应命中内存缓存（ms=0, provider=cache）
    r = requests.post(base + "/api/translate", json={"text": "今天天气很好。", "source": "zh", "targets": ["en", "zh"]}, timeout=60)
    j = get_json(r)
    tr = (j or {}).get("translations", {}).get("en", {})
    record("translate", "重复请求命中内存缓存", r.status_code == 200 and tr.get("provider") == "cache" and tr.get("ms") == 0,
           r.elapsed.total_seconds() * 1000, f"provider={tr.get('provider')} ms={tr.get('ms')}")


def test_tts(base: str):
    print("\n=== 4. 语音合成 /api/tts ===")
    _ = wait_ready(base, 30)
    cases = [
        ("各位同学早晨，欢迎来到今天的课堂。", "yue", None, "zh-HK-HiuGaaiNeural"),
        ("各位同学早晨，欢迎来到今天的课堂。", "yue", "zh-HK-WanLungNeural", "zh-HK-WanLungNeural"),
        ("Hello everyone, welcome to today's workshop.", "en", None, "en-US-AriaNeural"),
        ("大家好，欢迎来到今天的课堂。", "zh", "zh-CN-YunxiNeural", "zh-CN-YunxiNeural"),
    ]
    for text, lang, voice, expect_voice in cases:
        body = {"text": text, "lang": lang}
        if voice:
            body["voice"] = voice
        t0 = time.perf_counter()
        try:
            r = requests.post(base + "/api/tts", json=body, timeout=60)
            ms = (time.perf_counter() - t0) * 1000
        except Exception as e:  # noqa: BLE001
            record("tts", f"{lang}/{voice or 'default'}", False, (time.perf_counter() - t0) * 1000, f"异常 {e}")
            continue
        ct = r.headers.get("content-type", "")
        ok = (
            r.status_code == 200
            and ct.startswith("audio/mpeg")
            and len(r.content) > 4000
            # edge-tts 输出 MPEG-2 Layer III（帧头 ff f3），也可能带 ID3 标签或其它 MPEG 帧头
            and (r.content[:3] == b"ID3"
                 or r.content[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xf0"))
            and r.headers.get("x-tts-voice") == expect_voice
            and r.headers.get("x-tts-ms", "").isdigit()
        )
        record("tts", f"{lang}/{voice or 'default'}→{r.headers.get('x-tts-voice')}", ok, ms,
               f"status={r.status_code} bytes={len(r.content)} type={ct} X-TTS-Ms={r.headers.get('x-tts-ms')} "
               f"cached={r.headers.get('x-tts-cached')}")

    # 缓存命中：同文本同音色再请求应明显更快且 X-TTS-Cached=1
    text = "Hello everyone, welcome to today's workshop."
    t0 = time.perf_counter()
    r = requests.post(base + "/api/tts", json={"text": text, "lang": "en"}, timeout=60)
    ms = (time.perf_counter() - t0) * 1000
    record("tts", "重复请求命中 TTS 缓存", r.status_code == 200 and r.headers.get("x-tts-cached") == "1"
           and len(r.content) > 4000, ms,
           f"X-TTS-Cached={r.headers.get('x-tts-cached')} X-TTS-Ms={r.headers.get('x-tts-ms')} bytes={len(r.content)}")


def _utterance(base: str, fname: str, data: dict, timeout: int = 240):
    t0 = time.perf_counter()
    try:
        r = requests.post(base + "/api/utterance", files={"audio": audio_arg(fname)}, data=data, timeout=timeout)
        return r, (time.perf_counter() - t0) * 1000, None
    except Exception as e:  # noqa: BLE001
        return None, (time.perf_counter() - t0) * 1000, e


def _fetch_audio(base: str, url: str) -> tuple[int, int, str]:
    r = requests.get(base + url, timeout=30)
    return r.status_code, len(r.content), r.headers.get("content-type", "")


def test_utterance(base: str):
    print("\n=== 5. 实时同传 /api/utterance ===")
    # (1) 粤语 → my_lang=en（读英文译文）
    r, ms, err = _utterance(base, "samples/lecture_yue.mp3" if False else "lecture_yue.mp3",
                            {"source": "yue", "my_lang": "en", "voice": "en-US-GuyNeural"})
    j = get_json(r) if r is not None else None
    ok = False
    detail = f"异常 {err}"
    if r is not None and isinstance(j, dict):
        asr = j.get("asr") or {}
        tr = (j.get("translations") or {}).get("en") or {}
        tts = j.get("tts") or {}
        audio_ok = False
        if tts.get("audio_url"):
            st, n, ct = _fetch_audio(base, tts["audio_url"])
            audio_ok = st == 200 and n > 4000 and ct.startswith("audio/mpeg")
        ok = (
            r.status_code == 200
            and asr.get("language") == "yue" and len(asr.get("text", "")) > 5
            and bool(tr.get("text")) and tr.get("provider") in ("mymemory", "local", "cache", "opendev")
            and tts.get("lang") == "en" and tts.get("voice") == "en-US-GuyNeural"
            and tts.get("text") == tr.get("text") and audio_ok
            and isinstance(j.get("total_ms"), int) and j.get("id", "").startswith("u_")
        )
        detail = (f"asr={asr.get('text', '')[:36]!r} asr_ms={asr.get('asr_ms')} | en={tr.get('text', '')[:46]!r} "
                  f"mt={tr.get('provider')}/{tr.get('ms')}ms | tts={tts.get('voice')} {tts.get('ms')}ms len={len(tts.get('text', ''))} "
                  f"audio_fetch={audio_ok} | total={j.get('total_ms')}ms")
    record("utterance", "粤语 MP3 → my_lang=en（读英文译文 en-US-GuyNeural）", ok, ms, detail)

    # (2) 英文 → my_lang=zh（读中文译文）
    r, ms, err = _utterance(base, "lecture_en.mp3", {"source": "auto", "my_lang": "zh", "voice": "zh-CN-XiaoxiaoNeural"})
    j = get_json(r) if r is not None else None
    ok = False
    detail = f"异常 {err}"
    if r is not None and isinstance(j, dict):
        asr = j.get("asr") or {}
        tr = (j.get("translations") or {}).get("zh") or {}
        tts = j.get("tts") or {}
        audio_ok = False
        if tts.get("audio_url"):
            st, n, ct = _fetch_audio(base, tts["audio_url"])
            audio_ok = st == 200 and n > 4000 and ct.startswith("audio/mpeg")
        ok = (
            r.status_code == 200
            and asr.get("language") == "en" and len(asr.get("text", "")) > 5
            and bool(tr.get("text"))
            and tts.get("lang") == "zh" and tts.get("voice") == "zh-CN-XiaoxiaoNeural"
            and tts.get("text") == tr.get("text") and audio_ok
        )
        detail = (f"asr={asr.get('text', '')[:40]!r} asr_ms={asr.get('asr_ms')} | zh={tr.get('text', '')[:44]!r} "
                  f"mt={tr.get('provider')}/{tr.get('ms')}ms | tts={tts.get('voice')} {tts.get('ms')}ms audio_fetch={audio_ok} "
                  f"| total={j.get('total_ms')}ms")
    record("utterance", "英文 MP3 → my_lang=zh（读中文译文 zh-CN-XiaoxiaoNeural）", ok, ms, detail)

    # (3) 粤语 → my_lang=yue（源与 my_lang 同属中文：读原文，粤语音色）
    r, ms, err = _utterance(base, "lecture_yue.mp3", {"source": "yue", "my_lang": "yue"})
    j = get_json(r) if r is not None else None
    ok = False
    detail = f"异常 {err}"
    if r is not None and isinstance(j, dict):
        asr = j.get("asr") or {}
        tts = j.get("tts") or {}
        tr = (j.get("translations") or {}).get("en") or {}
        audio_ok = False
        if tts.get("audio_url"):
            st, n, ct = _fetch_audio(base, tts["audio_url"])
            audio_ok = st == 200 and n > 4000 and ct.startswith("audio/mpeg")
        ok = (
            r.status_code == 200
            and asr.get("language") == "yue"
            and tts.get("lang") == "yue" and tts.get("voice") == "zh-HK-HiuGaaiNeural"
            and tts.get("text") == asr.get("text") and audio_ok
            and bool(tr.get("text"))  # 仍翻译出英文供字幕
        )
        detail = (f"tts.lang={tts.get('lang')} voice={tts.get('voice')} read_original={tts.get('text') == asr.get('text')} "
                  f"audio_fetch={audio_ok} | en={tr.get('text', '')[:40]!r} | total={j.get('total_ms')}ms")
    record("utterance", "粤语 MP3 → my_lang=yue（读原文 + 粤语音色）", ok, ms, detail)

    # (4) my_lang=off → 仅字幕，tts 为 null
    r, ms, err = _utterance(base, "lecture_zh.mp3", {"source": "zh", "my_lang": "off"})
    j = get_json(r) if r is not None else None
    ok = False
    detail = f"异常 {err}"
    if r is not None and isinstance(j, dict):
        asr = j.get("asr") or {}
        tts = j.get("tts")
        tr = (j.get("translations") or {}).get("en") or {}
        ok = (r.status_code == 200 and asr.get("language") == "zh" and tts is None
              and bool(tr.get("text")) and "tts_error" not in j and j.get("id", "").startswith("u_"))
        detail = f"tts={tts} translations.en={tr.get('text', '')[:40]!r} total={j.get('total_ms')}ms"
    record("utterance", "普通话 MP3 → my_lang=off（仅字幕，tts=null）", ok, ms, detail)


def test_image(base: str, skip: bool = False):
    print("\n=== 6. 拍照翻译 /api/image/translate ===")
    if skip:
        print("  (--skip-images：跳过)")
        return

    def image_arg(name: str):
        return (name, (SAMPLES / name).read_bytes(), "image/png")

    # (1) 中文菜单 → 两种收听语言（图片朗读按「我的收听语言」，与实时同传、逐行点读同一语义）：
    #     a) my_lang=en：英文字幕 + 读英文译文；前端若传了不匹配的粤语音色，应自动纠正为英文默认音色。
    #     b) my_lang=yue：粤语朗读中文原文（同语系读原文），保留粤语音色 WanLung。
    t0 = time.perf_counter()
    try:
        r = requests.post(base + "/api/image/translate", files={"image": image_arg("menu_zh.png")},
                          data={"my_lang": "en", "voice": "zh-HK-WanLungNeural"}, timeout=240)
        ms = (time.perf_counter() - t0) * 1000
        j = r.json()
        r2 = requests.post(base + "/api/image/translate", files={"image": image_arg("menu_zh.png")},
                           data={"my_lang": "yue", "voice": "zh-HK-WanLungNeural"}, timeout=240)
        j2 = r2.json()
    except Exception as e:  # noqa: BLE001
        record("image", "menu_zh.png my_lang=en/yue", False, (time.perf_counter() - t0) * 1000, f"异常 {e}")
        return
    lines = (j or {}).get("lines") or []
    tts = (j or {}).get("tts") or {}
    tts2 = (j2 or {}).get("tts") or {}
    en_texts = [(ln.get("translations", {}).get("en") or {}) for ln in lines]
    translated = [t for t in en_texts if t.get("text")]
    failed = [t for t in en_texts if t.get("text") is None]
    audio_ok = False
    if tts.get("audio_url"):
        st, n, ct = _fetch_audio(base, tts["audio_url"])
        audio_ok = st == 200 and n > 4000 and ct.startswith("audio/mpeg")
    audio2_ok = False
    if tts2.get("audio_url"):
        st2, n2, ct2 = _fetch_audio(base, tts2["audio_url"])
        audio2_ok = st2 == 200 and n2 > 4000 and ct2.startswith("audio/mpeg")
    read_en = tts.get("text", "")
    read_yue = tts2.get("text", "")
    ok = (
        r.status_code == 200
        and j.get("source_lang") == "zh"
        and len(lines) >= 8
        and len(translated) >= 8 and not failed
        and all(set(ln.get("translations", {}).keys()) == {"en"} for ln in lines)
        and all(len(ln.get("box", [])) == 4 for ln in lines)
        and j.get("width") == 1080 and j.get("height") == 1640
        and isinstance(j.get("ocr_ms"), int) and j.get("ocr_ms") > 0
        # 翻译层缓存命中（同进程已翻译过同一菜单）时 translate_ms 合法地为 0；冷启动要求 > 0
        and isinstance(j.get("translate_ms"), int) and j.get("translate_ms") >= 0
        # a) my_lang=en → 读英文译文；不匹配的粤语音色被纠正为 en-US-AriaNeural
        and tts.get("lang") == "en" and tts.get("voice") == "en-US-AriaNeural"
        and "pineapple bun" in read_en.lower() and "菠萝油" not in read_en
        and audio_ok
        and j.get("id", "").startswith("i_") and isinstance(j.get("total_ms"), int)
        # b) my_lang=yue → 读中文原文；保留粤语音色 WanLung
        and r2.status_code == 200
        and tts2.get("lang") == "yue" and tts2.get("voice") == "zh-HK-WanLungNeural"
        and "菠萝油" in read_yue and "Pineapple" not in read_yue
        and audio2_ok
    )
    record("image", "menu_zh.png → my_lang=en（读英文译文+音色纠偏）/ my_lang=yue（读中文原文+粤语音色）", ok, ms,
           f"source={j.get('source_lang')} lines={len(lines)} translated={len(translated)} failed={len(failed)} "
           f"ocr={j.get('ocr_ms')}ms mt={j.get('translate_ms')}ms tts_en={tts.get('voice')}/{tts.get('ms')}ms "
           f"tts_yue={tts2.get('voice')}/{tts2.get('ms')}ms audio_fetch={audio_ok}/{audio2_ok} total={j.get('total_ms')}ms")
    print("  菜单译文预览：")
    for ln in lines[:6]:
        t = (ln.get("translations", {}).get("en") or {})
        print(f"    {ln.get('source')!r} → {t.get('text')!r}")

    # (2) 英文告示 → 我的语言=普通话：中文字幕 + 中文朗读
    t0 = time.perf_counter()
    try:
        r = requests.post(base + "/api/image/translate", files={"image": image_arg("notice_en.png")},
                          data={"my_lang": "zh", "voice": "zh-CN-XiaoxiaoNeural"}, timeout=240)
        ms = (time.perf_counter() - t0) * 1000
        j = r.json()
    except Exception as e:  # noqa: BLE001
        record("image", "notice_en.png my_lang=zh", False, (time.perf_counter() - t0) * 1000, f"异常 {e}")
        return
    lines = (j or {}).get("lines") or []
    tts = (j or {}).get("tts") or {}
    zh_texts = [(ln.get("translations", {}).get("zh") or {}) for ln in lines]
    translated = [t for t in zh_texts if t.get("text")]
    failed = [t for t in zh_texts if t.get("text") is None]
    audio_ok = False
    if tts.get("audio_url"):
        st, n, ct = _fetch_audio(base, tts["audio_url"])
        audio_ok = st == 200 and n > 4000 and ct.startswith("audio/mpeg")
    ok = (
        r.status_code == 200
        and j.get("source_lang") == "en"
        and len(lines) >= 4
        and len(translated) >= 4 and not failed
        and all(set(ln.get("translations", {}).keys()) == {"zh"} for ln in lines)
        and tts.get("lang") == "zh" and tts.get("voice") == "zh-CN-XiaoxiaoNeural"
        and len(tts.get("text", "")) > 10 and audio_ok
        and j.get("width") == 1280 and j.get("height") == 960
    )
    record("image", "notice_en.png → my_lang=zh（英文告示→中文字幕+普通话朗读）", ok, ms,
           f"source={j.get('source_lang')} lines={len(lines)} translated={len(translated)} failed={len(failed)} "
           f"ocr={j.get('ocr_ms')}ms mt={j.get('translate_ms')}ms tts={tts.get('voice')}/{tts.get('ms')}ms "
           f"audio_fetch={audio_ok} total={j.get('total_ms')}ms")
    print("  告示译文预览：")
    for ln in lines[:6]:
        t = (ln.get("translations", {}).get("zh") or {})
        print(f"    {ln.get('source')!r} → {t.get('text')!r}")

    # (3) my_lang=off → 仅 OCR + 译文，tts=null
    t0 = time.perf_counter()
    try:
        r = requests.post(base + "/api/image/translate", files={"image": image_arg("notice_en.png")},
                          data={"my_lang": "off"}, timeout=240)
        ms = (time.perf_counter() - t0) * 1000
        j = r.json()
    except Exception as e:  # noqa: BLE001
        record("image", "notice_en.png my_lang=off", False, (time.perf_counter() - t0) * 1000, f"异常 {e}")
        return
    lines = (j or {}).get("lines") or []
    ok = (r.status_code == 200 and j.get("tts") is None and len(lines) >= 4
          and all(bool((ln.get("translations", {}).get("zh") or {}).get("text")) for ln in lines)
          and "tts_error" not in j)
    record("image", "notice_en.png → my_lang=off（仅 OCR+译文，tts=null）", ok, ms,
           f"lines={len(lines)} tts={j.get('tts')} total={j.get('total_ms')}ms")

    # (4) 非图片字节 → 明确 JSON 错误
    t0 = time.perf_counter()
    r = requests.post(base + "/api/image/translate", files={"image": ("bad.png", b"not-an-image-bytes", "image/png")},
                      data={"my_lang": "zh"}, timeout=60)
    ms = (time.perf_counter() - t0) * 1000
    j = get_json(r)
    err = (j or {}).get("error") or {}
    ok = r.status_code in (400, 422) and isinstance(j, dict) and err.get("code") in ("invalid_image", "ocr_failed", "ocr_no_text") and bool(err.get("message"))
    record("image", "非图片字节 → 400/422 JSON 错误", ok, ms,
           f"status={r.status_code} code={err.get('code')} msg={str(err.get('message'))[:60]}")


def test_errors(base: str):
    print("\n=== 7. 错误契约 ===")

    def err_case(section, name, method, path, expect_status, expect_code, **kw):
        t0 = time.perf_counter()
        try:
            r = requests.request(method, base + path, timeout=30, **kw)
            ms = (time.perf_counter() - t0) * 1000
            j = get_json(r)
            err = (j or {}).get("error") or {}
            ok = r.status_code == expect_status and isinstance(j, dict) and set(j.keys()) == {"error"} \
                and err.get("code") == expect_code and bool(err.get("message"))
            record(section, name, ok, ms, f"status={r.status_code} code={err.get('code')} msg={str(err.get('message'))[:70]!r}")
        except Exception as e:  # noqa: BLE001
            record(section, name, False, (time.perf_counter() - t0) * 1000, f"异常 {e}")

    err_case("errors", "POST /api/asr 缺 audio → 422 invalid_request", "POST", "/api/asr", 422, "invalid_request")
    err_case("errors", "POST /api/asr language=fr → 400 invalid_language", "POST", "/api/asr", 400, "invalid_language",
             files={"audio": ("x.wav", silence_wav(0.3), "audio/wav")}, data={"language": "fr"})
    err_case("errors", "POST /api/translate 空文本 → 400 empty_text", "POST", "/api/translate", 400, "empty_text",
             json={"text": "   ", "source": "zh"})
    err_case("errors", "POST /api/translate 非法 target → 400 invalid_targets", "POST", "/api/translate", 400, "invalid_targets",
             json={"text": "你好", "source": "zh", "targets": ["fr"]})
    err_case("errors", "POST /api/translate 非法 source → 400 invalid_language", "POST", "/api/translate", 400, "invalid_language",
             json={"text": "你好", "source": "jp", "targets": ["en"]})
    err_case("errors", "POST /api/tts 空文本 → 400 empty_text", "POST", "/api/tts", 400, "empty_text",
             json={"text": "", "lang": "en"})
    err_case("errors", "POST /api/tts 未知音色 → 400 invalid_voice", "POST", "/api/tts", 400, "invalid_voice",
             json={"text": "hello", "lang": "en", "voice": "xx-YY-Nope"})
    err_case("errors", "POST /api/utterance 非法 my_lang → 400 invalid_my_lang", "POST", "/api/utterance", 400, "invalid_my_lang",
             files={"audio": audio_arg("lecture_en.mp3")}, data={"my_lang": "fr"})
    err_case("errors", "GET /api/audio/notexist → 404 audio_not_found", "GET", "/api/audio/notexist", 404, "audio_not_found")
    err_case("errors", "GET /api/audio/..bad.. → 404 audio_not_found", "GET", "/api/audio/bad%20id", 404, "audio_not_found")
    err_case("errors", "GET /api/unknown → 404 not_found", "GET", "/api/unknown", 404, "not_found")
    err_case("errors", "GET /api/asr（方法不允许）→ 405 JSON", "GET", "/api/asr", 405, "method_not_allowed")
    err_case("errors", "POST /api/translate 非 JSON body → 422 invalid_request", "POST", "/api/translate", 422, "invalid_request",
             data="not-json", headers={"Content-Type": "application/json"})

    # CORS 头
    t0 = time.perf_counter()
    r = requests.options(base + "/api/utterance", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    }, timeout=15)
    ms = (time.perf_counter() - t0) * 1000
    allow_origin = r.headers.get("access-control-allow-origin")
    record("errors", "CORS 预检（Origin≠本机）", r.status_code in (200, 204) and allow_origin in ("*", "http://localhost:5173"), ms,
           f"status={r.status_code} allow-origin={allow_origin} allow-methods={r.headers.get('access-control-allow-methods')}")

    r = requests.get(base + "/api/health", headers={"Origin": "http://localhost:5173"}, timeout=10)
    record("errors", "CORS 实际请求带 Access-Control-Allow-Origin", r.headers.get("access-control-allow-origin") in ("*", "http://localhost:5173"),
           r.elapsed.total_seconds() * 1000, f"allow-origin={r.headers.get('access-control-allow-origin')}")


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
def print_summary(ready: dict):
    print("\n================ 汇总 ================")
    total = len(RESULTS)
    passed = sum(1 for x in RESULTS if x["ok"])
    for sec in ["health", "static", "asr", "translate", "tts", "utterance", "image", "errors"]:
        rows = [x for x in RESULTS if x["section"] == sec]
        if not rows:
            continue
        p = sum(1 for x in rows if x["ok"])
        avg = sum(x["ms"] for x in rows) / len(rows)
        print(f"  {sec:<10} {p}/{len(rows)} 通过，平均 {avg:.0f} ms")
    print(f"  health.asr: model={ready.get('asr', {}).get('model')} load_ms={ready.get('asr', {}).get('load_ms')} "
          f"| ocr load_ms={ready.get('ocr', {}).get('load_ms')} "
          f"| translate provider={ready.get('translate', {}).get('provider')} local={ready.get('translate', {}).get('local', {}).get('ready')}")
    print(f"  总计：{passed}/{total} 通过")
    if passed != total:
        print("  失败项：")
        for x in RESULTS:
            if not x["ok"]:
                print(f"    - {x['section']} / {x['name']} :: {x['detail']}")
    return passed == total


def main() -> int:
    ap = argparse.ArgumentParser(description="EchoWay 冒烟测试")
    ap.add_argument("--base", default="http://127.0.0.1:8000", help="服务地址")
    ap.add_argument("--skip-images", action="store_true", help="跳过 OCR 图片翻译（较慢）")
    ap.add_argument("--timeout", type=float, default=240.0, help="等待服务/模型就绪的超时秒数")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    print(f"EchoWay 冒烟测试 → {base}（samples: {SAMPLES}）", flush=True)
    if not (SAMPLES / "lecture_yue.mp3").is_file():
        print("缺少示例素材，请先运行 python samples/gen_samples.py", file=sys.stderr)
        return 2
    try:
        ready = wait_ready(base, args.timeout)
    except Exception as e:  # noqa: BLE001
        print(f"服务未就绪：{e}", file=sys.stderr)
        return 2
    print(f"服务就绪：ASR={ready['asr']['model']} load={ready['asr']['load_ms']}ms", flush=True)
    test_health(base)
    test_asr(base)
    test_translate(base)
    test_tts(base)
    test_utterance(base)
    test_image(base, skip=args.skip_images)
    test_errors(base)
    ok = print_summary(ready)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
