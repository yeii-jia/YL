# -*- coding: utf-8 -*-
"""语音合成：AI API（OpenAI 兼容 /audio/speech，配 Key 时优先）→ edge-tts 回退。

- 配 ECHOWAY_AI_API_KEY 时先走 AI 合成（模型/音色见 config.AI_TTS_*），失败回退 edge-tts；
- edge-tts 真实调用微软 Edge Neural TTS 端点，流式收集 mp3 字节（全程内存，不落盘）；
- 进程内 LRU 缓存：key = sha256(voice|rate|text)，相同请求 0ms 返回；
- 失败自动重试（指数退避）；全部失败抛 TTSError，由路由层转成可读 JSON 错误（不阻塞字幕）。
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import threading
import time
from collections import OrderedDict

try:
    import edge_tts
except ImportError:  # 轻量单测 / 只使用 ASR+翻译时可不装 edge-tts
    edge_tts = None  # type: ignore[assignment]
import requests

from . import config

log = logging.getLogger("echoway.tts")


class TTSError(RuntimeError):
    """TTS 合成失败。status/code 供路由层构造契约错误。"""

    def __init__(self, message: str, code: str = "tts_failed", status: int = 502):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


# ---------------------------------------------------------------------------
# 参数校验
# ---------------------------------------------------------------------------
def resolve_target(lang: str | None, voice: str | None) -> tuple[str, str]:
    """确定 (lang, voice)：voice 可省略按 lang 选默认；给出未知音色抛 400。"""
    lang = (lang or "").strip().lower()
    voice = (voice or "").strip()
    if voice:
        if voice not in config.VOICE_IDS:
            raise TTSError(f"未知音色：{voice}", code="invalid_voice", status=400)
        if not lang:
            lang = config.VOICE_MAP[voice]["lang"]
    if lang not in config.DEFAULT_VOICE:
        raise TTSError(
            f"不支持的朗读语言：{lang or '(空)'}（可选 yue / zh / en）",
            code="invalid_lang", status=400,
        )
    if not voice:
        voice = config.default_voice(lang)
    return lang, voice


# ---------------------------------------------------------------------------
# 缓存
# ---------------------------------------------------------------------------
_cache: "OrderedDict[str, tuple[float, bytes]]" = OrderedDict()
_cache_lock = threading.Lock()


def _cache_key(text: str, voice: str, rate: str) -> str:
    return hashlib.sha256(f"{voice}|{rate}|{text}".encode("utf-8")).hexdigest()[:32]


def _cache_get(key: str) -> bytes | None:
    now = time.time()
    with _cache_lock:
        entry = _cache.get(key)
        if entry is None:
            return None
        ts, data = entry
        if now - ts > config.TTS_CACHE_TTL_SEC:
            _cache.pop(key, None)
            return None
        _cache.move_to_end(key)
        return data


def _cache_put(key: str, data: bytes) -> None:
    with _cache_lock:
        _cache[key] = (time.time(), data)
        _cache.move_to_end(key)
        while len(_cache) > config.TTS_CACHE_MAX:
            _cache.popitem(last=False)


def _backoff_seconds(attempt: int) -> float:
    """第 attempt 次失败后的退避秒数：0.6 → 1.2 → 2.4（封顶 3s）。"""
    return min(3.0, 0.6 * (2 ** (attempt - 1)))


async def _backoff_sleep(attempt: int) -> None:
    """重试前的指数退避等待。"""
    await asyncio.sleep(_backoff_seconds(attempt))


def dependency_available() -> bool:
    """edge-tts 是否已安装（未装时 ASR/翻译仍可用，朗读可走 AI TTS 或返回可读错误）。"""
    return edge_tts is not None


# 并发上限：同一事件循环内最多 4 路 edge-tts 同时合成（避免被对端限流）
_semaphores: dict[int, asyncio.Semaphore] = {}


def _semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    key = id(loop)
    sem = _semaphores.get(key)
    if sem is None:
        sem = asyncio.Semaphore(4)
        _semaphores[key] = sem
    return sem


async def _synth_once(text: str, voice: str, rate: str) -> bytes:
    """单次 edge-tts 合成，返回 mp3 字节。"""
    if edge_tts is None:
        raise TTSError(
            "未安装 edge-tts，朗读暂不可用；请运行 pip install -r requirements.txt 后重启服务",
            code="tts_unavailable",
            status=503,
        )
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    chunks: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio":
            chunks.append(chunk["data"])
    data = b"".join(chunks)
    if len(data) < 500:
        raise TTSError("edge-tts 未返回有效音频", code="tts_failed", status=502)
    return data


def _synth_ai_sync(text: str, lang: str, rate: str) -> bytes:
    """AI API 语音合成（OpenAI 兼容 /audio/speech），返回 mp3 字节；失败抛 TTSError。

    OpenDev/Credits 单个 TTS 上游会过载/欠费，按 config.AI_TTS_MODELS 链逐个试，
    任一成功即返回；全失败把每模型原因拼进错误，不假装可用。
    """
    if not config.AI_API_KEY:
        raise TTSError("AI 朗读未配置 API Key", code="tts_failed", status=502)
    try:
        speed = 1.0 + int(rate.rstrip("%")) / 100.0
    except ValueError:
        speed = 1.0
    headers = {"Authorization": "Bearer " + config.AI_API_KEY,
               "Content-Type": "application/json",
               # 部分 AI 网关（Cloudflare）拦截非浏览器 UA（error 1010）
               "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                             "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
    errors: list[str] = []
    for model in config.AI_TTS_MODELS:
        voice = (config.AI_TTS_QWEN_VOICES.get(lang, "Cherry")
                 if model.startswith("qwen") else config.AI_TTS_VOICES.get(lang, "alloy"))
        payload = {"model": model, "voice": voice, "input": text,
                   "response_format": "mp3", "speed": max(0.25, min(4.0, speed))}
        try:
            resp = requests.post(config.AI_BASE_URL + "/audio/speech", json=payload,
                                 headers=headers, timeout=config.AI_TIMEOUT_SEC)
        except requests.RequestException as e:
            errors.append(f"{model} 网络错误 {type(e).__name__}")
            continue
        if resp.status_code >= 400:
            detail = " ".join((resp.text or "").split())[:160]
            errors.append(f"{model} 返回 {resp.status_code}：{detail or '空响应'}")
            continue
        data = resp.content or b""
        if len(data) < 500:
            errors.append(f"{model} 未返回有效音频")
            continue
        _last["ai_model"] = model
        return data
    raise TTSError("AI 朗读全部模型失败：" + "；".join(errors))


async def synthesize(text: str, lang: str | None = None, voice: str | None = None,
                     rate: str | None = None) -> dict:
    """合成语音。返回 dict(data, ms, cached, lang, voice, rate, text)。

    失败抛 TTSError；文本为空抛 TTSError(code="empty_text", status=400)。
    """
    text = (text or "").strip()
    if not text:
        raise TTSError("朗读文本不能为空", code="empty_text", status=400)
    lang, voice = resolve_target(lang, voice)
    rate = config.normalize_rate(rate)

    key = _cache_key(text, voice, rate)
    cached = _cache_get(key)
    if cached is not None:
        return {"data": cached, "ms": 0, "cached": True, "lang": lang,
                "voice": voice, "rate": rate, "text": text}

    t0 = time.perf_counter()
    attempts = max(1, config.TTS_RETRIES)
    errors: list[str] = []
    async with _semaphore():
        # 1) AI API 优先（配 Key 时；内部已是多模型链逐个试，不再整链重试）
        if config.AI_API_KEY:
            for attempt in range(1, 2):
                try:
                    data = await asyncio.to_thread(_synth_ai_sync, text, lang, rate)
                    ms = int(round((time.perf_counter() - t0) * 1000))
                    _cache_put(key, data)
                    _last.update(ok=True, at=time.time(), error=None, provider="ai")
                    log.info("TTS 完成 ai(%s) lang=%s chars=%d bytes=%d %dms",
                             config.AI_TTS_MODEL, lang, len(text), len(data), ms)
                    return {"data": data, "ms": ms, "cached": False, "lang": lang,
                            "voice": voice, "rate": rate, "text": text, "provider": "ai"}
                except Exception as e:
                    errors.append(f"ai: {e}")
                    log.warning("AI 朗读第 %d 次失败：%s", attempt, e)
                    if attempt < 1:
                        await _backoff_sleep(attempt)
        # 2) edge-tts 回退
        last_err: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                data = await asyncio.wait_for(
                    _synth_once(text, voice, rate), timeout=config.TTS_TIMEOUT_SEC
                )
                ms = int(round((time.perf_counter() - t0) * 1000))
                _cache_put(key, data)
                _last.update(ok=True, at=time.time(), error=None, provider="edge-tts")
                log.info("TTS 完成 edge-tts voice=%s rate=%s chars=%d bytes=%d %dms (第 %d 次尝试)",
                         voice, rate, len(text), len(data), ms, attempt)
                return {"data": data, "ms": ms, "cached": False, "lang": lang,
                        "voice": voice, "rate": rate, "text": text, "provider": "edge-tts"}
            except TTSError as e:
                last_err = e
                if e.code == "tts_unavailable":
                    break  # 缺少依赖时不必做三次退避重试
            except asyncio.TimeoutError:
                last_err = TTSError(f"语音合成超时（>{config.TTS_TIMEOUT_SEC}s）",
                                    code="tts_failed", status=504)
            except Exception as e:
                last_err = e
            if attempt < attempts:
                log.warning("TTS 第 %d/%d 次失败：%s: %s，准备重试", attempt, attempts,
                            type(last_err).__name__, last_err)
                await _backoff_sleep(attempt)
        if last_err is not None:
            errors.append(f"edge-tts: {type(last_err).__name__}: {last_err}")

    if not config.AI_API_KEY and isinstance(last_err, TTSError) and last_err.code == "tts_unavailable":
        raise last_err

    detail = "；".join(errors) if errors else "未知错误"
    _last.update(ok=False, at=time.time(), error=detail)
    log.error("TTS 失败 voice=%s chars=%d：%s", voice, len(text), detail)
    raise TTSError(f"语音合成失败：{detail}", code="tts_failed", status=502)


_last = {"ok": None, "at": None, "error": None, "provider": None}

def status() -> dict:
    """真实状态：configured=组件在；verified=本次运行真实合成成功过。禁止恒真 ready。"""
    return {"provider": "ai" if config.AI_API_KEY else "edge-tts",
            "fallback": "edge-tts" if config.AI_API_KEY else None,
            "ai_model": (_last.get("ai_model") or config.AI_TTS_MODEL) if config.AI_API_KEY else None,
            "ai_models": config.AI_TTS_MODELS if config.AI_API_KEY else None,
            "configured": dependency_available() or bool(config.AI_API_KEY),
            "ready": dependency_available() or bool(config.AI_API_KEY),
            "dependency_available": dependency_available(),
            "verified": _last["ok"] is True, "last_ok": _last["ok"],
            "last_at": _last["at"], "last_error": _last["error"],
            "last_provider": _last["provider"],
            "cache": cache_stats()}

def cache_stats() -> dict:
    with _cache_lock:
        return {"items": len(_cache), "max_items": config.TTS_CACHE_MAX}
