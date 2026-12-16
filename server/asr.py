# -*- coding: utf-8 -*-
"""本机语音识别：faster-whisper（CTranslate2, CPU int8），支持粤 / 普 / 英与自动语言检测。

要点（实测依据见 docs/FEASIBILITY.md）：
- 模型在服务启动时后台预加载；未就绪时请求会等待（最多 ECHOWAY_ASR_WAIT_SEC 秒）；
- 同一时刻只跑一个 transcribe（线程锁串行），避免 8 核 CPU 上互相抢占；
- 请求 language=yue：small/base/medium 没有粤语 token（传 yue 会输出空串且极慢），
  因此自动映射为 zh 并配合粤语提示词；large-v3 系列才真正传 yue；
  返回时若请求 yue 且检测为中文，language 记为 yue（契约要求）；
- 中文输出用 opencc t2s 统一转简体（「各位同學」→「各位同学」，「嚟/嘅/哋」保留）；
- 音频通过 BytesIO 直接交给 faster-whisper（PyAV 解码 webm/opus、mp3、wav、m4a、ogg），不落盘；
- 固定 VAD 过滤静音，避免静音段幻觉（实测 2s 静音返回空串）。
"""
from __future__ import annotations

import io
import logging
import threading
import time

from . import config

# 必须在导入 faster_whisper 之前完成 HF 镜像探测
config.ensure_hf_endpoint()

from faster_whisper import WhisperModel  # noqa: E402

try:  # PyAV 解码错误类型（faster-whisper 依赖 av）
    from av.error import FFmpegError  # type: ignore
except Exception:  # pragma: no cover
    FFmpegError = Exception  # type: ignore

log = logging.getLogger("echoway.asr")

ALLOWED_LANGUAGES = ("auto", "yue", "zh", "en")
# 真正带粤语 token 的模型（large-v3 系列）；其余模型请求 yue 时映射为 zh
_YUE_TOKEN_MODELS = ("large-v3", "large-v3-turbo", "turbo", "large")


class ASRError(RuntimeError):
    """ASR 失败：code/message/status 供路由层转成契约 JSON 错误。"""

    def __init__(self, message: str, code: str = "asr_failed", status: int = 500):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


# 粤语提示词：引导 Whisper 保留粤语口语词与英文术语、输出简体与标点。
# 仅当请求显式指定 zh / yue 时使用（auto 不注入，避免干扰语言检测）。
DEFAULT_ZH_PROMPT = "以下是粤语或普通话课堂的录音，可能夹杂英文术语，请用简体中文和标点符号转录。"


class _State:
    def __init__(self) -> None:
        self.model = None
        self.ready = False
        self.loading = False
        self.load_ms = 0
        self.error: str | None = None
        self.started_at: float | None = None
        self.load_lock = threading.Lock()
        self.transcribe_lock = threading.Lock()  # 串行推理
        self.ready_event = threading.Event()


_state = _State()
_t2s = None
_t2s_checked = False


def _to_simplified(text: str) -> str:
    """繁体 → 简体（可选，opencc 未安装时原样返回）。"""
    global _t2s, _t2s_checked
    if not config.ASR_T2S or not text:
        return text
    if not _t2s_checked:
        _t2s_checked = True
        try:
            from opencc import OpenCC  # type: ignore
            _t2s = OpenCC("t2s")
            log.info("已启用 opencc t2s 繁体→简体转换")
        except Exception as e:  # pragma: no cover
            log.info("opencc 不可用（%s），保留 Whisper 原始输出", e)
            _t2s = None
    if _t2s is None:
        return text
    try:
        return _t2s.convert(text)
    except Exception:  # pragma: no cover
        return text


def supports_yue_token() -> bool:
    """当前模型是否真正支持 language='yue'（仅 large-v3 系列；可用环境变量覆盖）。"""
    raw = config.ASR_YUE_TOKEN
    if raw in ("1", "true", "on", "yes"):
        return True
    if raw in ("0", "false", "off", "no"):
        return False
    name = config.ASR_MODEL.lower()
    return any(k in name for k in _YUE_TOKEN_MODELS)


def _initial_prompt_for(requested: str) -> str | None:
    if requested in ("zh", "yue"):
        return DEFAULT_ZH_PROMPT
    return None


def _load_model() -> None:
    with _state.load_lock:
        if _state.ready or _state.loading:
            return
        _state.loading = True
        _state.started_at = time.time()
        t0 = time.perf_counter()
        try:
            log.info("正在加载 Whisper 模型：%s（device=%s, compute_type=%s, cpu_threads=%s）；若本机无缓存会先从镜像下载约 460MB，首次可能需数分钟到十几分钟…",
                     config.ASR_MODEL, config.ASR_DEVICE, config.ASR_COMPUTE, config.ASR_CPU_THREADS)
            model = WhisperModel(
                config.ASR_MODEL,
                device=config.ASR_DEVICE,
                compute_type=config.ASR_COMPUTE,
                cpu_threads=config.ASR_CPU_THREADS,
                num_workers=1,
            )
            _state.model = model
            _state.ready = True
            _state.error = None
            _state.load_ms = int(round((time.perf_counter() - t0) * 1000))
            log.info("Whisper 模型就绪：%s，加载耗时 %d ms", config.ASR_MODEL, _state.load_ms)
        except Exception as e:  # 模型下载/加载失败：服务仍可启动，ASR 返回可读错误
            _state.error = f"{type(e).__name__}: {e}"
            log.exception("Whisper 模型加载失败：%s", _state.error)
        finally:
            _state.loading = False
            _state.ready_event.set()


def preload() -> None:
    """后台预加载模型（由 FastAPI lifespan 以线程方式调用，不阻塞 /api/health）。"""
    thread = threading.Thread(target=_load_model, name="asr-preload", daemon=True)
    thread.start()


def wait_ready(timeout: float = 240.0) -> bool:
    """等待模型就绪；返回是否可用。"""
    if _state.ready:
        return True
    if _state.error:
        return False
    if not _state.loading and _state.started_at is None:
        # 尚未触发预加载：同步加载
        _load_model()
    else:
        _state.ready_event.wait(timeout)
    return _state.ready


def status() -> dict:
    """供 /api/health 使用，不触发任何加载。"""
    info = {
        "engine": "faster-whisper",
        "model": config.ASR_MODEL,
        "device": config.ASR_DEVICE,
        "compute_type": config.ASR_COMPUTE,
        "ready": bool(_state.ready),
        "loading": bool(_state.loading),
        "load_ms": int(_state.load_ms),
    }
    if _state.error:
        info["error"] = _state.error
    if _state.loading:
        info["loading_ms"] = int((time.time() - (_state.started_at or time.time())) * 1000)
    return info


def _resolve_effective_language(requested: str, detected: str, text: str) -> str:
    """按契约把 Whisper 的检测语言映射为 yue / zh / en。"""
    det = (detected or "").lower()
    if requested == "yue":
        # 请求粤语：检测为中文（zh/yue）→ yue；检测为 en → en；其他保持检测值/回退
        if det in ("zh", "yue"):
            return "yue"
        if det == "en":
            return "en"
        return "yue" if not text else (det or "yue")
    if requested == "zh":
        return "zh" if det in ("zh", "yue", "") else det
    if requested == "en":
        return "en" if det in ("en", "") else det
    # auto：检测到什么返回什么；非 yue/zh/en 的语种归一到 zh（含汉字）或 en
    if det in ("yue", "zh", "en"):
        return det
    has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in text)
    return "zh" if has_cjk else "en"


def transcribe(audio: bytes, language: str = "auto") -> dict:
    """识别一段音频，返回契约里的 asr 结构（不含外层 id）。"""
    language = (language or "auto").strip().lower()
    if language not in ALLOWED_LANGUAGES:
        raise ASRError(f"不支持的语言参数：{language}（可选 auto / yue / zh / en）",
                       code="invalid_language", status=400)
    if not audio:
        raise ASRError("音频为空", code="empty_audio", status=400)

    if not wait_ready(float(config.ASR_WAIT_SEC)):
        detail = _state.error or "模型尚未就绪"
        raise ASRError(f"语音识别模型未就绪：{detail}", code="asr_not_ready", status=503)
    model = _state.model
    assert model is not None

    requested = "auto" if language == "auto" else language
    if requested == "yue":
        whisper_lang: str | None = "yue" if supports_yue_token() else "zh"
    elif requested in ("zh", "en"):
        whisper_lang = requested
    else:
        whisper_lang = None

    prompt = _initial_prompt_for(requested)
    t0 = time.perf_counter()
    try:
        with _state.transcribe_lock:
            segments_iter, info = model.transcribe(
                io.BytesIO(audio),
                language=whisper_lang,
                beam_size=config.ASR_BEAM_SIZE,
                vad_filter=config.ASR_VAD,
                vad_parameters=dict(min_silence_duration_ms=500, speech_pad_ms=200) if config.ASR_VAD else None,
                condition_on_previous_text=False,
                initial_prompt=prompt,
            )
            raw_segments = []
            for seg in segments_iter:
                raw_segments.append({
                    "text": _to_simplified((seg.text or "").strip()),
                    "start": round(float(seg.start), 2),
                    "end": round(float(seg.end), 2),
                    "raw": seg.text or "",
                })
    except (FFmpegError, ValueError) as e:
        log.warning("音频解码失败：%s: %s", type(e).__name__, e)
        raise ASRError(f"无法解码音频（支持 webm/opus、mp3、wav、m4a、ogg）：{e}",
                       code="invalid_audio", status=400)
    except Exception as e:
        log.exception("ASR 推理失败")
        raise ASRError(f"语音识别失败：{type(e).__name__}: {e}", code="asr_failed", status=500)

    asr_ms = int(round((time.perf_counter() - t0) * 1000))
    # 主文本：按原始分段拼接后统一去空白（保留英文词间空格；中文无空格）
    raw_text = "".join(s.pop("raw") for s in raw_segments)
    raw_text = " ".join(raw_text.split())
    text = _to_simplified(raw_text).strip()
    segments = [{"text": s["text"], "start": s["start"], "end": s["end"]}
                for s in raw_segments if s["text"]]

    detected = (getattr(info, "language", "") or "").lower()
    eff_lang = _resolve_effective_language(requested, detected, text)
    duration_ms = int(round(float(getattr(info, "duration", 0.0) or 0.0) * 1000))
    prob = round(float(getattr(info, "language_probability", 0.0) or 0.0), 3)
    log.info("ASR 完成：请求=%s 检测=%s(%.3f) 生效=%s 时长=%dms 耗时=%dms 文本=%d 字",
             requested, detected or "?", prob, eff_lang, duration_ms, asr_ms, len(text))
    return {
        "text": text,
        "language": eff_lang,
        "language_probability": prob,
        "duration_ms": duration_ms,
        "asr_ms": asr_ms,
        "segments": segments,
    }
