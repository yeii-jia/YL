# -*- coding: utf-8 -*-
"""EchoWay 后端配置：路径、环境变量、音色表、上限，以及 Hugging Face 镜像自动探测。

本模块在导入时会做一次轻量网络探测：如果 huggingface.co 不可达，则在导入
faster-whisper / huggingface_hub 之前设置 HF_ENDPOINT=https://hf-mirror.com。
（asr.py / translate.py 必须先 `from . import config` 再导入 huggingface 相关库。）
"""
from __future__ import annotations

import logging
import os
import socket
from pathlib import Path

# ---------------------------------------------------------------------------
# 路径
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
SERVER_DIR = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
SAMPLES_DIR = ROOT / "samples"

NAME = "EchoWay"
VERSION = "0.2.0"

logger = logging.getLogger("echoway.config")


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        logger.warning("环境变量 %s=%r 不是整数，使用默认值 %s", name, raw, default)
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw not in ("0", "false", "no", "off", "disable", "disabled")


# ---------------------------------------------------------------------------
# 服务
# ---------------------------------------------------------------------------
HOST = os.environ.get("HOST", "127.0.0.1").strip() or "127.0.0.1"
PORT = _env_int("PORT", 8000)
# 可选访问令牌：设置后 /api/*（health 除外）需带 X-EchoWay-Token 或 Authorization: Bearer。
# 本机单机默认不设；局域网/机构部署必须设置。令牌只从环境变量读取。
ACCESS_TOKEN = os.environ.get("ECHOWAY_ACCESS_TOKEN", "").strip()
# 每 IP 每分钟请求上限（/api/*），0 = 不限流
RATE_LIMIT_PER_MIN = _env_int("ECHOWAY_RATE_LIMIT_PER_MIN", 180)
# 示例数据包开关：正式版默认关闭，示例与程序逻辑分离；演示/验收时显式开启。
EXAMPLES_ENABLED = _env_bool("ECHOWAY_EXAMPLES", False)
# CORS 允许来源（逗号分隔）；默认仅本机来源，禁止通配。
CORS_ORIGINS = [o.strip() for o in os.environ.get(
    "ECHOWAY_CORS_ORIGINS",
    "http://127.0.0.1:8000,http://localhost:8000").split(",") if o.strip()]
LOG_LEVEL = os.environ.get("ECHOWAY_LOG_LEVEL", "INFO").upper()

# ---------------------------------------------------------------------------
# 上限（与 docs/API.md 的 /api/health limits 一致）
# ---------------------------------------------------------------------------
MAX_AUDIO_MB = 25
MAX_IMAGE_MB = 12
MAX_TEXT_CHARS = 1000
MAX_IMAGE_BYTES = MAX_IMAGE_MB * 1024 * 1024
MAX_AUDIO_BYTES = MAX_AUDIO_MB * 1024 * 1024

# TTS 音频内存缓存：默认 10 分钟（600s），到期自动清理，可用环境变量覆盖。
AUDIO_TTL_SEC = _env_int("ECHOWAY_AUDIO_TTL_SEC", 600)
AUDIO_CACHE_MAX = _env_int("ECHOWAY_AUDIO_CACHE_MAX", 400)
TTS_CACHE_TTL_SEC = _env_int("ECHOWAY_TTS_CACHE_TTL_SEC", 3600)
TTS_CACHE_MAX = _env_int("ECHOWAY_TTS_CACHE_MAX", 300)
TRANSLATE_CACHE_TTL_SEC = _env_int("ECHOWAY_TRANSLATE_CACHE_TTL_SEC", 24 * 3600)
TRANSLATE_CACHE_MAX = _env_int("ECHOWAY_TRANSLATE_CACHE_MAX", 3000)

# ---------------------------------------------------------------------------
# ASR（faster-whisper）
# ---------------------------------------------------------------------------
ASR_MODEL = os.environ.get("ECHOWAY_ASR_MODEL", "small").strip() or "small"
ASR_DEVICE = os.environ.get("ECHOWAY_ASR_DEVICE", "cpu").strip() or "cpu"
ASR_COMPUTE = os.environ.get("ECHOWAY_ASR_COMPUTE", "int8").strip() or "int8"
# 0 = 交给 CTranslate2 自动决定；默认 8 物理核（见 docs/FEASIBILITY.md 实测）
ASR_CPU_THREADS = _env_int("ECHOWAY_ASR_CPU_THREADS", 8)
ASR_BEAM_SIZE = _env_int("ECHOWAY_ASR_BEAM_SIZE", 1)  # 课堂短句默认贪心解码降延迟；质量优先可设 5
# 短句场景开启 VAD 可过滤静音、避免静音段幻觉；可用 ECHOWAY_ASR_VAD=0 关闭
ASR_VAD = _env_bool("ECHOWAY_ASR_VAD", True)
# 繁体 → 简体（opencc，可选；未安装或设为 0 则保持 Whisper 原始输出）
ASR_T2S = _env_bool("ECHOWAY_ASR_T2S", True)
# 请求 language=yue 时是否把 "yue" 语言 token 传给 Whisper：auto（仅 large-v3 系列）| 1 | 0
# small/base/medium 没有粤语 token，实测传 yue 输出空串且极慢，因此 auto 下映射为 zh。
ASR_YUE_TOKEN = os.environ.get("ECHOWAY_ASR_YUE_TOKEN", "auto").strip().lower() or "auto"
# 模型未就绪时，ASR 请求最多等待多少秒（预加载线程完成）
ASR_WAIT_SEC = _env_int("ECHOWAY_ASR_WAIT_SEC", 240)

# ---------------------------------------------------------------------------
# 翻译（MyMemory 主 + 本地 Marian/OPUS 回退）
# ---------------------------------------------------------------------------
MYMEMORY_URL = "https://api.mymemory.translated.net/get"
MYMEMORY_EMAIL = os.environ.get("MYMEMORY_EMAIL", "").strip()
MYMEMORY_TIMEOUT_SEC = _env_int("ECHOWAY_MYMEMORY_TIMEOUT_SEC", 12)
MYMEMORY_WORKERS = _env_int("ECHOWAY_MYMEMORY_WORKERS", 3)
# auto（默认：MyMemory → 本地）| mymemory | local（本地 → MyMemory）
TRANSLATE_PROVIDER = os.environ.get("ECHOWAY_TRANSLATE_PROVIDER", "auto").strip().lower() or "auto"
# 本地 Marian 回退（实验性、短词/菜单质量差）——默认关闭。
# 开启方式：
#   ECHOWAY_LOCAL_MT=1                  → 等价 auto：仅使用已下载到本机缓存的模型，不主动下载
#   ECHOWAY_LOCAL_TRANSLATE=auto|on     → auto 同上；on 允许启动时后台下载缺失模型
#   ECHOWAY_TRANSLATE_PROVIDER=local    → 本地优先（若 LOCAL_TRANSLATE=off 则自动按 auto 仅用缓存）
# 保持默认 off：MyMemory 抖动时宁可返回可读错误/原文，也不要给出乱译。
_local_mt_flag = os.environ.get("ECHOWAY_LOCAL_MT", "").strip().lower() in ("1", "true", "on", "yes")
_local_mt_mode = os.environ.get("ECHOWAY_LOCAL_TRANSLATE", "").strip().lower()
if _local_mt_mode in ("off", "auto", "on"):
    LOCAL_TRANSLATE = _local_mt_mode
elif _local_mt_flag:
    LOCAL_TRANSLATE = "auto"
else:
    LOCAL_TRANSLATE = "off"
if TRANSLATE_PROVIDER == "local" and LOCAL_TRANSLATE == "off":
    LOCAL_TRANSLATE = "auto"  # 显式 local 优先时至少允许用本机缓存模型
LOCAL_ZH_EN_MODEL = os.environ.get("ECHOWAY_LOCAL_ZH_EN_MODEL", "Helsinki-NLP/opus-mt-zh-en")
LOCAL_EN_ZH_MODEL = os.environ.get("ECHOWAY_LOCAL_EN_ZH_MODEL", "Helsinki-NLP/opus-mt-en-zh")
LOCAL_TRANSLATE_MAX_CHARS = _env_int("ECHOWAY_LOCAL_TRANSLATE_MAX_CHARS", 400)

# ---------------------------------------------------------------------------
# AI API（OpenAI 兼容）：翻译主提供方 + 朗读主提供方（可选，默认关闭）
# ---------------------------------------------------------------------------
# 业务走 AI API：设置 ECHOWAY_AI_API_KEY 后启用，翻译优先 AI、失败回退 MyMemory；
# 朗读优先 AI 语音合成、失败回退 edge-tts。正式部署填自己的 base_url/key/model。
# 旧变量名 ECHOWAY_OPENDEV_* 继续兼容（赛事 OpenDev 通行证同为 OpenAI 兼容端点）。
# Key 只从环境变量读取，绝不写入仓库/前端/日志。
AI_API_KEY = (os.environ.get("ECHOWAY_AI_API_KEY", "").strip()
              or os.environ.get("ECHOWAY_OPENDEV_API_KEY", "").strip())
AI_BASE_URL = (os.environ.get("ECHOWAY_AI_BASE_URL", "").strip()
               or os.environ.get("ECHOWAY_OPENDEV_BASE_URL", "").strip()
               or "https://api.openai-next.com/v1").rstrip("/")
AI_MODEL = (os.environ.get("ECHOWAY_AI_MODEL", "").strip()
            or os.environ.get("ECHOWAY_OPENDEV_MODEL", "").strip()
            or "gpt-6.3-astra")
AI_TIMEOUT_SEC = _env_int("ECHOWAY_AI_TIMEOUT_SEC",
                          _env_int("ECHOWAY_OPENDEV_TIMEOUT_SEC", 25))
# AI 语音合成模型（OpenAI 兼容 /audio/speech）；音色按语言映射，可用环境变量覆盖。
# OpenDev/Credits 上游单个 TTS 模型会过载/欠费（2026-12-28 实测 tts-1/tts-1-hd
# upstream_rate_limit、qwen3-tts-flash Arrearage），故默认多模型链逐个试，
# 任一成功即用；ECHOWAY_AI_TTS_MODELS 逗号分隔可覆盖整条链。
AI_TTS_MODEL = os.environ.get("ECHOWAY_AI_TTS_MODEL", "tts-1").strip() or "tts-1"
AI_TTS_MODELS = [m.strip() for m in os.environ.get(
    "ECHOWAY_AI_TTS_MODELS", "tts-1,tts-1-hd,qwen3-tts-flash").split(",") if m.strip()]
if AI_TTS_MODEL not in AI_TTS_MODELS:
    AI_TTS_MODELS.insert(0, AI_TTS_MODEL)
AI_TTS_VOICES = {
    "yue": os.environ.get("ECHOWAY_AI_TTS_VOICE_YUE", "alloy").strip() or "alloy",
    "zh": os.environ.get("ECHOWAY_AI_TTS_VOICE_ZH", "alloy").strip() or "alloy",
    "en": os.environ.get("ECHOWAY_AI_TTS_VOICE_EN", "alloy").strip() or "alloy",
}
# qwen3-tts-flash 不认 OpenAI 音色名，按语言给其自有音色（Cherry/Ethan/Serena）
AI_TTS_QWEN_VOICES = {"yue": "Cherry", "zh": "Cherry", "en": "Ethan"}
# 兼容旧名（health/文档/测试仍引用）
OPENDEV_API_KEY = AI_API_KEY
OPENDEV_BASE_URL = AI_BASE_URL
OPENDEV_MODEL = AI_MODEL
OPENDEV_TIMEOUT_SEC = AI_TIMEOUT_SEC

# ---------------------------------------------------------------------------
# TTS（edge-tts）
# ---------------------------------------------------------------------------
TTS_TIMEOUT_SEC = _env_int("ECHOWAY_TTS_TIMEOUT_SEC", 20)
# 尝试次数（含首次）；默认 3 次 = 失败后重试 2 次（2026-12-25 实测 edge-tts 端点会瞬时
# 抖动，2 次尝试在约 30s 的抖动窗口内全部失败；3 次 + 指数退避显著提高成功率）。
TTS_RETRIES = _env_int("ECHOWAY_TTS_RETRIES", 3)

# ---------------------------------------------------------------------------
# OCR（RapidOCR）
# ---------------------------------------------------------------------------
# 大图先等比缩放到最长边不超过该值再 OCR（坐标会换算回原图像素），0 = 不缩放
OCR_MAX_SIDE = _env_int("ECHOWAY_OCR_MAX_SIDE", 1920)
# 同一视觉行内多个文本框合并为一行（如菜单"菜名 + 价格"）；可用 ECHOWAY_OCR_MERGE_ROWS=0 关闭
OCR_MERGE_ROWS = _env_bool("ECHOWAY_OCR_MERGE_ROWS", True)

# ---------------------------------------------------------------------------
# 音色表（以服务端为准，与 docs/API.md /api/health 一致）
# ---------------------------------------------------------------------------
VOICES: list[dict] = [
    {"id": "zh-HK-HiuGaaiNeural", "lang": "yue", "label": "粤语 · 晓佳（女声）"},
    {"id": "zh-HK-WanLungNeural", "lang": "yue", "label": "粤语 · 云龙（男声）"},
    {"id": "zh-CN-XiaoxiaoNeural", "lang": "zh", "label": "普通话 · 晓晓（女声）"},
    {"id": "zh-CN-YunxiNeural", "lang": "zh", "label": "普通话 · 云希（男声）"},
    {"id": "en-US-AriaNeural", "lang": "en", "label": "English · Aria (US 女声)"},
    {"id": "en-US-GuyNeural", "lang": "en", "label": "English · Guy (US 男声)"},
    {"id": "en-GB-SoniaNeural", "lang": "en", "label": "English · Sonia (UK 女声)"},
]
VOICE_IDS = {v["id"] for v in VOICES}
VOICE_MAP = {v["id"]: v for v in VOICES}
# 每种语言（yue/zh/en）的默认音色
DEFAULT_VOICE = {
    "yue": "zh-HK-HiuGaaiNeural",
    "zh": "zh-CN-XiaoxiaoNeural",
    "en": "en-US-AriaNeural",
}
LANG_LABEL = {"yue": "粤语", "zh": "普通话", "en": "English"}
# 中文书写同族：yue 与 zh 共用书面中文（朗读时读原文；翻译时视为同语系）
CJK_LANGS = ("yue", "zh")


def default_voice(lang: str) -> str:
    """按语言取默认音色；未知语言回退到英文 Aria。"""
    return DEFAULT_VOICE.get(lang, DEFAULT_VOICE["en"])


def normalize_rate(rate: str | None) -> str:
    """规范化 edge-tts 语速参数：形如 +0% / -10%；限制在 -20% ~ +20%。"""
    raw = (rate or "").strip()
    if not raw:
        return "+0%"
    try:
        num = int(raw.rstrip("%").replace(" ", ""))
    except ValueError:
        return "+0%"
    num = max(-20, min(20, num))
    return f"{num:+d}%"


# ---------------------------------------------------------------------------
# Hugging Face 镜像自动探测
# ---------------------------------------------------------------------------
_hf_probe_cache: bool | None = None


def _tcp_reachable(host: str, port: int = 443, timeout: float = 1.2) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def ensure_hf_endpoint() -> str | None:
    """若未显式设置 HF_ENDPOINT 且 huggingface.co 不可达，则切到 hf-mirror.com。

    必须在 import faster_whisper / huggingface_hub / transformers 之前调用。
    返回最终生效的 HF_ENDPOINT（可能为 None）。
    """
    global _hf_probe_cache
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    existing = os.environ.get("HF_ENDPOINT", "").strip()
    if existing:
        logger.info("使用已设置的 HF_ENDPOINT=%s", existing)
        return existing
    if _env_bool("ECHOWAY_SKIP_NET_PROBE", False):
        return None
    if _hf_probe_cache is None:
        _hf_probe_cache = _tcp_reachable("huggingface.co", 443, timeout=1.2)
        if _hf_probe_cache:
            logger.info("huggingface.co 可达，使用官方端点")
        else:
            logger.info("huggingface.co 不可达，自动使用镜像 https://hf-mirror.com")
    if not _hf_probe_cache:
        os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
    return os.environ.get("HF_ENDPOINT")


# 导入即探测（在 asr / translate 导入 HF 相关库之前生效）
ensure_hf_endpoint()
