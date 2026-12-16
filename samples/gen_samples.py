# -*- coding: utf-8 -*-
"""EchoWay 示例素材生成脚本（可重复运行）。

生成内容（全部落在 samples/ 目录）：
  - lecture_yue.mp3   / lecture_zh.mp3 / lecture_en.mp3 / lecture_mixed.mp3
      用 edge-tts 真实合成的神经语音（粤语男声 / 普通话女声 / 英文女声 / 粤英混说）
  - wav/*.wav         以上四段各转一份 16-bit PCM / 16kHz / 单声道 WAV（供"假麦克风"与上传测试）
  - menu_zh.png       港式茶餐厅中文菜单（PIL 绘制，暖色纸张质感，供 OCR + 拍照翻译演示）
  - notice_en.png     英文活动告示 / 幻灯片（PIL 绘制，供 OCR + 拍照翻译演示）
  - README.md         素材说明（文字稿、音色、用途、时长）

用法：
  python samples/gen_samples.py              # 生成全部（音频已存在时跳过，图片总是重绘）
  python samples/gen_samples.py --force      # 全部重新生成
  python samples/gen_samples.py --only audio # 只生成音频 / image / readme

依赖：edge-tts、imageio-ffmpeg（自带 ffmpeg 可执行文件）、pillow、numpy。
"""
from __future__ import annotations

import argparse
import asyncio
import random
import subprocess
import sys
import time
from pathlib import Path

import edge_tts
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
WAV_DIR = ROOT / "wav"

# ---------------------------------------------------------------------------
# 示例音频定义
# ---------------------------------------------------------------------------
# rate 为 edge-tts 语速参数；默认 +0%，保证时长落在设计区间内。
AUDIO_SAMPLES = [
    {
        "id": "lecture_yue",
        "file": "lecture_yue.mp3",
        "voice": "zh-HK-WanLungNeural",
        "voice_label": "粤语 · 云龙（男声，zh-HK）",
        "rate": "-10%",
        "title": "粤语课堂片段",
        "usage": "任务 A · 课堂同传（粤语讲师） / 任务 B · 粤→英 面对面",
        "text": "各位同学早晨，欢迎嚟到今日嘅 AI 课堂。今日我哋会一齐研究，点样用语音同图像，帮大家跨越语言嘅障碍。",
        "expected_lang": "yue（Whisper 通常检测为 zh）",
    },
    {
        "id": "lecture_zh",
        "file": "lecture_zh.mp3",
        "voice": "zh-CN-XiaoxiaoNeural",
        "voice_label": "普通话 · 晓晓（女声，zh-CN）",
        "rate": "+0%",
        "title": "普通话课堂片段",
        "usage": "任务 A · 课堂同传（普通话讲师） / 普通话→英文",
        "text": "大家好，欢迎来到今天的课堂。接下来我们会一起学习，如何用人工智能帮助同学们跨越语言的障碍。",
        "expected_lang": "zh",
    },
    {
        "id": "lecture_en",
        "file": "lecture_en.mp3",
        "voice": "en-US-AriaNeural",
        "voice_label": "English · Aria（US 女声）",
        "rate": "-10%",
        "title": "English lecture clip",
        "usage": "任务 A · 课堂同传（英文讲师） / English→中文",
        "text": "Good morning everyone, and welcome to today's workshop. In this session, we will explore how voice and vision models can help students follow a multilingual class.",
        "expected_lang": "en",
    },
    {
        "id": "lecture_mixed",
        "file": "lecture_mixed.mp3",
        "voice": "zh-HK-WanLungNeural",
        "voice_label": "粤语 · 云龙（男声，zh-HK）夹英文术语",
        "rate": "-4%",
        "title": "粤语 + 英文术语混说片段",
        "usage": "任务 A · 混说同传（验证中英混说识别与术语保留）",
        "text": "今日我哋会讲下 large language model 嘅应用，同埋点样做 real-time translation，帮同学更轻松咁跟上课堂。希望大家会钟意。",
        "expected_lang": "mixed（粤语为主，夹英文术语）",
    },
]

# 设计目标时长（秒），仅用于自检与 README 标注
DURATION_TARGET = {
    "lecture_yue": (12.0, 16.0),
    "lecture_zh": (10.0, 13.0),
    "lecture_en": (11.0, 14.0),
    "lecture_mixed": (10.0, 13.0),
}


# ---------------------------------------------------------------------------
# 音频：edge-tts 合成 + ffmpeg 转 WAV
# ---------------------------------------------------------------------------
async def _synth_mp3(text: str, voice: str, rate: str, out_path: Path, retries: int = 3) -> int:
    """调用 edge-tts 把文本合成为 mp3 字节并写入 out_path，返回音频字节数。"""
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            communicate = edge_tts.Communicate(text, voice, rate=rate)
            chunks: list[bytes] = []
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    chunks.append(chunk["data"])
            data = b"".join(chunks)
            if len(data) < 2000:
                raise RuntimeError(f"TTS 返回的音频过短（{len(data)} bytes）")
            out_path.write_bytes(data)
            return len(data)
        except Exception as exc:  # 网络抖动时重试
            last_err = exc
            print(f"  [warn] {out_path.name} 第 {attempt} 次合成失败：{type(exc).__name__}: {exc}")
            await asyncio.sleep(1.5 * attempt)
    raise RuntimeError(f"edge-tts 合成失败：{out_path.name}（{last_err}）")


def _ffmpeg_exe() -> str:
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    if not exe or not Path(exe).exists():
        raise RuntimeError("未找到 imageio-ffmpeg 自带的 ffmpeg，请先 pip install imageio-ffmpeg")
    return exe


def probe_duration(path: Path) -> float:
    """用 ffmpeg 读取音频时长（秒）。"""
    exe = _ffmpeg_exe()
    proc = subprocess.run(
        [exe, "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    # ffmpeg 把文件信息打在 stderr：Duration: 00:00:12.34, start: ...
    for line in (proc.stderr or "").splitlines():
        if "Duration:" in line:
            stamp = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = stamp.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    raise RuntimeError(f"无法读取 {path} 的时长：{(proc.stderr or '')[-300:]}")


def to_wav(mp3_path: Path, wav_path: Path) -> None:
    """转成 16-bit PCM / 16kHz / 单声道 WAV（供假麦克风 / 上传测试）。"""
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        _ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(mp3_path),
        "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", "-c:a", "pcm_s16le",
        str(wav_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


async def generate_audio(force: bool = False) -> dict[str, float]:
    """生成 4 段示例音频与对应 WAV，返回 {id: 时长秒}。"""
    WAV_DIR.mkdir(parents=True, exist_ok=True)
    durations: dict[str, float] = {}
    for item in AUDIO_SAMPLES:
        mp3_path = ROOT / item["file"]
        wav_path = WAV_DIR / (item["id"] + ".wav")
        if mp3_path.exists() and not force:
            print(f"  [skip] {item['file']} 已存在（--force 可重生成）")
        else:
            t0 = time.time()
            size = await _synth_mp3(item["text"], item["voice"], item["rate"], mp3_path)
            print(f"  [tts ] {item['file']}  {item['voice']}  {size/1024:.1f} KB  {int((time.time()-t0)*1000)} ms")
        dur = probe_duration(mp3_path)
        durations[item["id"]] = dur
        lo, hi = DURATION_TARGET[item["id"]]
        flag = "OK" if lo <= dur <= hi else f"超出目标 {lo:.0f}-{hi:.0f}s"
        print(f"  [dur ] {item['file']}  {dur:.2f}s  [{flag}]")
        if force or not wav_path.exists() or wav_path.stat().st_mtime < mp3_path.stat().st_mtime:
            to_wav(mp3_path, wav_path)
            print(f"  [wav ] wav/{wav_path.name}  {wav_path.stat().st_size/1024:.1f} KB")
    return durations


# ---------------------------------------------------------------------------
# 图片工具：纸张质感、字体
# ---------------------------------------------------------------------------
def _first_existing(candidates: list[str]) -> str:
    for c in candidates:
        if Path(c).exists():
            return c
    raise FileNotFoundError(f"找不到可用字体，候选：{candidates}")


FONT_CJK_BOLD = _first_existing([
    r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msjhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf", r"/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    r"/System/Library/Fonts/PingFang.ttc",
])
FONT_CJK = _first_existing([
    r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msjh.ttc",
    r"C:\Windows\Fonts\simsun.ttc", r"/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    r"/System/Library/Fonts/PingFang.ttc",
])
FONT_LATIN_BOLD = _first_existing([
    r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf",
    r"/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", FONT_CJK_BOLD,
])
FONT_LATIN = _first_existing([
    r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf",
    r"/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", FONT_CJK,
])


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size=size)


def _paper_background(width: int, height: int, base=(247, 238, 220), seed: int = 7) -> Image.Image:
    """生成带轻微纹理与暗角的暖色纸张背景。"""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    # 中心略亮、四角略暗的柔和渐变
    nx = (xx / width - 0.5) * 2
    ny = (yy / height - 0.5) * 2
    vignette = 1.0 - 0.10 * (nx ** 2 + ny ** 2)
    # 细微颗粒噪声 + 低频斑驳（纸张纤维感）
    grain = rng.normal(0, 5.0, size=(height, width)).astype(np.float32)
    low = rng.normal(0, 1.0, size=(height // 24 + 2, width // 24 + 2)).astype(np.float32)
    low_img = Image.fromarray(((low - low.min()) / (low.max() - low.min()) * 255).astype(np.uint8))
    low_img = low_img.resize((width, height), Image.BICUBIC).filter(ImageFilter.GaussianBlur(12))
    mottle = (np.asarray(low_img).astype(np.float32) / 255.0 - 0.5) * 14.0
    shade = (vignette * 255.0 + grain + mottle)
    img = np.zeros((height, width, 3), dtype=np.float32)
    for i, c in enumerate(base):
        img[:, :, i] = c + (shade - 255.0) * 0.55
    img = np.clip(img, 0, 255).astype(np.uint8)
    return Image.fromarray(img)


def _center_text(draw: ImageDraw.ImageDraw, cx: float, y: float, text: str,
                 font: ImageFont.FreeTypeFont, fill) -> tuple[int, int]:
    """以 cx 为中心水平居中绘制文本，返回 (bbox 宽, 高)。"""
    box = draw.textbbox((0, 0), text, font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    draw.text((cx - w / 2 - box[0], y - box[1]), text, font=font, fill=fill)
    return w, h


# ---------------------------------------------------------------------------
# 菜单图片：茶餐厅 · 是日精选
# ---------------------------------------------------------------------------
MENU_ITEMS = [
    ("菠萝油", "$12"),
    ("丝袜奶茶", "$18"),
    ("干炒牛河", "$48"),
    ("鲜虾云吞面", "$42"),
    ("冻柠茶", "$20"),
    ("西多士", "$28"),
    ("叉烧饭", "$45"),
    ("是日例汤", "$15"),
]


def make_menu_zh(out_path: Path) -> None:
    """绘制一张港式茶餐厅中文菜单（8 个菜名 + 价格，大字、干净、可 OCR）。"""
    W, H = 1080, 1640
    img = _paper_background(W, H, base=(248, 239, 221), seed=11)
    draw = ImageDraw.Draw(img)

    ink = (48, 31, 20)          # 深棕墨色
    red = (142, 38, 26)         # 港式招牌红
    red_soft = (168, 72, 52)
    muted = (128, 104, 78)

    # 双层装饰边框
    draw.rectangle([38, 38, W - 38, H - 38], outline=red, width=6)
    draw.rectangle([56, 56, W - 56, H - 56], outline=red_soft, width=2)

    # 顶部小标
    f_small = _font(FONT_CJK_BOLD, 30)
    _center_text(draw, W / 2, 92, "HONG KONG CAFE · EST. 1987", f_small, muted)

    # 主标题
    f_title = _font(FONT_CJK_BOLD, 96)
    _center_text(draw, W / 2, 146, "茶餐厅 · 是日精选", f_title, red)
    f_sub = _font(FONT_CJK, 36)
    _center_text(draw, W / 2, 274, "今日推介 · 堂食外卖同价", f_sub, ink)

    # 标题下的分隔饰线（菱形 + 双线）
    y_mid = 342
    draw.line([(120, y_mid), (W / 2 - 26, y_mid)], fill=red_soft, width=3)
    draw.line([(W / 2 + 26, y_mid), (W - 120, y_mid)], fill=red_soft, width=3)
    draw.polygon([(W / 2, y_mid - 11), (W / 2 + 13, y_mid), (W / 2, y_mid + 11), (W / 2 - 13, y_mid)], fill=red)

    # 菜品列表：单列，左菜名右价格，行距充足，避免 OCR 串行
    f_dish = _font(FONT_CJK_BOLD, 68)
    f_price = _font(FONT_CJK_BOLD, 66)
    y = 398
    row_h = 132
    left, right = 132, W - 128
    for idx, (dish, price) in enumerate(MENU_ITEMS):
        if idx % 2 == 0:
            # 极淡的斑马纹，帮助视觉分组，不干扰 OCR（RGBA 叠加后转回 RGB）
            band_h = row_h - 18
            band = Image.new("RGBA", (right - left + 40, band_h), (142, 38, 26, 14))
            over = img.convert("RGBA")
            over.alpha_composite(band, dest=(left - 20, y - 8))
            img = over.convert("RGB")
        draw = ImageDraw.Draw(img)
        # 菜名
        bbox = draw.textbbox((0, 0), dish, font=f_dish)
        ty = y + (row_h - 18 - (bbox[3] - bbox[1])) / 2 - bbox[1]
        draw.text((left, ty), dish, font=f_dish, fill=ink)
        # 价格右对齐
        pbox = draw.textbbox((0, 0), price, font=f_price)
        pw = pbox[2] - pbox[0]
        pty = y + (row_h - 18 - (pbox[3] - pbox[1])) / 2 - pbox[1]
        draw.text((right - pw - pbox[0], pty), price, font=f_price, fill=red)
        y += row_h

    # 底部信息
    y_foot = 1470
    draw.line([(120, y_foot), (W - 120, y_foot)], fill=red_soft, width=2)
    f_foot = _font(FONT_CJK, 34)
    _center_text(draw, W / 2, y_foot + 34, "热饮 · 冻饮 · 外卖自取", f_foot, ink)
    f_tiny = _font(FONT_CJK, 28)
    _center_text(draw, W / 2, y_foot + 92, "货币单位：港币 HKD", f_tiny, muted)

    img.save(out_path, "PNG", optimize=True)


# ---------------------------------------------------------------------------
# 告示图片：Hackathon Workshop（英文）
# ---------------------------------------------------------------------------
def make_notice_en(out_path: Path) -> None:
    """绘制一张英文活动告示 / 幻灯片（高对比、大字号、可 OCR）。"""
    W, H = 1280, 960
    img = _paper_background(W, H, base=(248, 246, 240), seed=23)
    draw = ImageDraw.Draw(img)

    navy = (18, 40, 78)
    navy_soft = (46, 74, 120)
    orange = (224, 106, 34)
    ink = (28, 34, 46)
    white = (252, 250, 244)

    # 顶部深蓝色横幅
    draw.rectangle([0, 0, W, 196], fill=navy)
    draw.rectangle([0, 196, W, 208], fill=orange)
    f_kicker = _font(FONT_LATIN_BOLD, 34)
    _center_text(draw, W / 2, 66, "NexusHK 2027  ·  Student Workshop", f_kicker, (250, 214, 170))

    # 主标题
    f_title = _font(FONT_LATIN_BOLD, 104)
    _center_text(draw, W / 2, 338, "Hackathon Workshop", f_title, navy)

    # 副标题
    f_sub = _font(FONT_LATIN_BOLD, 58)
    _center_text(draw, W / 2, 488, "Building Multilingual Voice Agents", f_sub, navy_soft)

    # 分隔线
    draw.line([(180, 606), (W - 180, 606)], fill=orange, width=5)

    # 时间地点
    f_time = _font(FONT_LATIN_BOLD, 46)
    _center_text(draw, W / 2, 664, "Friday 3:00 PM  ·  Room 301, Academic Building", f_time, ink)

    # 说明
    f_desc = _font(FONT_LATIN, 40)
    _center_text(draw, W / 2, 760, "Open to all students. Bring your laptop and your curiosity.", f_desc, ink)

    # 底部小字
    f_foot = _font(FONT_LATIN, 28)
    _center_text(draw, W / 2, 870, "EchoWay  ·  Voice & Multimodal Track  ·  Light refreshments provided", f_foot, navy_soft)

    img.save(out_path, "PNG", optimize=True)


# ---------------------------------------------------------------------------
# README
# ---------------------------------------------------------------------------
def write_readme(durations: dict[str, float]) -> None:
    lines: list[str] = []
    lines.append("# 示例素材（samples/）")
    lines.append("")
    lines.append("> 全部素材由 `samples/gen_samples.py` 真实生成：音频来自 **edge-tts 神经语音**（微软 Edge Neural TTS），"
                 "图片由 **PIL** 绘制。重新生成：`python samples/gen_samples.py --force`（需联网调用 edge-tts）。")
    lines.append("")
    lines.append("## 音频示例（MP3 + 16kHz/16-bit 单声道 WAV）")
    lines.append("")
    lines.append("| 文件 | 音色 | 时长 | 用途 |")
    lines.append("|---|---|---|---|")
    for item in AUDIO_SAMPLES:
        dur = durations.get(item["id"])
        dur_s = f"{dur:.1f}s" if dur else "—"
        lines.append(f"| `{item['file']}` / `wav/{item['id']}.wav` | {item['voice_label']}（`{item['voice']}`） | {dur_s} | {item['usage']} |")
    lines.append("")
    lines.append("### 文字稿")
    lines.append("")
    for item in AUDIO_SAMPLES:
        lines.append(f"**{item['title']}** — `{item['file']}`（{item['voice']}）")
        lines.append("")
        lines.append(f"> {item['text']}")
        lines.append("")
        lines.append(f"- 预期语言：{item['expected_lang']}")
        lines.append("")
    lines.append("`wav/` 下是与 MP3 等长的 **16-bit PCM · 16kHz · 单声道** WAV，用于浏览器「假麦克风」/上传测试"
                 "（`--use-fake-device-for-media-stream --use-file-for-fake-audio-capture=...wav` 或直接上传）。")
    lines.append("")
    lines.append("## 图片示例")
    lines.append("")
    lines.append("| 文件 | 说明 | 预期 OCR 文本（8 行菜名/价格或 4 行告示） |")
    lines.append("|---|---|---|")
    lines.append("| `menu_zh.png` | 港式茶餐厅中文菜单「茶餐厅 · 是日精选」，暖色纸张质感，8 个菜名 + 港币价格 | 菠萝油 $12 / 丝袜奶茶 $18 / 干炒牛河 $48 / 鲜虾云吞面 $42 / 冻柠茶 $20 / 西多士 $28 / 叉烧饭 $45 / 是日例汤 $15 |")
    lines.append("| `notice_en.png` | 英文活动告示 / 幻灯片「Hackathon Workshop — Building Multilingual Voice Agents」 | Hackathon Workshop / Building Multilingual Voice Agents / Friday 3:00 PM · Room 301, Academic Building / Open to all students. Bring your laptop and your curiosity. |")
    lines.append("")
    lines.append("图片用于拍照翻译（`POST /api/image/translate`）：本机 RapidOCR 检测 + 识别，再逐行翻译并 TTS 朗读。")
    lines.append("")
    lines.append("## 重新生成")
    lines.append("")
    lines.append("```powershell")
    lines.append("python samples/gen_samples.py            # 音频已存在则跳过，图片始终重绘")
    lines.append("python samples/gen_samples.py --force    # 全部重新合成（调用 edge-tts，需联网）")
    lines.append("python samples/gen_samples.py --only image")
    lines.append("```")
    lines.append("")
    lines.append("依赖：`edge-tts`、`imageio-ffmpeg`（自带 ffmpeg）、`pillow`、`numpy`。")
    lines.append("")
    (ROOT / "README.md").write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description="生成 EchoWay 示例音频与图片")
    parser.add_argument("--force", action="store_true", help="强制重新生成全部素材")
    parser.add_argument("--only", choices=["audio", "image", "readme"], default=None, help="只生成某一类")
    args = parser.parse_args()

    durations: dict[str, float] = {}
    if args.only in (None, "audio"):
        print("[1/3] 生成音频示例（edge-tts + ffmpeg）…")
        durations = asyncio.run(generate_audio(force=args.force))
    else:
        # 已存在音频时读取时长用于 README
        for item in AUDIO_SAMPLES:
            p = ROOT / item["file"]
            if p.exists():
                try:
                    durations[item["id"]] = probe_duration(p)
                except Exception:
                    pass

    if args.only in (None, "image"):
        print("[2/3] 生成图片示例（PIL）…")
        t0 = time.time()
        make_menu_zh(ROOT / "menu_zh.png")
        make_notice_en(ROOT / "notice_en.png")
        for name in ("menu_zh.png", "notice_en.png"):
            p = ROOT / name
            print(f"  [png ] {name}  {p.stat().st_size/1024:.1f} KB")
        print(f"  图片生成耗时 {int((time.time()-t0)*1000)} ms")

    if args.only in (None, "readme"):
        print("[3/3] 写入 samples/README.md …")
        write_readme(durations)

    print("完成。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
