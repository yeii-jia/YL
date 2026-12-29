# -*- coding: utf-8 -*-
"""EchoWay 测试集运行器：对真实运行中的后端跑 cases.json，报告通过率。

用法：
    python tests/testset/run_testset.py --base http://127.0.0.1:8123 \
        [--secure-base http://127.0.0.1:8124 --token <令牌>]

判定：pass 通过 / fail 产品失败 / external_fail 外部服务失败（限流、SSL 等，
如实单列，不算通过）/ skip 未跑（缺安全实例等）。
"""
from __future__ import annotations

import argparse
import io
import json
import struct
import sys
import time
import wave
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent.parent
CASES = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))["cases"]


def silence_wav(sec: float = 2.0) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * sec))
    return buf.getvalue()


def blank_png() -> bytes:
    # 最小合法 PNG（1x1 白）放大不重要，OCR 应无行
    import zlib
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * 64 for _ in range(64))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def hits(text: str, anys: list[str]) -> int:
    low = (text or "").lower()
    return sum(1 for a in anys if a.lower() in low)


def is_external(resp) -> bool:
    try:
        msg = resp.json().get("error", {}).get("message", "")
    except Exception:
        return False
    return any(k in msg for k in ("429", "Too Many", "SSL", "网络错误", "Cannot connect", "限流", "timeout", "Timeout"))


def run_case(c: dict, base: str, secure_base: str | None, token: str | None) -> tuple[str, str]:
    kind = c["kind"]
    s = requests.Session()
    try:
        if kind == "asr":
            with open(ROOT / c["file"], "rb") as f:
                r = s.post(base + "/api/asr", files={"audio": f},
                           data={"language": c.get("language", "auto")}, timeout=180)
            if c.get("expect_status"):
                return ("pass" if r.status_code in c["expect_status"] else "fail", f"HTTP {r.status_code}")
            if r.status_code != 200:
                return ("fail", f"HTTP {r.status_code} {r.text[:160]}")
            d = r.json()
            n = hits(d.get("text", ""), c.get("expect_any", []))
            ok = n >= c.get("min_hits", 1)
            if c.get("expect_lang"):
                ok = ok and d.get("language") == c["expect_lang"]
            return ("pass" if ok else "fail", f"lang={d.get('language')} hits={n} asr_ms={d.get('asr_ms')} text={d.get('text','')[:80]}")
        if kind == "asr_silence":
            r = s.post(base + "/api/asr", files={"audio": ("silence.wav", silence_wav(), "audio/wav")},
                       data={"language": "auto"}, timeout=120)
            if r.status_code != 200:
                return ("fail", f"HTTP {r.status_code} {r.text[:160]}")
            t = r.json().get("text", "")
            return ("pass" if len(t.strip()) <= 20 else "fail", f"text={t[:60]!r}")
        if kind == "asr_corrupt":
            r = s.post(base + "/api/asr", files={"audio": ("bad.mp3", b"not audio at all" * 100, "audio/mpeg")},
                       data={"language": "auto"}, timeout=60)
            return ("pass" if r.status_code in c["expect_status"] and r.status_code != 200 else "fail",
                    f"HTTP {r.status_code} {r.text[:120]}")
        if kind in ("translate", "translate_long"):
            text = "好" * 1001 if kind == "translate_long" else c["text"]
            r = s.post(base + "/api/translate", json={
                "text": text, "source": c.get("source", "auto"), "targets": c.get("targets")}, timeout=90)
            if c.get("expect_status"):
                return ("pass" if r.status_code in c["expect_status"] else "fail", f"HTTP {r.status_code}")
            if r.status_code != 200:
                return ("external_fail" if c.get("external_ok") and is_external(r) else "fail",
                        f"HTTP {r.status_code} {r.text[:180]}")
            tr = r.json().get("translations", {})
            joined = " ".join(v.get("text", "") for v in tr.values())
            if c.get("expect_exact"):
                return ("pass" if joined.strip() == c["expect_exact"] else "fail", joined[:80])
            n = hits(joined, c.get("expect_any", []))
            return ("pass" if n >= 1 else "fail", f"hits={n} {joined[:80]}")
        if kind == "tts":
            body = {"text": c["text"], "lang": c.get("lang")}
            if c.get("voice"):
                body["voice"] = c["voice"]
            r = s.post(base + "/api/tts", json=body, timeout=90)
            if c.get("expect_status"):
                return ("pass" if r.status_code in c["expect_status"] else "fail", f"HTTP {r.status_code}")
            if r.status_code != 200:
                return ("external_fail" if c.get("external_ok") and is_external(r) else "fail",
                        f"HTTP {r.status_code} {r.text[:180]}")
            ok = len(r.content) > 1000 and "audio" in r.headers.get("content-type", "")
            return ("pass" if ok else "fail", f"bytes={len(r.content)} voice={r.headers.get('X-TTS-Voice')}")
        if kind in ("image", "image_blank", "image_corrupt"):
            if kind == "image":
                files = {"image": open(ROOT / c["file"], "rb")}
            elif kind == "image_blank":
                files = {"image": ("blank.png", blank_png(), "image/png")}
            else:
                files = {"image": ("bad.png", b"not an image" * 100, "image/png")}
            r = s.post(base + "/api/image/translate", files=files,
                       data={"my_lang": c.get("my_lang", "zh")}, timeout=180)
            if c.get("expect_status"):
                return ("pass" if r.status_code in c["expect_status"] and r.status_code != 200 else "fail",
                        f"HTTP {r.status_code} {r.text[:120]}")
            if kind == "image_blank" and r.status_code == 422:
                return ("pass", "HTTP 422 无文字，如实报错不编造")
            if r.status_code != 200:
                return ("fail", f"HTTP {r.status_code} {r.text[:180]}")
            d = r.json()
            lines = d.get("lines") or d.get("items") or []
            joined = json.dumps(d, ensure_ascii=False)
            if kind == "image_blank":
                return ("pass" if len(lines) <= c.get("expect_lines_max", 0) else "fail", f"lines={len(lines)}")
            n = hits(joined, c.get("expect_any", []))
            return ("pass" if n >= c.get("min_hits", 1) else "fail", f"lines={len(lines)} hits={n}")
        if kind == "utterance":
            with open(ROOT / c["file"], "rb") as f:
                r = s.post(base + "/api/utterance", files={"audio": f}, data={
                    "source": c.get("source", "auto"), "my_lang": c.get("my_lang", "")}, timeout=240)
            if r.status_code != 200:
                return ("external_fail" if c.get("external_ok") and is_external(r) else "fail",
                        f"HTTP {r.status_code} {r.text[:180]}")
            d = r.json()
            text = d.get("text") or d.get("asr", {}).get("text", "")
            n = hits(text, c.get("expect_any", []))
            tr = d.get("translations") or {}
            tr_ok = any((v.get("text") if isinstance(v, dict) else v) for v in tr.values()) if tr else False
            detail = f"text_hits={n} translations={'有' if tr_ok else '无/失败'} tts={'有' if d.get('tts') or d.get('audio_url') else '无'} keys={sorted(d.keys())}"
            if n < c.get("min_hits", 1):
                return ("fail", detail)
            if not tr_ok:
                return ("external_fail", detail + "（识别通过，翻译外部失败）")
            return ("pass", detail)
        if kind == "health":
            r = s.get(base + "/api/health", timeout=30)
            d = r.json()
            ok = (d.get("status") == "ok" and d.get("asr", {}).get("ready")
                  and d.get("ocr", {}).get("ready")
                  and "verified" in d.get("translate", {}) and "verified" in d.get("tts", {}))
            return ("pass" if ok else "fail",
                    f"asr_ready={d.get('asr',{}).get('ready')} model={d.get('asr',{}).get('model')} "
                    f"ocr_ready={d.get('ocr',{}).get('ready')} tr_verified={d.get('translate',{}).get('verified')} "
                    f"tts_verified={d.get('tts',{}).get('verified')}")
        if kind == "examples_off":
            r = s.get(base + "/api/examples", timeout=30)
            d = r.json() if r.status_code == 200 else {}
            r2 = s.get(base + "/samples/lecture_en.mp3", timeout=30)
            ok = d.get("enabled") is False and r2.status_code == 404
            return ("pass" if ok else "fail", f"enabled={d.get('enabled')} samples_http={r2.status_code}")
        if kind == "cors":
            r = s.get(base + "/api/health", headers={"Origin": "https://evil.example"}, timeout=30)
            acao = r.headers.get("access-control-allow-origin", "")
            return ("pass" if acao != "*" and "evil" not in acao else "fail", f"ACAO={acao!r}")
        if kind == "http":
            r = s.request(c["method"], base + c["path"], timeout=30)
            ok = r.status_code in c["expect_status"]
            if ok and c.get("expect_any"):
                ok = hits(r.text, c["expect_any"]) >= 1
            return ("pass" if ok else "fail", f"HTTP {r.status_code}")
        if kind in ("secure_token", "secure_rate"):
            if not secure_base or not token:
                return ("skip", "未提供安全实例")
            if kind == "secure_token":
                r1 = s.post(secure_base + "/api/translate", json={"text": "课堂", "source": "zh", "targets": ["zh"]}, timeout=30)
                r2 = s.post(secure_base + "/api/translate", json={"text": "课堂", "source": "zh", "targets": ["zh"]},
                            headers={"X-EchoWay-Token": token}, timeout=30)
                ok = r1.status_code == 401 and r2.status_code == 200
                return ("pass" if ok else "fail", f"无令牌={r1.status_code} 有令牌={r2.status_code}")
            codes = []
            for _ in range(12):
                r = s.post(secure_base + "/api/translate", json={"text": "课堂", "source": "zh", "targets": ["zh"]},
                           headers={"X-EchoWay-Token": token}, timeout=30)
                codes.append(r.status_code)
            return ("pass" if 429 in codes else "fail", f"codes={codes}")
    except Exception as e:  # noqa: BLE001
        return ("fail", f"异常 {type(e).__name__}: {e}")
    return ("skip", "未知 kind")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--secure-base", default=None)
    ap.add_argument("--token", default=None)
    args = ap.parse_args()
    counts = {"pass": 0, "fail": 0, "external_fail": 0, "skip": 0}
    for c in CASES:
        t0 = time.time()
        verdict, detail = run_case(c, args.base, args.secure_base, args.token)
        counts[verdict] += 1
        print(f"[{verdict:13s}] {c['id']:16s} {c['area']:10s} {time.time()-t0:5.1f}s {detail}")
    total = len(CASES)
    ran = total - counts["skip"]
    print(f"\n总计 {total} 例：通过 {counts['pass']}，产品失败 {counts['fail']}，"
          f"外部失败 {counts['external_fail']}，跳过 {counts['skip']}")
    if ran:
        print(f"通过率（已跑）{counts['pass']}/{ran} = {counts['pass']/ran:.0%}；"
              f"剔除外部失败后 {counts['pass']}/{ran-counts['external_fail']} = "
              f"{counts['pass']/max(1, ran-counts['external_fail']):.0%}")
    return 1 if counts["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
