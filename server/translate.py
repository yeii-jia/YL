# -*- coding: utf-8 -*-
"""机器翻译：OpenDev（NextRouter）LLM（可选主）+ MyMemory 在线翻译 + 本地 Marian/OPUS NMT（回退）+ 内存缓存。

翻译链（ECHOWAY_TRANSLATE_PROVIDER）：
  auto             : 若配置 ECHOWAY_AI_API_KEY（兼容旧名 ECHOWAY_OPENDEV_API_KEY）→ AI API LLM → MyMemory → 本地 Marian（若已就绪）→ 抛 TranslateError
  mymemory         : MyMemory →（若配置 OpenDev）OpenDev →（若本地就绪）本地 → 抛 TranslateError
  opendev          : OpenDev LLM → MyMemory →（若本地就绪）本地 → 抛 TranslateError
  local           : 本地 Marian（若已就绪）→ MyMemory →（若配置 OpenDev）OpenDev → 抛 TranslateError

细节：
- 中文书写同族：yue / zh 都按 zh-CN 处理；目标与源同族（yue↔zh）直接原样返回（provider=passthrough，ms=0）；
- OpenDev（NextRouter）官方算力：OpenAI 兼容 /chat/completions，默认模型 deepseek-v4-flash；
  用环境变量 ECHOWAY_AI_API_KEY 开启（兼容旧名 ECHOWAY_OPENDEV_API_KEY）（Key 不入库、不写日志）；图片逐行翻译走一次批量请求（translate_many），
  失败时自动回退逐条翻译链；
- MyMemory 单次查询限制约 500 字节：长文本按句切块（≤450 字节/块），逐块翻译后按目标语言拼接；
- MyMemory 可能返回 HTML 实体（&#39; 等）或配额警告，统一解码/识别；
- 缓存 key = (源语族, 目标语言, 原文)，命中时 ms=0、provider="cache"；
- 本地 Marian 回退为实验性功能（短词/菜单质量差），**默认关闭**：
  ECHOWAY_LOCAL_MT=1 或 ECHOWAY_LOCAL_TRANSLATE=auto/on 才启用；auto 只用已下载到本机缓存的模型、
  不主动下载（on 才会在启动时后台加载/下载）；ECHOWAY_TRANSLATE_PROVIDER=local 时本地优先。
"""
from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import requests

from . import config

log = logging.getLogger("echoway.translate")

ALLOWED_LANGS = ("auto", "yue", "zh", "en")
TARGET_LANGS = ("en", "zh")

# MyMemory 语言代码映射（yue→zh-CN：粤语书面文本按中文处理）
_MM_LANG = {"zh": "zh-CN", "yue": "zh-CN", "en": "en"}

# MyMemory 把错误/配额警告放在 translatedText 里的特征串
_MM_ERROR_MARKERS = (
    "MYMEMORY WARNING",
    "QUERY LENGTH LIMIT EXCEEDED",
    "INVALID LANGUAGE PAIR",
    "PLEASE SELECT TWO DISTINCT LANGUAGES",
    "INVALID TARGET LANGUAGE",
    "INVALID SOURCE LANGUAGE",
    "NO QUERY SPECIFIED",
    "DAILY LIMIT",
    "TOO MANY REQUESTS",
)


class TranslateError(RuntimeError):
    """翻译失败（所有提供方均失败）。"""

    def __init__(self, message: str, code: str = "translate_failed", status: int = 503):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


# ---------------------------------------------------------------------------
# 语言判定辅助
# ---------------------------------------------------------------------------
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def canonical_lang(lang: str) -> str:
    """把 yue / zh 归一为 zh（中文书写同族）；en 保持。"""
    return "zh" if lang in ("yue", "zh") else lang


def detect_lang(text: str) -> str:
    """文本语言粗判（auto 用）：含汉字且汉字数不少于英文单词数 → zh，否则 en。"""
    text = text or ""
    cjk = len(_CJK_RE.findall(text))
    words = len(re.findall(r"[A-Za-z]+", text))
    if cjk == 0 and words == 0:
        return "en"
    if cjk == 0:
        return "en"
    if words == 0:
        return "zh"
    return "zh" if cjk >= words else "en"


def detect_line_lang(text: str) -> str:
    """OCR 单行语言：zh（含汉字为主）/ en（拉丁字母为主）/ neutral（无字母，如 $12）。"""
    text = text or ""
    cjk = len(_CJK_RE.findall(text))
    latin = len(_LATIN_RE.findall(text))
    if cjk == 0 and latin == 0:
        return "neutral"
    if cjk == 0:
        return "en"
    if latin == 0:
        return "zh"
    return "zh" if cjk >= latin / 2.0 else "en"


# ---------------------------------------------------------------------------
# 缓存
# ---------------------------------------------------------------------------
_cache: "OrderedDict[tuple[str, str, str], tuple[float, str, str]]" = OrderedDict()
_cache_lock = threading.Lock()


def _cache_get(key: tuple[str, str, str]) -> tuple[str, str] | None:
    now = time.time()
    with _cache_lock:
        entry = _cache.get(key)
        if entry is None:
            return None
        ts, text, provider = entry
        if now - ts > config.TRANSLATE_CACHE_TTL_SEC:
            _cache.pop(key, None)
            return None
        _cache.move_to_end(key)
        return text, provider


def _cache_put(key: tuple[str, str, str], text: str, provider: str) -> None:
    with _cache_lock:
        _cache[key] = (time.time(), text, provider)
        _cache.move_to_end(key)
        while len(_cache) > config.TRANSLATE_CACHE_MAX:
            _cache.popitem(last=False)


_last = {"ok": None, "at": None, "provider": None, "error": None}

def status() -> dict:
    order = provider_order()
    return {"provider": order[0] if order else None, "fallback": order[1] if len(order)>1 else None,
            "provider_order": order, "configured": bool(order),
            "verified": _last["ok"] is True, "last_ok": _last["ok"],
            "last_at": _last["at"], "last_provider": _last["provider"],
            "last_error": _last["error"]}

def cache_stats() -> dict:
    with _cache_lock:
        return {"items": len(_cache), "max_items": config.TRANSLATE_CACHE_MAX}


# ---------------------------------------------------------------------------
# 文本切块（MyMemory 单次查询约 500 字节上限）
# ---------------------------------------------------------------------------
_SENT_SPLIT_RE = re.compile(r"(?<=[。！？!?；;])|(?<=\.)\s+|\n+")


def _hard_split_bytes(text: str, max_bytes: int) -> list[str]:
    pieces: list[str] = []
    cur = ""
    cur_b = 0
    for ch in text:
        b = len(ch.encode("utf-8"))
        if cur and cur_b + b > max_bytes:
            pieces.append(cur)
            cur, cur_b = ch, b
        else:
            cur += ch
            cur_b += b
    if cur:
        pieces.append(cur)
    return pieces


def split_chunks(text: str, max_bytes: int = 450) -> list[str]:
    """按句切块并打包到 ≤ max_bytes（UTF-8 字节），尽量不切断句子。"""
    text = (text or "").strip()
    if not text:
        return []
    if len(text.encode("utf-8")) <= max_bytes:
        return [text]
    sentences = [s.strip() for s in _SENT_SPLIT_RE.split(text) if s and s.strip()]
    chunks: list[str] = []
    cur = ""
    cur_b = 0
    for sent in sentences:
        sb = len(sent.encode("utf-8"))
        if sb > max_bytes:
            if cur:
                chunks.append(cur)
                cur, cur_b = "", 0
            chunks.extend(_hard_split_bytes(sent, max_bytes))
            continue
        if cur and cur_b + sb + 1 > max_bytes:
            chunks.append(cur)
            cur, cur_b = sent, sb
        else:
            # 英文句子之间补一个空格；中文直接相连
            sep = " " if (cur and re.match(r"[A-Za-z0-9]", sent[0])) else ""
            cur = f"{cur}{sep}{sent}" if cur else sent
            cur_b = len(cur.encode("utf-8"))
    if cur:
        chunks.append(cur)
    return chunks


def _join_translations(parts: list[str], target: str) -> str:
    parts = [p.strip() for p in parts if p and p.strip()]
    if not parts:
        return ""
    if target == "en":
        return " ".join(parts)
    return "".join(parts)


# ---------------------------------------------------------------------------
# MyMemory
# ---------------------------------------------------------------------------
_tls = threading.local()


def _session() -> requests.Session:
    sess = getattr(_tls, "session", None)
    if sess is None:
        sess = requests.Session()
        sess.headers.update({
            "User-Agent": "EchoWay/0.1 (local demo; python-requests)",
            "Accept": "application/json",
        })
        _tls.session = sess
    return sess


def _mymemory_chunk(q: str, langpair: str) -> str:
    """调用 MyMemory 翻译一个 ≤450 字节的片段，失败抛 TranslateError。"""
    params = {"q": q, "langpair": langpair}
    if config.MYMEMORY_EMAIL:
        params["de"] = config.MYMEMORY_EMAIL
    try:
        resp = _session().get(config.MYMEMORY_URL, params=params, timeout=config.MYMEMORY_TIMEOUT_SEC)
        resp.raise_for_status()
        payload = resp.json()
    except requests.RequestException as e:
        raise TranslateError(f"MyMemory 网络错误：{type(e).__name__}: {e}")
    except ValueError as e:
        raise TranslateError(f"MyMemory 返回非 JSON：{e}")

    status = payload.get("responseStatus")
    data = payload.get("responseData") or {}
    out = (data.get("translatedText") or "").strip()
    out = html.unescape(out)
    if str(status) != "200":
        detail = out or str(data.get("responseDetails") or "") or f"responseStatus={status}"
        raise TranslateError(f"MyMemory 返回错误：{detail[:200]}")
    if not out:
        raise TranslateError("MyMemory 返回空译文")
    upper = out.upper()
    for marker in _MM_ERROR_MARKERS:
        if marker in upper:
            raise TranslateError(f"MyMemory 配额/参数错误：{out[:160]}")
    return out


def _translate_mymemory(text: str, source: str, target: str) -> str:
    """MyMemory 翻译（自动按句切块）。"""
    langpair = f"{_MM_LANG[source]}|{_MM_LANG[target]}"
    chunks = split_chunks(text, 450)
    out_parts: list[str] = []
    last_err: Exception | None = None
    for chunk in chunks:
        got = None
        for attempt in range(1, 3):  # 网络抖动重试一次
            try:
                got = _mymemory_chunk(chunk, langpair)
                break
            except TranslateError as e:
                last_err = e
                if attempt < 2:
                    time.sleep(0.4 * attempt)
        if got is None:
            raise TranslateError(str(last_err) if last_err else "MyMemory 翻译失败")
        out_parts.append(got)
    return _join_translations(out_parts, target)


# ---------------------------------------------------------------------------
# OpenDev（NextRouter）官方算力：OpenAI 兼容 LLM 翻译（可选，默认关闭）
# ---------------------------------------------------------------------------
_TARGET_NAME = {"zh": "简体中文（普通话书面语）", "en": "English"}
_OPENDV_SINGLE_SYSTEM = (
    "你是专业翻译，把用户给的一句话翻译成{target}。要求：忠实原意与语气；保留数字、价格、专有名词与缩写；"
    "中文与英文混说时译成通顺的{target}；只输出译文本身，不要解释、不要引号、不要 Markdown。"
)
_OPENDV_BATCH_SYSTEM = (
    "你是专业翻译，把用户给的 JSON 对象 lines 数组里的每一行翻译成{target}。"
    "要求：逐行对应，输出 {{\"translations\": [...]}} 且长度与输入完全一致；每项只放该行译文（不合并、不增删行）；"
    "数字、价格、专有名词保留；无文字的行原样返回；只输出 JSON，不要解释、不要 Markdown。"
)


def opendev_available() -> bool:
    """是否已配置 OpenDev API Key（未配置则整条 OpenDev 链路跳过）。"""
    return bool(config.OPENDEV_API_KEY)


def opendev_status() -> dict:
    """供 /api/health 展示的 OpenDev 状态（不含 Key）。"""
    return {
        "enabled": opendev_available(),
        "model": config.OPENDEV_MODEL,
        "base_url": config.OPENDEV_BASE_URL,
        "timeout_sec": config.OPENDEV_TIMEOUT_SEC,
    }


def _clean_llm_text(text: str) -> str:
    """剥掉模型可能多带的代码围栏/成对引号（保留内部内容）。"""
    t = (text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[A-Za-z0-9_-]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t).strip()
    pairs = {'"': '"', "'": "'", "“": "”", "「": "」"}
    if len(t) >= 2 and t[-1] == pairs.get(t[0]):
        inner = t[1:-1]
        if t[0] not in inner and t[-1] not in inner:
            t = inner.strip()
    return t


def _opendev_chat(messages: list[dict], max_tokens: int = 800) -> str:
    """调用 OpenDev（NextRouter）OpenAI 兼容 /chat/completions，返回清理后的文本。"""
    if not opendev_available():
        raise TranslateError("OpenDev 未配置 API Key（设置 ECHOWAY_AI_API_KEY 后启用）")
    url = config.OPENDEV_BASE_URL + "/chat/completions"
    payload = {
        "model": config.OPENDEV_MODEL,
        "messages": messages,
        "temperature": 0,
        "max_tokens": max_tokens,
        "stream": False,
    }
    headers = {
        "Authorization": "Bearer " + config.OPENDEV_API_KEY,
        "Content-Type": "application/json",
        "Accept": "application/json",
        # 部分 AI 网关（Cloudflare）会拦截非浏览器 UA（error 1010），统一用浏览器 UA
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    }
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=config.OPENDEV_TIMEOUT_SEC)
    except requests.RequestException as e:
        raise TranslateError(f"OpenDev 网络错误：{type(e).__name__}: {e}")
    if resp.status_code >= 400:
        detail = " ".join((resp.text or "").split())[:200]
        raise TranslateError(f"OpenDev 返回 {resp.status_code}：{detail or '空响应'}")
    try:
        content = (resp.json()["choices"][0]["message"].get("content") or "")
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise TranslateError(f"OpenDev 返回格式异常：{type(e).__name__}: {e}")
    out = _clean_llm_text(content)
    if not out:
        raise TranslateError("OpenDev 返回空译文")
    return out


def _translate_opendev(text: str, source: str, target: str) -> str:
    """单段翻译（source/target 已归一为 zh/en）。"""
    system = _OPENDV_SINGLE_SYSTEM.format(target=_TARGET_NAME.get(target, target))
    max_tokens = min(2000, max(256, len(text) * 3 + 128))
    return _opendev_chat([{"role": "system", "content": system},
                          {"role": "user", "content": text}], max_tokens=max_tokens)


def _parse_batch_translations(raw: str, expected: int) -> list[str]:
    """解析批量译文（JSON 对象，含 translations 数组）；异常/数量不符抛 TranslateError。"""
    t = (raw or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[A-Za-z0-9_-]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t).strip()
    obj = None
    try:
        obj = json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            try:
                obj = json.loads(m.group(0))
            except ValueError:
                obj = None
    if not isinstance(obj, dict) or not isinstance(obj.get("translations"), list):
        raise TranslateError(f"OpenDev 批量返回不是合法 JSON 数组：{t[:120]!r}")
    outs = [("" if x is None else str(x)).strip() for x in obj["translations"]]
    if len(outs) != expected:
        raise TranslateError(f"OpenDev 批量译文行数不匹配：{len(outs)} != {expected}")
    if any(not o for o in outs):
        raise TranslateError("OpenDev 批量译文含空行")
    return outs


def _translate_opendev_batch(texts: list[str], source: str, target: str) -> list[str]:
    """一次请求翻译多行（保持顺序）；供图片逐行翻译使用。"""
    if not texts:
        return []
    if len(texts) == 1:
        return [_translate_opendev(texts[0], source, target)]
    system = _OPENDV_BATCH_SYSTEM.format(target=_TARGET_NAME.get(target, target))
    user = json.dumps({"lines": list(texts)}, ensure_ascii=False)
    max_tokens = min(4000, max(512, sum(len(t) for t in texts) * 4 + 200))
    raw = _opendev_chat([{"role": "system", "content": system},
                         {"role": "user", "content": user}], max_tokens=max_tokens)
    return _parse_batch_translations(raw, len(texts))


# ---------------------------------------------------------------------------
# 本地 Marian/OPUS 回退（transformers + torch，CPU）
# ---------------------------------------------------------------------------
class _LocalMT:
    """本地 Marian NMT。模型默认从本机 HF 缓存加载；未缓存时仅在 on 模式下下载。"""

    def __init__(self) -> None:
        self.ready = False
        self.error: str | None = None
        self.loading = False
        self._lock = threading.Lock()
        self._models: dict[str, tuple] = {}
        self._pair_errors: dict[str, str] = {}
        self._load_guard = threading.Lock()
        self._loaded_at: float | None = None
        # 默认只用本机缓存（不主动下载）；on 模式允许启动时下载缺失模型
        self._allowed_download = config.LOCAL_TRANSLATE == "on"

    # -- 模型加载 ---------------------------------------------------------
    def _load_pair(self, pair: str) -> tuple:
        """pair: 'zh-en' 或 'en-zh'。返回 (tokenizer, model)。"""
        if pair in self._models:
            return self._models[pair]
        repo = config.LOCAL_ZH_EN_MODEL if pair == "zh-en" else config.LOCAL_EN_ZH_MODEL
        try:
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer  # 延迟导入（较重）
        except Exception as e:
            raise TranslateError(f"本地翻译依赖缺失（transformers/torch）：{type(e).__name__}: {e}")
        kwargs = {} if self._allowed_download else {"local_files_only": True}
        try:
            tokenizer = AutoTokenizer.from_pretrained(repo, **kwargs)
            model = AutoModelForSeq2SeqLM.from_pretrained(repo, **kwargs)
            model.eval()
        except Exception as e:
            raise TranslateError(f"本地翻译模型 {repo} 不可用（未下载或加载失败）：{type(e).__name__}: {e}")
        self._models[pair] = (tokenizer, model)
        return tokenizer, model

    def preload(self, background: bool = True) -> None:
        """尝试把两个方向的模型预加载到内存（失败只记录，不抛出）。

        两个方向独立加载：任一方向成功即可作为该方向的回退（例如只有 zh→en 缓存时，
        仍可在 MyMemory 失败时兜底中文→英文），另一方向继续走 MyMemory。
        """
        if config.LOCAL_TRANSLATE == "off" and config.TRANSLATE_PROVIDER != "local":
            return

        def _work() -> None:
            with self._load_guard:
                if self._models and self.ready:
                    return
                self.loading = True
                t0 = time.perf_counter()
                try:
                    next_errors: dict[str, str] = {}
                    for pair in ("zh-en", "en-zh"):
                        if pair in self._models:
                            continue
                        try:
                            self._load_pair(pair)
                            log.info("本地 Marian 方向 %s 就绪", pair)
                        except Exception as e:
                            next_errors[pair] = str(e)
                            log.warning("本地 Marian 方向 %s 不可用：%s", pair, e)
                    self._pair_errors = next_errors
                    self.ready = bool(self._models)
                    self._loaded_at = time.time() if self.ready else None
                    if self.ready:
                        self.error = None
                        log.info("本地 Marian 翻译回退就绪（可用方向：%s），累计耗时 %d ms",
                                 "、".join(sorted(self._models)), int((time.perf_counter() - t0) * 1000))
                    else:
                        self.error = "；".join(f"{k}: {v}" for k, v in next_errors.items()) or "本地翻译模型未就绪"
                        log.info("本地 Marian 翻译回退不可用：%s", self.error)
                finally:
                    self.loading = False

        if background:
            threading.Thread(target=_work, name="local-mt-preload", daemon=True).start()
        else:
            _work()

    # -- 推理 -------------------------------------------------------------
    def _generate(self, pair: str, text: str) -> str:
        import torch

        tokenizer, model = self._load_pair(pair)
        inputs = tokenizer(text, return_tensors="pt", truncation=True, max_length=512)
        with torch.inference_mode():
            out = model.generate(**inputs, num_beams=4, max_new_tokens=256)
        return tokenizer.decode(out[0], skip_special_tokens=True).strip()

    def translate(self, text: str, source: str, target: str) -> str:
        """本地翻译（source/target 已归一为 zh/en）。"""
        if not self.ready:
            raise TranslateError(self.error or "本地翻译模型尚未就绪")
        pair = f"{source}-{target}"
        if pair not in ("zh-en", "en-zh"):
            raise TranslateError(f"本地翻译不支持的语言对：{pair}")
        if pair not in self._models:
            reason = self._pair_errors.get(pair) or "该方向模型未加载"
            raise TranslateError(f"本地翻译方向 {pair} 不可用：{reason}")
        if len(text) > config.LOCAL_TRANSLATE_MAX_CHARS:
            chunks = split_chunks(text, config.LOCAL_TRANSLATE_MAX_CHARS)
        else:
            chunks = [text]
        parts: list[str] = []
        try:
            with self._lock:
                for chunk in chunks:
                    parts.append(self._generate(pair, chunk))
        except Exception as e:
            raise TranslateError(f"本地翻译推理失败：{type(e).__name__}: {e}")
        return _join_translations(parts, target)


local_mt = _LocalMT()


def preload_local(background: bool = True) -> None:
    """由应用启动时调用：按配置在后台预加载本地翻译模型。"""
    local_mt.preload(background=background)


def local_ready() -> bool:
    return bool(local_mt.ready)


def local_status() -> dict:
    pairs = sorted(local_mt._models.keys())  # noqa: SLF001（同模块状态）
    return {
        "ready": bool(local_mt.ready),
        "loading": bool(local_mt.loading),
        "enabled": config.LOCAL_TRANSLATE != "off" or config.TRANSLATE_PROVIDER == "local",
        "mode": config.LOCAL_TRANSLATE,
        "pairs": pairs,
        "pair_errors": dict(local_mt._pair_errors),  # noqa: SLF001
        "zh_en_model": config.LOCAL_ZH_EN_MODEL,
        "en_zh_model": config.LOCAL_EN_ZH_MODEL,
        "error": local_mt.error,
    }


def provider_order() -> list[str]:
    """当前生效的翻译提供方顺序（供 /api/health 展示）。"""
    return _provider_order()


# ---------------------------------------------------------------------------
# 对外接口
# ---------------------------------------------------------------------------
def _provider_order() -> list[str]:
    """按配置给出提供方顺序。"""
    pref = config.TRANSLATE_PROVIDER
    local_on = config.LOCAL_TRANSLATE != "off" or pref == "local"
    od = ["opendev"] if opendev_available() else []
    if pref == "local":
        order = ["local", "mymemory"] + od
    elif pref == "mymemory":
        order = ["mymemory"] + od
    elif pref in ("opendev", "ai"):
        order = od + ["mymemory"] + (["local"] if local_on else [])
    elif local_on:
        order = od + ["mymemory", "local"]
    else:
        order = od + ["mymemory"]
    return order


def translate_text(text: str, source: str, target: str) -> dict:
    """翻译单段文本（source/target ∈ yue|zh|en；source 不能是 auto）。

    返回 {"text", "ms", "provider"}；全部提供方失败时抛 TranslateError。
    """
    src = canonical_lang((source or "").strip().lower())
    tgt = canonical_lang((target or "").strip().lower())
    if src not in ("zh", "en"):
        raise TranslateError(f"不支持的源语言：{source}", code="invalid_language", status=400)
    if tgt not in ("zh", "en"):
        raise TranslateError(f"不支持的目标语言：{target}", code="invalid_language", status=400)
    original = (text or "").strip()
    if not original:
        return {"text": "", "ms": 0, "provider": "passthrough"}

    # 同语系（yue↔zh、zh→zh、en→en）：原样返回
    if src == tgt:
        return {"text": original, "ms": 0, "provider": "passthrough"}

    key = (src, tgt, original)
    cached = _cache_get(key)
    if cached is not None:
        cached_text, cached_provider = cached
        return {"text": cached_text, "ms": 0, "provider": "cache"}

    t0 = time.perf_counter()
    errors: list[str] = []
    for provider in _provider_order():
        if provider == "opendev":
            if not opendev_available():
                errors.append("opendev: 未配置 API Key")
                continue
            try:
                out = _translate_opendev(original, src, tgt)
                if not out:
                    raise TranslateError("OpenDev 译文为空")
                ms = int(round((time.perf_counter() - t0) * 1000))
                _cache_put(key, out, "opendev"); _last.update(ok=True, at=time.time(), provider="opendev", error=None)
                log.info("翻译完成 opendev(%s) %s→%s %d 字符 %dms：%r → %r",
                         config.OPENDEV_MODEL, src, tgt, len(original), ms, original[:40], out[:60])
                return {"text": out, "ms": ms, "provider": "opendev"}
            except TranslateError as e:
                errors.append(f"opendev: {e.message}")
                log.warning("OpenDev 翻译失败（%s→%s）：%s", src, tgt, e.message)
            except Exception as e:  # 兜底，不让意外异常打断回退链
                errors.append(f"opendev: {type(e).__name__}: {e}")
                log.warning("OpenDev 翻译异常（%s→%s）：%s", src, tgt, e)
        elif provider == "mymemory":
            try:
                out = _translate_mymemory(original, src, tgt)
                if not out:
                    raise TranslateError("MyMemory 译文为空")
                ms = int(round((time.perf_counter() - t0) * 1000))
                _cache_put(key, out, "mymemory"); _last.update(ok=True, at=time.time(), provider="mymemory", error=None)
                log.info("翻译完成 mymemory %s→%s %d 字符 %dms：%r → %r",
                         src, tgt, len(original), ms, original[:40], out[:60])
                return {"text": out, "ms": ms, "provider": "mymemory"}
            except TranslateError as e:
                errors.append(f"mymemory: {e.message}")
                log.warning("MyMemory 翻译失败（%s→%s）：%s", src, tgt, e.message)
            except Exception as e:  # 兜底，不让意外异常打断回退链
                errors.append(f"mymemory: {type(e).__name__}: {e}")
                log.warning("MyMemory 翻译异常（%s→%s）：%s", src, tgt, e)
        elif provider == "local":
            if not local_mt.ready:
                errors.append("local: 本地模型未就绪")
                continue
            try:
                out = local_mt.translate(original, src, tgt)
                if not out:
                    raise TranslateError("本地翻译结果为空")
                ms = int(round((time.perf_counter() - t0) * 1000))
                _cache_put(key, out, "local"); _last.update(ok=True, at=time.time(), provider="local", error=None)
                log.info("翻译完成 local %s→%s %d 字符 %dms：%r → %r",
                         src, tgt, len(original), ms, original[:40], out[:60])
                return {"text": out, "ms": ms, "provider": "local"}
            except TranslateError as e:
                errors.append(f"local: {e.message}")
                log.warning("本地翻译失败（%s→%s）：%s", src, tgt, e.message)
            except Exception as e:
                errors.append(f"local: {type(e).__name__}: {e}")
                log.warning("本地翻译异常（%s→%s）：%s", src, tgt, e)

    detail = "；".join(errors) if errors else "无可用翻译提供方"
    _last.update(ok=False, at=time.time(), error=detail)
    raise TranslateError(f"翻译失败（{src}→{tgt}）：{detail}")


def translate_many(texts: list[str], source: str, target: str,
                   workers: int | None = None) -> list[dict]:
    """批量翻译（同一语言对），保持顺序；单条失败不影响其它条目。

    返回列表与 texts 等长，每项为 {"text", "ms", "provider"} 或 {"text": None, "error"}。
    若 OpenDev 是主提供方，则先尝试一次批量请求（图片逐行翻译更快）；批量失败/解析异常时回退逐条翻译链。
    """
    if not texts:
        return []

    src = canonical_lang((source or "").strip().lower())
    tgt = canonical_lang((target or "").strip().lower())
    results: list[dict] = [{} for _ in texts]
    pending: list[int] = []
    for i, t in enumerate(texts):
        raw = (t or "").strip()
        if not raw:
            results[i] = {"text": "", "ms": 0, "provider": "passthrough"}
        elif src not in ("zh", "en") or tgt not in ("zh", "en") or src == tgt:
            results[i] = {"text": raw, "ms": 0, "provider": "passthrough"}
        else:
            cached = _cache_get((src, tgt, raw))
            if cached is not None:
                results[i] = {"text": cached[0], "ms": 0, "provider": "cache"}
            else:
                pending.append(i)
    if not pending:
        return results

    order = _provider_order()
    if order and order[0] == "opendev" and opendev_available():
        t0 = time.perf_counter()
        try:
            outs = _translate_opendev_batch([texts[i].strip() for i in pending], src, tgt)
            ms = int(round((time.perf_counter() - t0) * 1000))
            for i, out in zip(pending, outs):
                _cache_put((src, tgt, texts[i].strip()), out, "opendev")
                results[i] = {"text": out, "ms": ms, "provider": "opendev"}
            log.info("批量翻译完成 opendev %s→%s %d 行 %dms", src, tgt, len(pending), ms)
            return results
        except TranslateError as e:
            log.warning("OpenDev 批量翻译失败，回退逐条翻译链：%s", e.message)
        except Exception as e:  # 兜底：批量解析/网络异常都走逐条回退
            log.warning("OpenDev 批量翻译异常，回退逐条翻译链：%s: %s", type(e).__name__, e)

    def _one(i: int) -> dict:
        try:
            return translate_text(texts[i], source, target)
        except TranslateError as e:
            return {"text": None, "error": e.message, "ms": 0}
        except Exception as e:  # pragma: no cover
            return {"text": None, "error": f"{type(e).__name__}: {e}", "ms": 0}

    if len(pending) == 1:
        results[pending[0]] = _one(pending[0])
        return results
    n = min(workers or config.MYMEMORY_WORKERS, len(pending), 4)
    with ThreadPoolExecutor(max_workers=max(1, n), thread_name_prefix="mt") as ex:
        for i, r in zip(pending, ex.map(_one, pending)):
            results[i] = r
    return results
