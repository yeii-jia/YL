# -*- coding: utf-8 -*-
"""本机 OCR：RapidOCR（PP-OCR ONNX，中英文检测 + 识别），输出原图像素坐标框。

- 图片只在内存中处理（PIL 解码 → numpy → RapidOCR），不落盘；
- 大图先等比缩放到最长边 ≤ ECHOWAY_OCR_MAX_SIDE（默认 1920），识别后坐标换算回原图；
- 同一视觉行的多个文本框（如菜单「菜名 + 价格」）合并成一行，box 取并集外接矩形；
- 输出按从上到下、从左到右排序；box 顺序为左上、右上、右下、左下。
"""
from __future__ import annotations

import io
import logging
import threading
import time

import numpy as np
from PIL import Image, ImageOps

from . import config

log = logging.getLogger("echoway.ocr")


class OCRError(RuntimeError):
    def __init__(self, message: str, code: str = "ocr_failed", status: int = 500):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


_engine = None
_ready = False
_error: str | None = None
_init_lock = threading.Lock()
_run_lock = threading.Lock()  # RapidOCR/onnxruntime 会话串行使用，避免并发抢占 CPU
_load_ms = 0


def _init_engine():
    global _engine, _ready, _error, _load_ms
    with _init_lock:
        if _ready or _engine is not None:
            return
        t0 = time.perf_counter()
        try:
            from rapidocr_onnxruntime import RapidOCR  # 延迟导入
            _engine = RapidOCR()
            _ready = True
            _error = None
            _load_ms = int(round((time.perf_counter() - t0) * 1000))
            log.info("RapidOCR 就绪，初始化耗时 %d ms", _load_ms)
        except Exception as e:  # 引擎初始化失败：OCR 端点返回可读错误
            _error = f"{type(e).__name__}: {e}"
            log.exception("RapidOCR 初始化失败")


def preload() -> None:
    """后台预加载 RapidOCR（由 lifespan 调用，不阻塞 /api/health）。"""
    threading.Thread(target=_init_engine, name="ocr-preload", daemon=True).start()


def status() -> dict:
    """供 /api/health 使用，不触发加载。"""
    info = {"engine": "rapidocr", "ready": bool(_ready), "load_ms": int(_load_ms)}
    if _error:
        info["error"] = _error
    return info


# ---------------------------------------------------------------------------
# 行合并
# ---------------------------------------------------------------------------
def _is_cjk(ch: str) -> bool:
    return "\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff"


def _merge_rows(items: list[dict], img_w: int, img_h: int) -> list[dict]:
    """把同一视觉行的文本框合并成一行（按 y 中心聚类，x 从左到右拼接）。"""
    if not items:
        return []
    items = sorted(items, key=lambda it: ((it["y0"] + it["y1"]) / 2.0, it["x0"]))
    rows: list[list[dict]] = []
    for it in items:
        cy = (it["y0"] + it["y1"]) / 2.0
        hh = max(1.0, it["y1"] - it["y0"])
        placed = False
        if rows:
            row = rows[-1]
            rcy = sum((r["y0"] + r["y1"]) / 2.0 for r in row) / len(row)
            rh = min(max(1.0, r["y1"] - r["y0"]) for r in row)
            # 垂直中心接近（相对较小行高的一半以内）且水平不重叠，视为同一行
            if abs(cy - rcy) <= max(8.0, 0.5 * min(hh, rh)):
                row.append(it)
                placed = True
        if not placed:
            rows.append([it])

    merged: list[dict] = []
    for row in rows:
        row.sort(key=lambda it: it["x0"])
        x0 = min(r["x0"] for r in row)
        y0 = min(r["y0"] for r in row)
        x1 = max(r["x1"] for r in row)
        y1 = max(r["y1"] for r in row)
        text = " ".join(r["text"].strip() for r in row if r["text"].strip())
        score = sum(r["score"] for r in row) / len(row)
        merged.append({
            "source": text,
            "box": [[int(round(x0)), int(round(y0))], [int(round(x1)), int(round(y0))],
                    [int(round(x1)), int(round(y1))], [int(round(x0)), int(round(y1))]],
            "score": round(float(score), 4),
            "_y": y0,
            "_x": x0,
        })
    merged.sort(key=lambda r: (r["_y"], r["_x"]))
    for r in merged:
        r.pop("_y", None)
        r.pop("_x", None)
    return merged


# ---------------------------------------------------------------------------
# 对外接口
# ---------------------------------------------------------------------------
def recognize(image_bytes: bytes) -> dict:
    """识别图片文字。返回 {"lines", "width", "height", "ocr_ms"}；失败抛 OCRError。"""
    if not image_bytes:
        raise OCRError("图片为空", code="empty_image", status=400)
    if not _ready:
        _init_engine()
    if not _ready or _engine is None:
        raise OCRError(f"OCR 引擎未就绪：{_error or '初始化失败'}", code="ocr_not_ready", status=503)

    t0 = time.perf_counter()
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
        img = ImageOps.exif_transpose(img)  # 手机照片的 EXIF 方向
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        elif img.mode == "L":
            img = img.convert("RGB")
        orig_w, orig_h = img.size
    except Exception as e:
        raise OCRError(f"无法解析图片（支持 png/jpg/webp）：{type(e).__name__}: {e}",
                       code="invalid_image", status=400)
    if orig_w <= 0 or orig_h <= 0:
        raise OCRError("图片尺寸非法", code="invalid_image", status=400)

    # 大图缩放（坐标后续换算回原图）
    max_side = config.OCR_MAX_SIDE
    scale = 1.0
    work = img
    if max_side > 0 and max(orig_w, orig_h) > max_side:
        scale = max_side / float(max(orig_w, orig_h))
        work = img.resize((max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale)))),
                          Image.LANCZOS)
    arr = np.asarray(work.convert("RGB"))

    try:
        with _run_lock:
            result, _elapse = _engine(arr)
    except Exception as e:
        log.exception("RapidOCR 推理失败")
        raise OCRError(f"文字识别失败：{type(e).__name__}: {e}", code="ocr_failed", status=500)

    ms = int(round((time.perf_counter() - t0) * 1000))
    items: list[dict] = []
    for entry in (result or []):
        try:
            box, text, score = entry[0], entry[1], entry[2]
            if not text or not str(text).strip():
                continue
            pts = [(float(p[0]) / scale, float(p[1]) / scale) for p in box]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            items.append({
                "text": str(text).strip(),
                "score": float(score),
                "x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys),
            })
        except Exception:  # 单条解析失败不影响整图
            continue

    if config.OCR_MERGE_ROWS:
        lines = _merge_rows(items, orig_w, orig_h)
    else:
        lines = []
        for it in sorted(items, key=lambda r: (r["y0"], r["x0"])):
            lines.append({
                "source": it["text"],
                "box": [[int(round(it["x0"])), int(round(it["y0"]))],
                        [int(round(it["x1"])), int(round(it["y0"]))],
                        [int(round(it["x1"])), int(round(it["y1"]))],
                        [int(round(it["x0"])), int(round(it["y1"]))]],
                "score": round(float(it["score"]), 4),
            })

    log.info("OCR 完成：%dx%d，识别 %d 行，耗时 %d ms", orig_w, orig_h, len(lines), ms)
    return {"lines": lines, "width": orig_w, "height": orig_h, "ocr_ms": ms}


def detect_source_lang(lines: list[dict]) -> str:
    """按 OCR 文本判定整图语言：zh（中文/粤语为主）| en | mixed。"""
    cjk = 0
    latin = 0
    for ln in lines:
        t = ln.get("source", "")
        cjk += sum(1 for ch in t if _is_cjk(ch))
        latin += sum(1 for ch in t if ch.isascii() and ch.isalpha())
    if cjk == 0 and latin == 0:
        return "zh"
    if cjk == 0:
        return "en"
    if latin == 0:
        return "zh"
    ratio = cjk / float(cjk + latin)
    if ratio >= 0.65:
        return "zh"
    if ratio <= 0.25:
        return "en"
    return "mixed"
