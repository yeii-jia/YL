# -*- coding: utf-8 -*-
"""EchoWay 访问边界：同源校验、可选访问令牌、每客户端令牌桶限流。

设计目标：
- 默认允许浏览器从本服务同源访问（含 LAN 上用本机 IP 打开的场景）；
- 没有 Origin 的本地脚本 / 健康检查 / 测试可正常调用；
- 带 Origin 的跨站请求一律拒绝，不能靠 CORS 预检“隐藏响应”代替拦截；
- 配置 ECHOWAY_ACCESS_TOKEN 后，除 /api/health 外的 API 都要 Bearer / X-EchoWay-Token；
- 每个客户端按令牌桶限流，防止本机服务被网页或脚本耗尽算力；
- 只依赖标准库，便于轻量单测（不需要安装 FastAPI）。
"""
from __future__ import annotations

import hmac
import math
import threading
import time
from typing import Callable, Mapping

_API_PREFIX = "/api/"
_PREFLIGHT_METHODS = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
_PREFLIGHT_HEADERS = "Content-Type, Authorization, X-EchoWay-Token"


def normalize_origin(value: str) -> str:
    """origin 归一：去首尾空白/末尾斜杠，scheme 与 host 小写。"""
    raw = (value or "").strip().rstrip("/")
    if "://" not in raw:
        return raw.lower()
    scheme, rest = raw.split("://", 1)
    return f"{scheme.lower()}://{rest.lower()}"


def parse_allowed_origins(raw: str | None) -> tuple[str, ...]:
    """解析逗号分隔的 ECHOWAY_ALLOWED_ORIGINS（如 https://demo.example.com）。"""
    out: list[str] = []
    for part in (raw or "").split(","):
        origin = normalize_origin(part)
        if origin and origin != "*" and origin not in out:
            out.append(origin)
    return tuple(out)


def header_value(headers: Mapping[str, str], name: str) -> str:
    """大小写不敏感地读取单个请求头（兼容 dict 与 Starlette Headers）。"""
    try:
        value = headers.get(name)  # type: ignore[arg-type]
    except AttributeError:
        value = None
    if value is not None:
        return str(value).strip()
    lname = name.lower()
    for key, val in headers.items():
        if str(key).lower() == lname:
            return str(val).strip()
    return ""


def extract_token(headers: Mapping[str, str]) -> str:
    """从 Authorization: Bearer … 或 X-EchoWay-Token 读取访问令牌。"""
    auth = header_value(headers, "authorization")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return header_value(headers, "x-echoway-token")


def token_matches(headers: Mapping[str, str], expected: str) -> bool:
    """常量时间比较访问令牌；expected 为空表示未启用访问令牌。"""
    if not expected:
        return True
    provided = extract_token(headers)
    if not provided:
        return False
    return hmac.compare_digest(provided, expected)


class RateLimiter:
    """进程内每客户端令牌桶（线程安全）。

    per_minute <= 0 时关闭限流。容量 burst 允许短时突发（例如 E2E 连发），
    之后按 per_minute/60 每秒补充令牌。客户端超过 10 分钟没有请求会被清理，
    不会无限积累状态。
    """

    def __init__(self, per_minute: int, burst: int | None = None,
                 clock: Callable[[], float] | None = None) -> None:
        self.per_minute = max(0, int(per_minute))
        self.burst = max(1, int(burst if burst and burst > 0 else max(1, self.per_minute)))
        self.rate = self.per_minute / 60.0
        self._clock = clock or time.monotonic
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self.per_minute > 0

    def check(self, client_key: str) -> tuple[bool, float]:
        """消耗一个令牌。返回 (allowed, retry_after_seconds)。"""
        if not self.enabled:
            return True, 0.0
        key = client_key or "unknown"
        now = self._clock()
        with self._lock:
            tokens, last = self._buckets.get(key, (float(self.burst), now))
            elapsed = max(0.0, now - last)
            tokens = min(float(self.burst), tokens + elapsed * self.rate)
            if tokens >= 1.0:
                self._buckets[key] = (tokens - 1.0, now)
                self._prune(now)
                return True, 0.0
            self._buckets[key] = (tokens, now)
            self._prune(now)
            retry = (1.0 - tokens) / self.rate if self.rate > 0 else 60.0
            return False, retry

    def _prune(self, now: float) -> None:
        if len(self._buckets) < 2048:
            return
        cutoff = now - 600.0
        stale = [key for key, (_tokens, last) in self._buckets.items() if last < cutoff]
        for key in stale:
            self._buckets.pop(key, None)


def _response_headers(content_type: str, body: bytes, extra: dict[str, str] | None = None) -> list[tuple[bytes, bytes]]:
    headers = [
        (b"content-type", content_type.encode("latin-1")),
        (b"content-length", str(len(body)).encode("latin-1")),
        (b"cache-control", b"no-store"),
    ]
    for key, value in (extra or {}).items():
        headers.append((key.lower().encode("latin-1"), str(value).encode("latin-1")))
    return headers


async def _send_json(send, status: int, code: str, message: str,
                     extra: dict[str, str] | None = None) -> None:
    import json

    body = json.dumps({"error": {"code": code, "message": message}}, ensure_ascii=False).encode("utf-8")
    headers = _response_headers("application/json; charset=utf-8", body, extra)
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class SecurityMiddleware:
    """ASGI 中间件：Origin 校验 + 访问令牌 + 限流；不改变静态资源行为。"""

    def __init__(self, app, *, access_token: str = "",
                 allowed_origins: tuple[str, ...] | list[str] = (),
                 rate_limiter: RateLimiter | None = None) -> None:
        self.app = app
        self.access_token = (access_token or "").strip()
        self.allowed_origins = {normalize_origin(o) for o in allowed_origins if o}
        self.rate_limiter = rate_limiter

    def _allowed_origin(self, origin: str, scheme: str, host: str) -> bool:
        normalized = normalize_origin(origin)
        if not normalized:
            return False
        if normalized in self.allowed_origins:
            return True
        return bool(host) and normalized == normalize_origin(f"{scheme}://{host}")

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "") or ""
        if not (path == "/api" or path.startswith(_API_PREFIX)):
            await self.app(scope, receive, send)
            return

        raw_headers = scope.get("headers", []) or []
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in raw_headers
        }
        method = str(scope.get("method", "GET")).upper()
        origin = headers.get("origin", "").strip()
        host = headers.get("host", "").strip()
        scheme = str(scope.get("scheme", "http")).lower()
        origin_ok = bool(origin) and self._allowed_origin(origin, scheme, host)
        cors_extra = {
            "Access-Control-Allow-Origin": origin,
            "Vary": "Origin",
            "Access-Control-Expose-Headers": "X-TTS-Ms, X-TTS-Voice, X-TTS-Cached",
        } if origin_ok else {}

        # 限流先于所有业务处理；预检也计数，避免拿 OPTIONS 刷服务。
        if self.rate_limiter is not None:
            client = scope.get("client") or ("unknown", 0)
            key = str(client[0] if isinstance(client, (tuple, list)) and client else client)
            allowed, retry = self.rate_limiter.check(key)
            if not allowed:
                extra = dict(cors_extra)
                extra["Retry-After"] = str(max(1, int(math.ceil(retry))))
                extra["X-RateLimit-Limit"] = str(self.rate_limiter.per_minute)
                await _send_json(send, 429, "rate_limited", "请求过于频繁，请稍后重试。", extra)
                return

        # 浏览器跨域预检：仅对合法来源返回 CORS 许可；非法来源直接 403。
        if method == "OPTIONS" and origin:
            if not origin_ok:
                await _send_json(send, 403, "origin_not_allowed", "拒绝跨站请求：当前来源不在允许列表中。")
                return
            preflight = {
                "Access-Control-Allow-Origin": origin,
                "Vary": "Origin",
                "Access-Control-Allow-Methods": _PREFLIGHT_METHODS,
                "Access-Control-Allow-Headers": _PREFLIGHT_HEADERS,
                "Access-Control-Max-Age": "600",
            }
            await send({"type": "http.response.start", "status": 204,
                        "headers": _response_headers("text/plain; charset=utf-8", b"", preflight)})
            await send({"type": "http.response.body", "body": b""})
            return

        if origin and not origin_ok:
            await _send_json(send, 403, "origin_not_allowed", "拒绝跨站请求：当前来源不在允许列表中。")
            return

        # /api/health 保持公开，供页面显示访问令牌输入框与引擎状态；其余 API 在启用令牌后必须携带。
        if self.access_token and path != "/api/health" and not token_matches(headers, self.access_token):
            extra = dict(cors_extra)
            extra["WWW-Authenticate"] = "Bearer"
            code = "auth_required" if not extract_token(headers) else "invalid_token"
            message = ("需要访问令牌：请在页面顶部输入访问令牌，或为 API 请求添加 X-EchoWay-Token 头。"
                       if code == "auth_required" else "访问令牌不正确或已失效，请重新输入。")
            await _send_json(send, 401, code, message, extra)
            return

        async def send_with_cors(message):
            if message.get("type") == "http.response.start" and origin_ok:
                message = dict(message)
                http_headers = list(message.get("headers", []))
                http_headers.append((b"access-control-allow-origin", origin.encode("latin-1")))
                http_headers.append((b"vary", b"Origin"))
                message["headers"] = http_headers
            await send(message)

        await self.app(scope, receive, send_with_cors)
