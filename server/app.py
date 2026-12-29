# -*- coding: utf-8 -*-
"""EchoWay FastAPI 应用：路由、错误契约、静态资源与启动预加载。

契约见 docs/API.md（v1）：
  GET  /api/health
  POST /api/asr
  POST /api/translate
  POST /api/tts
  POST /api/utterance
  GET  /api/audio/{id}
  POST /api/image/translate
  GET  /                 -> web/index.html（web/ 可能为空，容错）
  GET  /assets/...       -> web/ 下静态文件
  GET  /api/examples     -> 示例清单（仅 ECHOWAY_EXAMPLES=1 时有内容）
  GET  /samples/...      -> 示例包（仅 ECHOWAY_EXAMPLES=1 时挂载）
"""
from __future__ import annotations

import logging
import os
import re
import sys
import time
import uuid
from contextlib import asynccontextmanager

# Windows 下重定向日志文件时默认 GBK，统一 UTF-8
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except Exception:
        pass

# 日志必须早于 config 导入（config 导入即探测 HF 镜像并打日志）
logging.basicConfig(
    level=getattr(logging, os.environ.get("ECHOWAY_LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    datefmt="%H:%M:%S",
    force=True,
)

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import asr, audio_store, config, ocr, translate, tts

log = logging.getLogger("echoway.app")


# ---------------------------------------------------------------------------
# 契约错误
# ---------------------------------------------------------------------------
class APIError(Exception):
    """业务错误：统一输出 {"error": {"code", "message"}}。"""

    def __init__(self, code: str, message: str, status: int = 400,
                 headers: dict[str, str] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.headers = headers or {}


def _error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


# ---------------------------------------------------------------------------
# Lifespan：启动时后台预加载模型（不阻塞 /api/health）
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("EchoWay %s 启动：ASR 模型=%s（%s/%s），翻译主提供方=%s，本地回退=%s，ASR 提示词/VAD=%s",
             config.VERSION, config.ASR_MODEL, config.ASR_DEVICE, config.ASR_COMPUTE,
             config.TRANSLATE_PROVIDER, config.LOCAL_TRANSLATE, config.ASR_VAD)
    asr.preload()                 # faster-whisper 后台加载
    ocr.preload()                 # RapidOCR 后台初始化
    translate.preload_local(background=True)  # Marian 本地回退（仅 auto/on；失败只记录）
    yield
    log.info("EchoWay 已停止")


app = FastAPI(
    title="EchoWay API",
    version=config.VERSION,
    description="一路同声 EchoWay · 粤 · 普 · 英 实时同传与无障碍字幕助手（本机 ASR / 翻译 / TTS / OCR）",
    lifespan=lifespan,
)

# CORS 收口：默认仅本机来源（ECHOWAY_CORS_ORIGINS 可扩），禁止通配。
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-EchoWay-Token"],
    expose_headers=["X-TTS-Ms", "X-TTS-Voice", "X-TTS-Cached"],
)

# ---------------------------------------------------------------------------
# 访问令牌 + 限流 + 安全响应头（/api/*；health 豁免以便探活）
# ---------------------------------------------------------------------------
import collections as _collections
import hmac as _hmac

_rate_buckets: dict[str, _collections.deque] = {}


@app.middleware("http")
async def _guard(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and path != "/api/health":
        if config.ACCESS_TOKEN:
            supplied = (request.headers.get("x-echoway-token", "")
                        or request.headers.get("authorization", "").removeprefix("Bearer ").strip())
            if not _hmac.compare_digest(supplied, config.ACCESS_TOKEN):
                return _error_response(401, "unauthorized", "缺少或错误的访问令牌")
        limit = config.RATE_LIMIT_PER_MIN
        if limit > 0:
            ip = request.client.host if request.client else "unknown"
            now = time.monotonic()
            bucket = _rate_buckets.setdefault(ip, _collections.deque())
            while bucket and bucket[0] < now - 60:
                bucket.popleft()
            if len(bucket) >= limit:
                resp = _error_response(429, "rate_limited", "请求过于频繁，请稍后再试")
                resp.headers["Retry-After"] = "30"
                return resp
            bucket.append(now)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    return response


# ---------------------------------------------------------------------------
# 异常处理器：所有错误都返回 {"error": {"code", "message"}}
# ---------------------------------------------------------------------------
@app.exception_handler(APIError)
async def _handle_api_error(request: Request, exc: APIError):
    resp = _error_response(exc.status, exc.code, exc.message)
    if exc.headers:
        resp.headers.update(exc.headers)
    return resp


@app.exception_handler(StarletteHTTPException)
async def _handle_http_error(request: Request, exc: StarletteHTTPException):
    code_map = {404: "not_found", 405: "method_not_allowed", 413: "payload_too_large"}
    code = code_map.get(exc.status_code, "http_error")
    detail = exc.detail if isinstance(exc.detail, str) else "请求失败"
    if exc.status_code == 404:
        detail = "资源不存在：" + request.url.path
    return _error_response(exc.status_code, code, detail)


@app.exception_handler(RequestValidationError)
async def _handle_validation_error(request: Request, exc: RequestValidationError):
    parts: list[str] = []
    for err in exc.errors()[:6]:
        loc = ".".join(str(x) for x in err.get("loc", []) if x not in ("body", "query", "path"))
        msg = str(err.get("msg", "参数错误"))
        parts.append(f"{loc or '请求'}: {msg}")
    message = "请求参数错误：" + "；".join(parts) if parts else "请求参数错误"
    log.warning("请求校验失败 %s %s：%s", request.method, request.url.path, message)
    return _error_response(422, "invalid_request", message[:400])


@app.exception_handler(Exception)
async def _handle_unexpected_error(request: Request, exc: Exception):
    log.exception("未处理异常 %s %s", request.method, request.url.path)
    return _error_response(500, "internal_error", "服务内部错误，请稍后重试（详情见服务端日志）")


# ---------------------------------------------------------------------------
# 请求模型与通用工具
# ---------------------------------------------------------------------------
class TranslateRequest(BaseModel):
    text: str = ""
    source: str = "auto"
    targets: list[str] | None = None


class TTSRequest(BaseModel):
    text: str = ""
    lang: str | None = None
    voice: str | None = None
    rate: str | None = None


def _new_id(prefix: str) -> str:
    """生成形如 u_7f3a2c / i_91be20 的请求 id（无音频可存时使用）。"""
    return f"{prefix}{uuid.uuid4().hex[:6]}"


async def _read_upload(file: UploadFile, max_bytes: int, what: str,
                       too_large_code: str) -> bytes:
    """读取上传文件并校验大小（空文件 / 超限 → 契约错误）。"""
    try:
        data = await file.read(max_bytes + 1)
    except Exception as e:
        raise APIError("upload_failed", f"读取{what}失败：{type(e).__name__}: {e}", 400)
    if not data:
        raise APIError("empty_" + ("audio" if "音频" in what else "image"),
                       f"{what}为空，请重新录制或选择文件", 400)
    if len(data) > max_bytes:
        mb = max_bytes // (1024 * 1024)
        raise APIError(too_large_code, f"{what}过大：超过 {mb}MB 上限，请压缩后重试", 413)
    return data


def _parse_targets(raw: str | None) -> list[str] | None:
    """解析逗号分隔的 targets（en,zh）；空/auto 返回 None 表示自动。"""
    if raw is None:
        return None
    cleaned = raw.strip().lower()
    if not cleaned or cleaned == "auto":
        return None
    out: list[str] = []
    for part in cleaned.split(","):
        p = part.strip()
        if not p:
            continue
        if p not in translate.TARGET_LANGS:
            raise APIError("invalid_targets", f"不支持的 targets：{p}（可选 en / zh，逗号分隔）", 400)
        if p not in out:
            out.append(p)
    return out or None


def _default_targets(source_lang: str) -> list[str]:
    """自动 targets：中文（含粤语）→ en；en → zh；其它 → en。"""
    return ["zh"] if source_lang == "en" else ["en"]


def _validate_source(source: str | None) -> str:
    s = (source or "auto").strip().lower() or "auto"
    if s not in ("auto", "yue", "zh", "en"):
        raise APIError("invalid_language",
                       f"不支持的 source：{source}（可选 auto / yue / zh / en）", 400)
    return s


def _validate_my_lang(my_lang: str | None) -> str:
    """校验 my_lang（yue|zh|en|off|空）；返回规范化值（空 → ""）。"""
    m = (my_lang or "").strip().lower()
    if m in ("", "off", "none", "false", "0"):
        return ""
    if m not in ("yue", "zh", "en"):
        raise APIError("invalid_my_lang",
                       f"不支持的 my_lang：{my_lang}（可选 yue / zh / en / off）", 400)
    return m


def _validate_voice(voice: str | None) -> str:
    v = (voice or "").strip()
    if v and v not in config.VOICE_IDS:
        raise APIError("invalid_voice", f"未知音色：{v}（可选音色见 /api/health 的 voices）", 400)
    return v


def _join_tts_text(parts: list[str], lang: str) -> str:
    """把若干行译文拼成一段适合朗读的文本（英文用句点、中文用句号）。"""
    clean: list[str] = []
    for p in parts:
        p = (p or "").strip()
        if not p:
            continue
        if lang == "en":
            p = p.rstrip(" .!?;,")
        else:
            p = p.rstrip("。！？；，、,.!?; ")
        if p:
            clean.append(p)
    if not clean:
        return ""
    if lang == "en":
        return ". ".join(clean) + "."
    return "。".join(clean) + "。"


# ---------------------------------------------------------------------------
# GET /api/health —— 必须秒回：只读状态，不触发任何模型加载
# ---------------------------------------------------------------------------
@app.get("/api/health")
async def api_health():
    local = translate.local_status()
    order = translate.provider_order()
    return {
        "status": "ok",
        "name": config.NAME,
        "version": config.VERSION,
        "asr": asr.status(),
        "translate": {**translate.status(),
            "mymemory_email": bool(config.MYMEMORY_EMAIL),
            "opendev": translate.opendev_status(),
            "local": local,
        },
        "tts": tts.status(),
        "ocr": ocr.status(),
        "voices": config.VOICES,
        "limits": {
            "max_audio_mb": config.MAX_AUDIO_MB,
            "max_image_mb": config.MAX_IMAGE_MB,
            "max_text_chars": config.MAX_TEXT_CHARS,
        },
        "audio_cache": audio_store.store.stats(),
        "examples_enabled": config.EXAMPLES_ENABLED,
        "auth_required": bool(config.ACCESS_TOKEN),
    }


# ---------------------------------------------------------------------------
# POST /api/asr
# ---------------------------------------------------------------------------
@app.post("/api/asr")
async def api_asr(audio: UploadFile = File(...), language: str = Form("auto")):
    lang = (language or "auto").strip().lower() or "auto"
    if lang not in asr.ALLOWED_LANGUAGES:
        raise APIError("invalid_language",
                       f"不支持的语言参数：{language}（可选 auto / yue / zh / en）", 400)
    data = await _read_upload(audio, config.MAX_AUDIO_BYTES, "音频", "audio_too_large")
    try:
        result = await run_in_threadpool(asr.transcribe, data, lang)
    except asr.ASRError as e:
        raise APIError(e.code, e.message, e.status)
    log.info("ASR 请求完成 language=%s → %s，%dms（音频 %d 字节，识别 %dms）",
             lang, result["language"], result["asr_ms"], len(data), result["asr_ms"])
    return result


# ---------------------------------------------------------------------------
# POST /api/translate
# ---------------------------------------------------------------------------
@app.post("/api/translate")
async def api_translate(req: TranslateRequest):
    text = (req.text or "").strip()
    if not text:
        raise APIError("empty_text", "文本不能为空", 400)
    if len(text) > config.MAX_TEXT_CHARS:
        raise APIError("text_too_long",
                       f"文本过长：{len(text)} 字符，上限 {config.MAX_TEXT_CHARS} 字符", 400)
    source_arg = _validate_source(req.source)
    source = translate.detect_lang(text) if source_arg == "auto" else source_arg

    targets: list[str] = []
    for t in (req.targets or []):
        tt = str(t).strip().lower()
        if tt not in translate.TARGET_LANGS:
            raise APIError("invalid_targets", f"不支持的 targets：{t}（可选 en / zh）", 400)
        if tt not in targets:
            targets.append(tt)
    if not targets:
        targets = _default_targets(source)

    t0 = time.perf_counter()
    src_c = translate.canonical_lang(source)
    translations: dict[str, dict] = {}
    for tgt in targets:
        if translate.canonical_lang(tgt) == src_c:
            # 同语系（yue↔zh、zh→zh、en→en）：原样返回
            translations[tgt] = {"text": text, "ms": 0, "provider": "passthrough"}
            continue
        try:
            translations[tgt] = await run_in_threadpool(translate.translate_text, text, source, tgt)
        except translate.TranslateError as e:
            raise APIError(e.code, e.message, e.status)
    total_ms = int(round((time.perf_counter() - t0) * 1000))
    log.info("翻译请求完成 source=%s targets=%s %d 字符 → %dms", source, targets, len(text), total_ms)
    return {"source": source, "translations": translations, "total_ms": total_ms}


# ---------------------------------------------------------------------------
# POST /api/tts
# ---------------------------------------------------------------------------
@app.post("/api/tts")
async def api_tts(req: TTSRequest):
    text = (req.text or "").strip()
    if not text:
        raise APIError("empty_text", "朗读文本不能为空", 400)
    if len(text) > config.MAX_TEXT_CHARS:
        raise APIError("text_too_long",
                       f"朗读文本过长：{len(text)} 字符，上限 {config.MAX_TEXT_CHARS} 字符", 400)
    try:
        res = await tts.synthesize(text, req.lang, req.voice, req.rate)
    except tts.TTSError as e:
        raise APIError(e.code, e.message, e.status)
    return Response(
        content=res["data"],
        media_type="audio/mpeg",
        headers={
            "X-TTS-Ms": str(res["ms"]),
            "X-TTS-Voice": res["voice"],
            "X-TTS-Cached": "1" if res["cached"] else "0",
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------------------------
# POST /api/utterance —— 实时同传主接口：ASR → 翻译 → TTS（一次往返）
# ---------------------------------------------------------------------------
@app.post("/api/utterance")
async def api_utterance(
    audio: UploadFile = File(...),
    source: str = Form("auto"),
    my_lang: str = Form(""),
    voice: str = Form(""),
    targets: str = Form(""),
    rate: str = Form(""),
):
    t0 = time.perf_counter()
    source_arg = _validate_source(source)
    my = _validate_my_lang(my_lang)
    voice_arg = _validate_voice(voice)
    req_targets = _parse_targets(targets)

    data = await _read_upload(audio, config.MAX_AUDIO_BYTES, "音频", "audio_too_large")

    # 1) ASR
    try:
        asr_res = await run_in_threadpool(asr.transcribe, data, source_arg)
    except asr.ASRError as e:
        raise APIError(e.code, e.message, e.status)

    text = asr_res["text"]
    asr_lang = asr_res["language"]
    if asr_lang not in ("yue", "zh", "en"):
        asr_lang = translate.detect_lang(text) if text else "zh"

    translations: dict[str, dict] = {}
    tts_obj: dict | None = None
    tts_error: str | None = None
    audio_id: str | None = None

    # 文本为空（静音/无语音）：直接返回，前端忽略
    if not text:
        total_ms = int(round((time.perf_counter() - t0) * 1000))
        log.info("同传请求完成（静音/空文本）：ASR %dms，总 %dms", asr_res["asr_ms"], total_ms)
        return {
            "id": _new_id("u_"),
            "asr": asr_res,
            "translations": {},
            "tts": None,
            "total_ms": total_ms,
        }

    # 2) 翻译（每个 target 独立失败，不阻塞 ASR 结果）
    src_c = translate.canonical_lang(asr_lang)
    target_list = req_targets or _default_targets(asr_lang)

    async def _translate_target(tgt: str) -> tuple[str, dict]:
        if translate.canonical_lang(tgt) == src_c:
            return tgt, {"text": text, "ms": 0, "provider": "passthrough"}
        try:
            return tgt, await run_in_threadpool(translate.translate_text, text, asr_lang, tgt)
        except translate.TranslateError as e:
            log.warning("同传翻译失败 target=%s：%s", tgt, e.message)
            return tgt, {"text": None, "error": e.message, "ms": 0}
        except Exception as e:  # 兜底
            log.exception("同传翻译异常 target=%s", tgt)
            return tgt, {"text": None, "error": f"{type(e).__name__}: {e}", "ms": 0}

    for tgt in target_list:
        k, v = await _translate_target(tgt)
        translations[k] = v

    # 3) TTS：源语与 my_lang 同属中文（含相同）读原文；否则读目标语言译文
    if my:
        my_c = translate.canonical_lang(my)
        read_lang = my
        read_text: str | None = None
        # 组装朗读文本
        if my_c == src_c:
            read_text = text
        else:
            trans = translations.get(my)
            if trans is None:
                # 例如 my_lang=zh 但 targets 只含 en：自动补一个目标
                trans = translations.get(my_c)
            if trans is None and my_c not in target_list:
                k, v = await _translate_target(my_c)
                translations[k] = v
                trans = v
            if trans is not None and trans.get("text"):
                read_text = str(trans["text"])
            else:
                detail = (trans or {}).get("error") if isinstance(trans, dict) else None
                tts_error = "翻译失败，无法朗读译文" + (f"：{detail}" if detail else "")

        if read_text is not None:
            read_text = read_text.strip()
            if not read_text:
                tts_error = "朗读文本为空，跳过语音合成"
            else:
                if len(read_text) > config.MAX_TEXT_CHARS:
                    read_text = read_text[:config.MAX_TEXT_CHARS]
                try:
                    res = await tts.synthesize(read_text, read_lang, voice_arg or None, rate)
                    audio_id = audio_store.store.put(res["data"], "u_")
                    tts_obj = {
                        "lang": read_lang,
                        "voice": res["voice"],
                        "ms": res["ms"],
                        "audio_url": f"/api/audio/{audio_id}",
                        "text": read_text,
                    }
                except tts.TTSError as e:
                    log.warning("同传 TTS 失败（不阻塞字幕）：%s", e.message)
                    tts_error = e.message
                except Exception as e:  # 兜底：TTS 绝不阻塞整条请求
                    log.exception("同传 TTS 异常")
                    tts_error = f"语音合成异常：{type(e).__name__}: {e}"

    total_ms = int(round((time.perf_counter() - t0) * 1000))
    uid = _new_id("u_") if audio_id is None else audio_id
    body: dict = {
        "id": uid,
        "asr": asr_res,
        "translations": translations,
        "tts": tts_obj,
        "total_ms": total_ms,
    }
    if tts_error:
        body["tts_error"] = tts_error
    log.info("同传请求完成：ASR %dms，%s → %s，翻译 %s，TTS %s，总 %dms",
             asr_res["asr_ms"], asr_lang, target_list,
             {k: (v.get("ms") if v.get("text") is not None else "fail") for k, v in translations.items()},
             (f"{tts_obj['ms']}ms/{tts_obj['voice']}" if tts_obj else (tts_error or "off")),
             total_ms)
    return body


# ---------------------------------------------------------------------------
# GET /api/audio/{id} —— 读取内存缓存中的 TTS 音频（保留 20 分钟）
# ---------------------------------------------------------------------------
_AUDIO_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{3,48}$")


@app.get("/api/audio/{audio_id}")
async def api_audio(audio_id: str):
    if not _AUDIO_ID_RE.match(audio_id):
        raise APIError("audio_not_found", "音频不存在或已过期", 404)
    try:
        data = audio_store.store.get(audio_id)
    except audio_store.AudioNotFound:
        raise APIError("audio_not_found",
                       f"音频不存在或已过期（内存缓存保留 {int(config.AUDIO_TTL_SEC // 60)} 分钟）", 404)
    return Response(content=data, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------------------
# POST /api/image/translate —— 拍照翻译：OCR → 逐行翻译 → 朗读
# ---------------------------------------------------------------------------
@app.post("/api/image/translate")
async def api_image_translate(
    image: UploadFile = File(...),
    my_lang: str = Form(""),
    targets: str = Form(""),
    voice: str = Form(""),
    rate: str = Form(""),
):
    t0 = time.perf_counter()
    my = _validate_my_lang(my_lang)
    voice_arg = _validate_voice(voice)
    req_targets = _parse_targets(targets)

    data = await _read_upload(image, config.MAX_IMAGE_BYTES, "图片", "image_too_large")

    # 1) OCR（本机 RapidOCR）
    try:
        ocr_res = await run_in_threadpool(ocr.recognize, data)
    except ocr.OCRError as e:
        raise APIError(e.code, e.message, e.status)

    ocr_lines: list[dict] = ocr_res["lines"]
    if not ocr_lines:
        raise APIError("ocr_no_text",
                       "未在图片中识别到文字，请换一张更清晰、文字更大的图片重试", 422)

    source_lang = ocr.detect_source_lang(ocr_lines)
    if req_targets:
        target_list = req_targets
    elif source_lang == "zh":
        target_list = ["en"]
    elif source_lang == "en":
        target_list = ["zh"]
    else:
        target_list = ["en", "zh"]

    # 2) 逐行翻译：行本身已是目标语言（或无字母，如 $12）→ 原样返回
    t_tr = time.perf_counter()
    line_translations: list[dict[str, dict]] = [dict() for _ in ocr_lines]
    jobs_by_tgt: dict[str, list[tuple[int, str, str]]] = {}  # target -> [(line_idx, text, line_lang)]
    for li, ln in enumerate(ocr_lines):
        ll = translate.detect_line_lang(ln["source"])
        for tgt in target_list:
            tc = translate.canonical_lang(tgt)
            if ll == "neutral" or ll == tc:
                line_translations[li][tgt] = {"text": ln["source"], "ms": 0, "provider": "passthrough"}
            else:
                jobs_by_tgt.setdefault(tgt, []).append((li, ln["source"], ll))

    # 按目标语言分组批量翻译（OpenDev 可用时一次请求翻全部行；否则内部并行逐条调用）
    for tgt, jobs in jobs_by_tgt.items():
        src_lang = translate.canonical_lang(jobs[0][2]) if jobs else "zh"
        results = translate.translate_many([t for _, t, _ in jobs], src_lang, tgt)
        for (li, _text, _ll), res in zip(jobs, results):
            if not res.get("text"):
                log.warning("图片行翻译失败（第 %d 行 %s→%s）：%s", li + 1, src_lang, tgt, res.get("error", "未知错误"))
            line_translations[li][tgt] = res
    translate_ms = int(round((time.perf_counter() - t_tr) * 1000))

    # 保持 target_list 顺序
    lines_out: list[dict] = []
    for li, ln in enumerate(ocr_lines):
        trs = line_translations[li]
        lines_out.append({
            "source": ln["source"],
            "box": ln["box"],
            "score": ln["score"],
            "translations": {tgt: trs[tgt] for tgt in target_list if tgt in trs},
        })

    # 3) TTS：按「我的收听语言」朗读（与实时同传、逐行点读同一语义）：
    #    - my_lang='en' → 读英文（有英文译文读译文，没有则读英文原文）
    #    - my_lang='zh'/'yue' → 读中文（有中文译文读译文，没有则读中文原文；yue 用粤语音色）
    #    例：中文菜单 + my_lang=zh → 读中文原文（不是英文译文）；英文告示 + my_lang=en → 读英文原文。
    #    若某行既无该语言译文、源语又不是该语言，则回退到主译文，避免漏读。
    tts_obj: dict | None = None
    tts_error: str | None = None
    audio_id: str | None = None
    if my:
        read_lang = "yue" if my == "yue" else my
        base_lang = "zh" if read_lang == "yue" else read_lang
        primary = target_list[0]
        parts: list[str] = []
        for li, ln in enumerate(ocr_lines):
            tr = line_translations[li].get(base_lang)
            if tr and tr.get("text"):
                parts.append(str(tr["text"]))
                continue
            ll = translate.detect_line_lang(ln["source"])
            if ll in (base_lang, "neutral"):
                parts.append(ln["source"])
                continue
            fb = line_translations[li].get(primary)
            if fb and fb.get("text"):
                parts.append(str(fb["text"]))
        read_text = _join_tts_text(parts, read_lang)
        if not read_text:
            tts_error = "翻译失败，无法朗读译文"
        else:
            if len(read_text) > 300:
                read_text = read_text[:300].rstrip()
            try:
                # 显式音色仅在与朗读语言匹配时采用；否则用朗读语言的默认音色
                # （例如 my_lang=yue 但主译文是英文时，不能拿粤语音色去念英文）
                v_arg = voice_arg or None
                if v_arg and config.VOICE_MAP[v_arg]["lang"] != read_lang:
                    log.info("图片翻译：忽略与朗读语言(%s)不匹配的音色 %s，改用默认音色",
                             read_lang, v_arg)
                    v_arg = None
                res = await tts.synthesize(read_text, read_lang, v_arg, rate)
                audio_id = audio_store.store.put(res["data"], "i_")
                tts_obj = {
                    "lang": read_lang,
                    "voice": res["voice"],
                    "ms": res["ms"],
                    "audio_url": f"/api/audio/{audio_id}",
                    "text": read_text,
                }
            except tts.TTSError as e:
                log.warning("图片翻译 TTS 失败（不阻塞译文）：%s", e.message)
                tts_error = e.message
            except Exception as e:
                log.exception("图片翻译 TTS 异常")
                tts_error = f"语音合成异常：{type(e).__name__}: {e}"

    total_ms = int(round((time.perf_counter() - t0) * 1000))
    iid = _new_id("i_") if audio_id is None else audio_id
    body: dict = {
        "id": iid,
        "width": ocr_res["width"],
        "height": ocr_res["height"],
        "source_lang": source_lang,
        "ocr_ms": ocr_res["ocr_ms"],
        "translate_ms": translate_ms,
        "lines": lines_out,
        "tts": tts_obj,
        "total_ms": total_ms,
    }
    if tts_error:
        body["tts_error"] = tts_error
    log.info("图片翻译完成：%dx%d source=%s targets=%s %d 行 OCR %dms 翻译 %dms TTS %s 总 %dms",
             ocr_res["width"], ocr_res["height"], source_lang, target_list, len(lines_out),
             ocr_res["ocr_ms"], translate_ms,
             (f"{tts_obj['ms']}ms/{tts_obj['voice']}" if tts_obj else (tts_error or "off")),
             total_ms)
    return body


# ---------------------------------------------------------------------------
# GET /api/examples —— 示例清单（示例数据与程序分离；正式版默认关闭）
# ---------------------------------------------------------------------------
_EXAMPLE_MANIFEST = {
    "audio": [
        {"key": "yue", "label": "粤语课堂", "source": "yue", "url": "/samples/lecture_yue.mp3", "filename": "lecture_yue.mp3", "meta": "粤→英"},
        {"key": "zh", "label": "普通话课堂", "source": "zh", "url": "/samples/lecture_zh.mp3", "filename": "lecture_zh.mp3", "meta": "普→英"},
        {"key": "en", "label": "English lecture", "source": "en", "url": "/samples/lecture_en.mp3", "filename": "lecture_en.mp3", "meta": "EN→中"},
        {"key": "mixed", "label": "中英混说", "source": "auto", "url": "/samples/lecture_mixed.mp3", "filename": "lecture_mixed.mp3", "meta": "粤+术语 · 自动"},
    ],
    "photo": [
        {"key": "menu", "label": "茶餐厅菜单", "url": "/samples/menu_zh.png", "filename": "menu_zh.png", "meta": "中文 → English"},
        {"key": "notice", "label": "English notice", "url": "/samples/notice_en.png", "filename": "notice_en.png", "meta": "English → 中文"},
    ],
}


@app.get("/api/examples")
async def api_examples():
    if not config.EXAMPLES_ENABLED:
        return {"enabled": False, "audio": [], "photo": []}
    return {"enabled": True, **_EXAMPLE_MANIFEST}


# ---------------------------------------------------------------------------
# /api/* 兜底：方法不允许 → 405 JSON；路径不存在 → 404 JSON。
# 说明：根路径挂载了 StaticFiles("/")，它会对任意路径"完整匹配"，
# 若不先注册该兜底路由，GET /api/asr 之类会落进静态目录返回 404 而非 405。
# ---------------------------------------------------------------------------
_API_VERBS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]


@app.api_route("/api/{rest:path}", methods=_API_VERBS, include_in_schema=False)
async def _api_fallback(request: Request, rest: str):
    path = "/api/" + rest
    allowed: set[str] = set()
    for route in app.routes:
        r_path = getattr(route, "path", None)
        r_methods = getattr(route, "methods", None)
        if r_path == path and r_methods:
            allowed |= set(r_methods)
    if allowed:
        allow_list = sorted(allowed - {"HEAD", "OPTIONS"})
        raise APIError(
            "method_not_allowed",
            f"该接口不支持 {request.method} 方法（允许：{', '.join(allow_list)}）",
            405,
            headers={"Allow": ", ".join(sorted(allowed))},
        )
    raise APIError("not_found", f"资源不存在：{path}", 404)


# ---------------------------------------------------------------------------
# 静态资源：/ -> web/index.html；/assets/... -> web/；/samples/... -> samples/
# 注意：根挂载必须最后注册（API 路由优先匹配）。
# ---------------------------------------------------------------------------
_PLACEHOLDER_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>EchoWay · 后端已就绪</title>
<style>body{font-family:system-ui,'Microsoft YaHei',sans-serif;background:#faf6ee;color:#2c2118;
display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0}
.card{max-width:620px;padding:36px 44px;background:#fff;border:1px solid #e6dcc8;border-radius:16px;
box-shadow:0 8px 30px rgba(60,40,20,.08)}h1{margin:0 0 12px;font-size:24px}code{background:#f4efe3;
padding:2px 6px;border-radius:6px}a{color:#8e261a}li{margin:6px 0}small{color:#8a7a66}</style></head>
<body><div class="card"><h1>EchoWay 后端已启动</h1>
<p>前端静态目录 <code>web/</code> 尚未就绪（缺少 <code>index.html</code>）。请稍后刷新，或直接访问 API：</p>
<ul><li><a href="/api/health">/api/health</a> — 服务与模型状态</li>
<li><a href="/docs">/docs</a> — OpenAPI 交互文档</li>
</ul>
<p><small>EchoWay v__VERSION__ · 本机 ASR / 翻译 / TTS / OCR</small></p></div></body></html>
"""


@app.get("/", include_in_schema=False)
async def index():
    index_file = config.WEB_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(str(index_file), media_type="text/html; charset=utf-8",
                            headers={"Cache-Control": "no-cache"})
    return HTMLResponse(_PLACEHOLDER_HTML.replace("__VERSION__", config.VERSION), status_code=200)


# /samples/... -> 示例包（仅显式开启示例时挂载，正式版不带写死演示）
if config.EXAMPLES_ENABLED and config.SAMPLES_DIR.is_dir():
    app.mount("/samples", StaticFiles(directory=str(config.SAMPLES_DIR)), name="samples")

# 根挂载兜底：/assets/...、/styles.css、/js/app.js 等全部映射到 web/（html=True 时 / 也可回退 index.html）
app.mount("/", StaticFiles(directory=str(config.WEB_DIR), html=True, check_dir=False), name="web")
