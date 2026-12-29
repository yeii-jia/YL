# -*- coding: utf-8 -*-
"""神经语音合成（edge-tts）：粤语 / 普通话 / English，多音色、可调语速。

- 真实调用 edge-tts 的微软 Edge Neural TTS 端点，流式收集 mp3 字节（全程内存，不落盘）；
- 进程内 LRU 缓存：key = sha256(voice|rate|text)，相同请求 0ms 返回；
- 失败自动重试 2 次（指数退避，默认共 3 次尝试）；最终失败抛 TTSError，由路由层转成可读 JSON 错误（不阻塞字幕）。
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
    """edge-tts 是否已安装（未装时字幕与翻译仍可用，仅朗读不可用）。"""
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
    last_err: Exception | None = None
    async with _semaphore():
        for attempt in range(1, attempts + 1):
            try:
                data = await asyncio.wait_for(
                    _synth_once(text, voice, rate), timeout=config.TTS_TIMEOUT_SEC
                )
                ms = int(round((time.perf_counter() - t0) * 1000))
                _cache_put(key, data)
                log.info("TTS 完成 voice=%s rate=%s chars=%d bytes=%d %dms (第 %d 次尝试)",
                         voice, rate, len(text), len(data), ms, attempt)
                return {"data": data, "ms": ms, "cached": False, "lang": lang,
                        "voice": voice, "rate": rate, "text": text}
            except TTSError as e:  # 明确业务错误（如音频过短），可重试
                last_err = e
                if e.code == "tts_unavailable":
                    break  # 缺少依赖时重试没有意义
            except asyncio.TimeoutError:
                last_err = TTSError(f"语音合成超时（>{config.TTS_TIMEOUT_SEC}s）",
                                    code="tts_failed", status=504)
            except Exception as e:  # 网络/协议异常
                last_err = e
            if attempt < attempts:
                log.warning("TTS 第 %d/%d 次失败：%s: %s，准备重试", attempt, attempts,
                            type(last_err).__name__, last_err)
                await _backoff_sleep(attempt)

    if isinstance(last_err, TTSError) and last_err.code == "tts_unavailable":
        raise last_err

    detail = f"{type(last_err).__name__}: {last_err}" if last_err else "未知错误"
    log.error("TTS 失败 voice=%s chars=%d：%s", voice, len(text), detail)
    raise TTSError(f"语音合成失败（edge-tts）：{detail}", code="tts_failed", status=502)


def cache_stats() -> dict:
    with _cache_lock:
        return {"items": len(_cache), "max_items": config.TTS_CACHE_MAX}
