#!/usr/bin/env python3
"""EchoWay 单句延迟分段实测（12-27）：ASR / 翻译 / TTS / 字幕上屏 / 语音就绪。

两种链路：
  inline   —— 12-20~12-25 的单请求链路：POST /api/utterance 带 my_lang，
              服务端一次完成 ASR → 翻译 → TTS，字幕要等 TTS 合成完才上屏。
  deferred —— 12-27 起的两阶段链路（前端实际行为）：先 POST /api/utterance（不带 my_lang）
              拿 ASR + 翻译并立刻上屏（「字幕上屏」），再 POST /api/tts 合成朗读（「语音就绪」）。
              朗读后置，不阻塞字幕。

口径：
- 每个样例跑两轮：第 1 轮 = 冷（本进程内该句的翻译 / TTS 尚未命中缓存），
  第 2 轮 = 热（翻译与 TTS 命中缓存；ASR 没有缓存，仍真实推理）。
- 「字幕上屏」「语音就绪」用客户端墙钟（从发出请求到拿到对应结果）；
  「服务端合计」= 服务端自报耗时（total_ms；deferred 为 total_ms + X-TTS-Ms）；
  「其他开销」= 服务端合计 − ASR − 翻译 − TTS（上传 / JSON / 服务端杂项）。
- 建议每测一种链路前重启服务（清空进程内翻译 / TTS 缓存），冷 / 热口径才准确。

用法：
  python tools/latency_breakdown.py --mode inline
  python tools/latency_breakdown.py --mode deferred --out _research/latency_deferred.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
TZ = timezone(timedelta(hours=8))

CASES = [
    {"key": "yue", "label": "粤语课堂 → 英文朗读", "file": "lecture_yue.mp3", "source": "yue", "my_lang": "en"},
    {"key": "zh", "label": "普通话课堂 → 英文朗读", "file": "lecture_zh.mp3", "source": "zh", "my_lang": "en"},
    {"key": "en", "label": "英文课堂 → 中文朗读", "file": "lecture_en.mp3", "source": "en", "my_lang": "zh"},
    {"key": "mixed", "label": "中英混说 → 英文朗读", "file": "lecture_mixed.mp3", "source": "auto", "my_lang": "en"},
]
REPS = [("cold", "冷"), ("hot", "热")]


def _pick_text(entry) -> str:
    if isinstance(entry, dict):
        text = entry.get("text")
        if isinstance(text, str) and text.strip():
            return text
    return ""


def read_plan(asr_lang: str, text: str, translations: dict, my_lang: str) -> tuple[str | None, str | None]:
    """与 web/js/util.js 的 readPlan 语义一致：返回 (朗读文本, 朗读语言)。"""
    lang = asr_lang if asr_lang in ("yue", "zh", "en") else "zh"
    tr = translations or {}
    if my_lang == "en":
        if lang == "en":
            return text, "en"
        en = _pick_text(tr.get("en"))
        return (en, "en") if en else (None, None)
    if lang in ("zh", "yue"):
        return text, my_lang
    zh = _pick_text(tr.get("zh"))
    return (zh, my_lang) if zh else (None, None)


def _mt_ms(translations: dict) -> int:
    vals = []
    for entry in (translations or {}).values():
        if isinstance(entry, dict) and entry.get("text") is not None and isinstance(entry.get("ms"), (int, float)):
            vals.append(int(entry["ms"]))
    return max(vals) if vals else 0


def _providers(translations: dict) -> dict:
    return {k: (v.get("provider") if isinstance(v, dict) else None) for k, v in (translations or {}).items()}


def _http(base: str, path: str) -> str:
    return base.rstrip("/") + path


def fetch_health(base: str, timeout: float) -> dict:
    try:
        r = requests.get(_http(base, "/api/health"), timeout=timeout)
        r.raise_for_status()
        return r.json()
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}


def run_inline(base: str, case: dict, timeout: float) -> dict:
    path = SAMPLES / case["file"]
    files = {"audio": (case["file"], path.read_bytes(), "audio/mpeg")}
    data = {"source": case["source"], "my_lang": case["my_lang"], "targets": "zh,en", "rate": "+0%"}
    t0 = time.perf_counter()
    r = requests.post(_http(base, "/api/utterance"), files=files, data=data, timeout=timeout)
    wall = time.perf_counter() - t0
    r.raise_for_status()
    d = r.json()
    asr = d.get("asr") or {}
    asr_ms = int(asr.get("asr_ms") or 0)
    trans = d.get("translations") or {}
    mt_ms = _mt_ms(trans)
    tts = d.get("tts") if isinstance(d.get("tts"), dict) else None
    tts_ms = int(tts.get("ms") or 0) if tts and tts.get("audio_url") else None
    tts_err = d.get("tts_error") or (tts.get("error") if tts else None)
    total_ms = int(d.get("total_ms") or 0)
    server_total = total_ms
    overhead = server_total - asr_ms - mt_ms - (tts_ms or 0)
    return {
        "case": case["key"],
        "label": case["label"],
        "asr_lang": asr.get("language"),
        "asr_ms": asr_ms,
        "mt_ms": mt_ms,
        "mt_providers": _providers(trans),
        "tts_ms": tts_ms,
        "tts_cached": bool(tts_ms == 0) if tts_ms is not None else None,
        "tts_error": tts_err,
        "server_total_ms": server_total,
        "server_caption_ms": (server_total - tts_ms) if tts_ms is not None else total_ms,
        "overhead_ms": overhead,
        # inline：整条请求返回时字幕才上屏，语音也同时就绪
        "caption_wall_s": round(wall, 2),
        "audio_wall_s": round(wall, 2),
        "client_wall_s": round(wall, 2),
    }


def run_deferred(base: str, case: dict, timeout: float) -> dict:
    path = SAMPLES / case["file"]
    files = {"audio": (case["file"], path.read_bytes(), "audio/mpeg")}
    # 不传 my_lang（或传 off）：服务端只做 ASR + 翻译，不内联 TTS
    data = {"source": case["source"], "my_lang": "off", "targets": "zh,en", "rate": "+0%"}
    t0 = time.perf_counter()
    r = requests.post(_http(base, "/api/utterance"), files=files, data=data, timeout=timeout)
    caption_wall = time.perf_counter() - t0
    r.raise_for_status()
    d = r.json()
    asr = d.get("asr") or {}
    asr_ms = int(asr.get("asr_ms") or 0)
    trans = d.get("translations") or {}
    mt_ms = _mt_ms(trans)
    caption_server_ms = int(d.get("total_ms") or 0)
    text = str(asr.get("text") or "")
    read_text, _read_lang = read_plan(str(asr.get("language") or ""), text, trans, case["my_lang"])

    tts_wall = 0.0
    tts_ms = None
    tts_cached = None
    tts_voice = None
    tts_error = None
    tts_attempts = 0
    if read_text:
        body = {"text": read_text.strip()[:1000], "lang": case["my_lang"], "rate": "+0%"}
        for attempt in range(1, 3):
            tts_attempts = attempt
            tt0 = time.perf_counter()
            try:
                rr = requests.post(_http(base, "/api/tts"), json=body, timeout=timeout)
                tts_wall += time.perf_counter() - tt0
                if rr.status_code != 200:
                    tts_error = f"HTTP {rr.status_code}: {rr.text[:160]}"
                    continue
                tts_ms = int(rr.headers.get("X-TTS-Ms") or 0)
                tts_cached = rr.headers.get("X-TTS-Cached") == "1"
                tts_voice = rr.headers.get("X-TTS-Voice") or ""
                tts_error = None
                break
            except requests.RequestException as e:  # noqa: PERF203
                tts_wall += time.perf_counter() - tt0
                tts_error = f"{type(e).__name__}: {e}"
    else:
        tts_error = "没有可朗读文本（翻译暂不可用）"

    server_total_ms = caption_server_ms + (tts_ms or 0)
    overhead_ms = server_total_ms - asr_ms - mt_ms - (tts_ms or 0)
    audio_wall = caption_wall + tts_wall
    return {
        "case": case["key"],
        "label": case["label"],
        "asr_lang": asr.get("language"),
        "asr_ms": asr_ms,
        "mt_ms": mt_ms,
        "mt_providers": _providers(trans),
        "tts_ms": tts_ms,
        "tts_cached": tts_cached,
        "tts_voice": tts_voice,
        "tts_attempts": tts_attempts,
        "tts_error": tts_error,
        "server_total_ms": server_total_ms,
        "server_caption_ms": caption_server_ms,
        "overhead_ms": overhead_ms,
        # deferred：字幕先上屏（= /api/utterance 返回），朗读后置（+ /api/tts）
        "caption_wall_s": round(caption_wall, 2),
        "tts_wall_s": round(tts_wall, 2),
        "audio_wall_s": round(audio_wall, 2),
        "client_wall_s": round(audio_wall, 2),
    }


def _fmt(v, nd=2):
    return "—" if v is None else f"{v:.{nd}f}"


def _row_md(fields: list[str]) -> str:
    return "| " + " | ".join(fields) + " |"


def print_table(rows: list[dict], mode: str) -> None:
    head = ["场景", "轮次", "ASR(s)", "翻译(s)", "TTS(s)", "字幕上屏(s)", "语音就绪(s)", "服务端合计(s)", "其他开销(s)", "备注"]
    print("| " + " | ".join(head) + " |")
    print("|" + "|".join(["---"] * len(head)) + "|")
    for r in rows:
        tts_txt = "—"
        note = ""
        if r.get("tts_ms") is not None:
            tts_txt = f"{r['tts_ms'] / 1000:.2f}"
            if r.get("tts_cached"):
                tts_txt += "（缓存）"
        if r.get("tts_error"):
            note = f"TTS 失败：{str(r['tts_error'])[:48]}"
        if mode == "deferred" and r.get("tts_attempts") and r["tts_attempts"] > 1:
            note = (note + "；" if note else "") + f"TTS 第 {r['tts_attempts']} 次尝试成功"
        fields = [
            r["label"],
            r["_rep_label"],
            _fmt(r["asr_ms"] / 1000),
            _fmt(r["mt_ms"] / 1000),
            tts_txt,
            _fmt(r["caption_wall_s"]),
            _fmt(r["audio_wall_s"]),
            _fmt(r["server_total_ms"] / 1000),
            _fmt(r["overhead_ms"] / 1000),
            note or "—",
        ]
        print(_row_md(fields))
    # 平均行（按轮次）
    for rep, rep_label in REPS:
        sub = [r for r in rows if r["_rep"] == rep]
        if not sub:
            continue
        ok_tts = [r for r in sub if r.get("tts_ms") is not None]
        avg = lambda key, src=sub: sum(r[key] for r in src) / len(src) if src else None  # noqa: E731
        tts_avg = (sum(r["tts_ms"] for r in ok_tts) / len(ok_tts) / 1000) if ok_tts else None
        fields = [
            f"平均（{len(sub)} 例）",
            rep_label,
            _fmt(avg("asr_ms") / 1000),
            _fmt(avg("mt_ms") / 1000),
            _fmt(tts_avg),
            _fmt(avg("caption_wall_s")),
            _fmt(avg("audio_wall_s")),
            _fmt(avg("server_total_ms") / 1000),
            _fmt(avg("overhead_ms") / 1000),
            f"TTS 成功 {len(ok_tts)}/{len(sub)}" if len(ok_tts) != len(sub) else "—",
        ]
        print(_row_md(fields))


def main() -> int:
    ap = argparse.ArgumentParser(description="EchoWay 单句延迟分段实测")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--mode", choices=["inline", "deferred"], required=True)
    ap.add_argument("--timeout", type=float, default=90.0)
    ap.add_argument("--out", default="")
    ap.add_argument("--cases", default="", help="只跑指定场景，逗号分隔：yue,zh,en,mixed")
    args = ap.parse_args()

    base = args.base_url.rstrip("/")
    health = fetch_health(base, min(args.timeout, 20))
    if health.get("error") or health.get("status") != "ok":
        print(f"[FAIL] 服务不可用：{health}", file=sys.stderr)
        return 1
    asr_state = (health.get("asr") or {})
    if not asr_state.get("ready"):
        print(f"[FAIL] ASR 尚未就绪：{asr_state}", file=sys.stderr)
        return 1

    wanted = [k for k in args.cases.split(",") if k] if args.cases else []
    cases = [c for c in CASES if not wanted or c["key"] in wanted]

    runner = run_inline if args.mode == "inline" else run_deferred
    print(f"模式：{args.mode}｜服务：{base}｜ASR={asr_state.get('model')} load={asr_state.get('load_ms')}ms"
          f"｜翻译={((health.get('translate') or {}).get('provider'))}"
          f"｜TTS={((health.get('tts') or {}).get('provider'))}", flush=True)

    rows: list[dict] = []
    for case in cases:
        for rep, rep_label in REPS:
            print(f"  跑 {case['key']} / {rep_label} …", end="", flush=True)
            try:
                row = runner(base, case, args.timeout)
            except Exception as e:  # noqa: BLE001
                print(f"\n  [WARN] {case['key']}/{rep} 失败：{type(e).__name__}: {e}", flush=True)
                continue
            row["_rep"] = rep
            row["_rep_label"] = rep_label
            rows.append(row)
            print(f" 字幕 {row['caption_wall_s']:.2f}s / 语音 {row['audio_wall_s']:.2f}s"
                  f"（ASR {row['asr_ms'] / 1000:.2f} / MT {row['mt_ms'] / 1000:.2f} / TTS "
                  f"{'—' if row.get('tts_ms') is None else f'{row['tts_ms'] / 1000:.2f}'}）", flush=True)

    print()
    print_table(rows, args.mode)

    out_obj = {
        "generated_at": datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S %z"),
        "base_url": base,
        "mode": args.mode,
        "health": {
            "asr": asr_state,
            "translate": health.get("translate"),
            "tts": health.get("tts"),
            "ocr": health.get("ocr"),
        },
        "rows": rows,
    }
    if args.out:
        out_path = Path(args.out)
        if not out_path.is_absolute():
            out_path = ROOT / out_path
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(out_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n已写入 {out_path}")
    fail = sum(1 for r in rows if r.get("tts_error"))
    return 0 if (rows and fail == 0) else (2 if rows else 1)


if __name__ == "__main__":
    raise SystemExit(main())
