# -*- coding: utf-8 -*-
"""访问边界单测：同源/CORS、可选访问令牌、令牌桶限流（无网络 / 无 FastAPI 依赖）。

运行：python -m unittest discover -s tests -p "test_*.py" -v
"""
from __future__ import annotations

import json
import unittest

from server import security


class FakeApp:
    def __init__(self):
        self.calls = 0

    async def __call__(self, scope, receive, send):
        self.calls += 1
        body = b'{"ok":true}'
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        })
        await send({"type": "http.response.body", "body": body})


async def call_asgi(app, *, method="POST", path="/api/translate", origin=None,
                    extra_headers=None, client=("127.0.0.1", 50000)):
    headers = [(b"host", b"127.0.0.1:8000")]
    if origin is not None:
        headers.append((b"origin", origin.encode("latin-1")))
    for key, value in (extra_headers or {}).items():
        headers.append((key.lower().encode("latin-1"), value.encode("latin-1")))
    scope = {
        "type": "http", "http_version": "1.1", "method": method, "scheme": "http",
        "path": path, "raw_path": path.encode(), "query_string": b"",
        "root_path": "", "headers": headers, "client": client, "server": ("127.0.0.1", 8000),
    }
    messages = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    start = next(m for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    response_headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in start["headers"]}
    return start["status"], response_headers, body


class OriginAndTokenTest(unittest.IsolatedAsyncioTestCase):
    async def test_same_origin_post_is_allowed_without_cors_header_or_token(self):
        inner = FakeApp()
        mw = security.SecurityMiddleware(inner)
        status, _headers, body = await call_asgi(mw, origin="http://127.0.0.1:8000")
        self.assertEqual(status, 200)
        self.assertEqual(body, b'{"ok":true}')
        self.assertEqual(inner.calls, 1)

    async def test_script_without_origin_is_allowed(self):
        inner = FakeApp()
        status, _headers, _body = await call_asgi(security.SecurityMiddleware(inner))
        self.assertEqual(status, 200)
        self.assertEqual(inner.calls, 1)

    async def test_cross_origin_post_is_rejected_before_business_logic(self):
        inner = FakeApp()
        status, _headers, body = await call_asgi(security.SecurityMiddleware(inner), origin="https://evil.example")
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(body)["error"]["code"], "origin_not_allowed")
        self.assertEqual(inner.calls, 0)

    async def test_preflight_allowed_and_denied(self):
        inner = FakeApp()
        mw = security.SecurityMiddleware(inner)
        status, headers, _ = await call_asgi(mw, method="OPTIONS", origin="http://127.0.0.1:8000",
                                           extra_headers={"Access-Control-Request-Method": "POST"})
        self.assertEqual(status, 204)
        self.assertEqual(headers.get("access-control-allow-origin"), "http://127.0.0.1:8000")
        self.assertIn("x-echoway-token", headers.get("access-control-allow-headers", "").lower())
        self.assertEqual(inner.calls, 0)

        status2, _h2, body2 = await call_asgi(mw, method="OPTIONS", origin="https://evil.example")
        self.assertEqual(status2, 403)
        self.assertEqual(json.loads(body2)["error"]["code"], "origin_not_allowed")

    async def test_allowed_origin_gets_cors_response_header(self):
        inner = FakeApp()
        mw = security.SecurityMiddleware(inner, allowed_origins=("https://demo.example",))
        status, headers, _ = await call_asgi(mw, origin="https://demo.example")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("access-control-allow-origin"), "https://demo.example")
        self.assertIn("origin", headers.get("vary", "").lower())

    async def test_token_required_except_health(self):
        mw = security.SecurityMiddleware(FakeApp(), access_token="unit-secret")
        status, headers, body = await call_asgi(mw, path="/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"ok": True})

        status2, headers2, body2 = await call_asgi(mw)
        self.assertEqual(status2, 401)
        self.assertEqual(json.loads(body2)["error"]["code"], "auth_required")
        self.assertEqual(headers2.get("www-authenticate"), "Bearer")

        status3, _h, body3 = await call_asgi(mw, extra_headers={"X-EchoWay-Token": "wrong"})
        self.assertEqual(status3, 401)
        self.assertEqual(json.loads(body3)["error"]["code"], "invalid_token")

        status4, _h, _b = await call_asgi(mw, extra_headers={"X-EchoWay-Token": "unit-secret"})
        self.assertEqual(status4, 200)
        status5, _h, _b = await call_asgi(mw, extra_headers={"Authorization": "Bearer unit-secret"})
        self.assertEqual(status5, 200)

    async def test_rate_limit_returns_429_and_retry_after(self):
        inner = FakeApp()
        mw = security.SecurityMiddleware(inner, rate_limiter=security.RateLimiter(60, 1))
        first, _h, _b = await call_asgi(mw)
        second, headers, body = await call_asgi(mw)
        self.assertEqual(first, 200)
        self.assertEqual(second, 429)
        self.assertEqual(json.loads(body)["error"]["code"], "rate_limited")
        self.assertGreaterEqual(int(headers["retry-after"]), 1)
        self.assertEqual(inner.calls, 1)

    async def test_static_routes_are_not_affected(self):
        inner = FakeApp()
        mw = security.SecurityMiddleware(inner, access_token="unit-secret")
        status, _headers, _body = await call_asgi(mw, method="GET", path="/")
        self.assertEqual(status, 200)
        self.assertEqual(inner.calls, 1)


class HelpersTest(unittest.TestCase):
    def test_origin_normalization_and_parsing(self):
        self.assertEqual(security.normalize_origin(" HTTPS://Demo.Example/ "), "https://demo.example")
        self.assertEqual(
            security.parse_allowed_origins("https://a.example/, ,https://b.example,https://a.example,*"),
            ("https://a.example", "https://b.example"),
        )

    def test_extract_token(self):
        self.assertEqual(security.extract_token({"Authorization": "Bearer abc"}), "abc")
        self.assertEqual(security.extract_token({"x-echoway-token": "xyz"}), "xyz")
        self.assertEqual(security.extract_token({}), "")
        self.assertTrue(security.token_matches({}, ""))
        self.assertFalse(security.token_matches({}, "required"))
        self.assertTrue(security.token_matches({"Authorization": "Bearer required"}, "required"))

    def test_rate_limiter_refills_and_isolates_clients(self):
        now = {"t": 100.0}
        limiter = security.RateLimiter(60, 2, clock=lambda: now["t"])
        self.assertEqual(limiter.check("a"), (True, 0.0))
        self.assertEqual(limiter.check("a"), (True, 0.0))
        allowed, retry = limiter.check("a")
        self.assertFalse(allowed)
        self.assertGreater(retry, 0.9)
        self.assertEqual(limiter.check("b"), (True, 0.0))
        now["t"] += 1.0
        self.assertEqual(limiter.check("a"), (True, 0.0))

    def test_rate_limiter_can_be_disabled(self):
        limiter = security.RateLimiter(0, 1)
        self.assertFalse(limiter.enabled)
        for _ in range(5):
            self.assertEqual(limiter.check("a"), (True, 0.0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
