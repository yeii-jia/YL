#!/usr/bin/env python3
"""EchoWay 演示视频录制器。

真实链路：Playwright 驱动真实 Chrome 打开真实 EchoWay 服务；Chrome「假麦克风」注入
samples/wav/lecture_yue.wav 模拟现场讲话；旁白由 edge-tts 神经语音合成；ffmpeg 把
录屏、旁白与 ASS 字幕合成 MP4（另出 SRT）。

用法：
    python app.py                              # 另开终端启动服务
    python tools/record_demo.py --profile short        # 1 分钟核心功能（CP2）
    python tools/record_demo.py --profile walkthrough  # 2–3 分钟完整流程（CP3）
    python tools/record_demo.py --selftest             # 自检：不启动服务，只验证旁白/字幕/合成
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import imageio_ffmpeg

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

ROOT = Path(__file__).resolve().parents[1]
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
SAMPLES = ROOT / "samples"
SLIDES = ROOT / "docs" / "demo" / "slides"
DEMO_DIR = ROOT / "docs" / "demo"
CACHE = ROOT / ".cache" / "demo"

NARR_VOICE = "zh-CN-XiaoxiaoNeural"
NARR_RATE = "+8%"
FAKE_MIC_VOICE = "zh-HK-WanLungNeural"
FAKE_MIC_TEXT = "各位同学早晨，欢迎嚟到今日嘅 AI 课堂。"

VIEW_W, VIEW_H = 1440, 900

# ----------------------------------------------------------------------------
# 旁白脚本（文本即字幕；时间轴由实际录制时间戳决定）
# ----------------------------------------------------------------------------
TITLE_NARR = (
    "在香港的课堂里，粤语、普通话和英语，常常挤在同一句话里。"
    "我们做了「一路同声 EchoWay」，一个能听、能看、也能说的三语同传助手。"
)
PROBLEM_NARR = (
    "内地来的同学听不懂粤语授课，国际交换生跟不上中英夹杂，听障同学更是没有实时字幕。"
    "现有工具要么复制粘贴，要么把整段录音上传云端，中英混说常常识别不稳，也很少面向无障碍。"
)
LIVE_NARR = (
    "打开网页，切到自动聆听。老师用粤语讲课，EchoWay 在本机做静音断句并实时识别，十几秒内，中英文双语字幕出现在屏幕上。"
    "每一句都标注了识别语言、来源，以及识别、翻译、朗读三个阶段的真实耗时。"
    "语音识别完全在本地完成，音频不会离开这台电脑；翻译和朗读才需要联网。"
    "每句话都可以点一下重听，换一种收听语言，朗读也就跟着换了。"
)
LISTEN_NARR = "我的收听语言选普通话，耳机里就会用普通话朗读；换成 English，就听到英文。"
EN_NARR = "再点一段英文演讲。英文原句和中文译文同样实时出现，当前收听语言是 English，就用英文朗读；每一句的识别、翻译、朗读耗时，也都是本次请求的真实测量值。"
MIXED_NARR = "遇到中英混说的课堂，像 large language model 和 real-time translation 这样的术语，也能完整识别并翻译，不会因为夹了英文就断掉。"
BIGSCREEN_NARR = "点一下课堂大屏，字幕变成投屏模式，教室最后一排也看得清。"
A11Y_NARR = "听障和低视力同学可以放大字号、开启高对比，字幕区域支持读屏软件自动播报。下课前，一键导出双语课堂笔记。"
PHOTO_MENU_NARR = (
    "还有菜单和告示。切到拍照翻译，选一张茶餐厅菜单：本机 OCR 框出每一行文字，逐行翻译成英文；"
    "点「全部朗读」，还能一次听完整份菜单。"
)
PHOTO_NOTICE_NARR = "英文告示也能反过来翻成中文，还可以选择中文、粤语或英文朗读。语音、图像和文字，共用同一条翻译与朗读管线。"
SYSTEM_NARR = (
    "技术上，EchoWay 用本机 Whisper 做粤、普、英识别，本机 PP-OCR 认字，在线机器翻译负责中英互译，"
    "Edge 神经语音负责朗读。全链路真实调用，不需要任何 API Key，按 README 一条命令就能跑起来。"
)
OUTRO_NARR = "一路同声 EchoWay，让每一种语言，都被听见，也被看见。队伍一路，香港见。"

SHORT_TITLE_NARR = "在香港的课堂里，粤语、普通话和英语常常混在一句话里。"
SHORT_LIVE_NARR = (
    "这是一路同声 EchoWay。选一段粤语课堂示例，本机实时识别，十几秒内，中英双语字幕出现在屏幕上；"
    "每一句都显示真实的识别、翻译和朗读耗时。语音识别完全在本机完成，音频不出这台电脑。"
)
SHORT_EN_NARR = (
    "再点一段英文演讲。英文原句和中文译文同样实时出现，朗读用普通话播报；"
    "耗时都来自真实请求。"
)
SHORT_BIGSCREEN_NARR = "一键投屏成大字号课堂字幕，听障和低视力同学也能用。"
SHORT_PHOTO_NARR = (
    "还有拍照翻译。选一张茶餐厅菜单：本机 OCR 框出每一行，逐行翻译成英文，"
    "还能用语音读出来。"
)
SHORT_OUTRO_NARR = "一路同声 EchoWay，让每一种语言都被听见、被看见。"


def walkthrough_scenes():
    return [
        {"id": "title", "narr": TITLE_NARR, "actions": [("slide", "title")], "tail": 0.35},
        {"id": "problem", "narr": PROBLEM_NARR, "actions": [("slide", "problem")], "tail": 0.35},
        {"id": "live", "narr": LIVE_NARR, "actions": [("app", None), ("live", None)], "tail": 0.6},
        {"id": "listen", "narr": LISTEN_NARR,
         "actions": [("set_my_lang", "zh"), ("replay_last", None), ("set_my_lang", "en"), ("replay_last", None)], "tail": 0.5},
        {"id": "en", "narr": EN_NARR, "actions": [("sample", "en")], "tail": 0.6},
        {"id": "mixed", "narr": MIXED_NARR, "actions": [("sample", "mixed")], "tail": 0.6},
        {"id": "bigscreen", "narr": BIGSCREEN_NARR, "actions": [("bigscreen", None)], "tail": 0.5},
        {"id": "a11y", "narr": A11Y_NARR, "actions": [("a11y", None)], "tail": 0.6},
        {"id": "photo_menu", "narr": PHOTO_MENU_NARR, "actions": [("tab", "photo"), ("photo", "menu")], "tail": 0.7},
        {"id": "photo_notice", "narr": PHOTO_NOTICE_NARR, "actions": [("photo", "notice")], "tail": 0.7},
        {"id": "system", "narr": SYSTEM_NARR, "actions": [("slide", "system")], "tail": 0.35},
        {"id": "outro", "narr": OUTRO_NARR, "actions": [("slide", "outro")], "tail": 1.0},
    ]


def short_scenes():
    return [
        {"id": "title", "narr": SHORT_TITLE_NARR, "actions": [("slide", "title")], "tail": 0.25},
        {"id": "live", "narr": SHORT_LIVE_NARR, "actions": [("app", None), ("sample", "yue")], "tail": 0.5},
        {"id": "en", "narr": SHORT_EN_NARR, "actions": [("sample", "en")], "tail": 0.5},
        {"id": "bigscreen", "narr": SHORT_BIGSCREEN_NARR, "actions": [("bigscreen", None)], "tail": 0.4},
        {"id": "photo", "narr": SHORT_PHOTO_NARR, "actions": [("tab", "photo"), ("photo", "menu")], "tail": 0.6},
        {"id": "outro", "narr": SHORT_OUTRO_NARR, "actions": [("slide", "outro")], "tail": 1.0},
    ]


# ----------------------------------------------------------------------------
# 音频工具
# ----------------------------------------------------------------------------
def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    kw.setdefault("capture_output", True)
    kw.setdefault("text", True)
    kw.setdefault("encoding", "utf-8", )
    kw.setdefault("errors", "replace")
    p = subprocess.run(cmd, **kw)
    if p.returncode != 0:
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(cmd)}\n{p.stderr[-2000:]}")
    return p


def media_duration(path: Path) -> float:
    p = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", p.stderr)
    if not m:
        raise RuntimeError(f"cannot read duration of {path}: {p.stderr[-500:]}")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


async def _tts(text: str, out: Path, voice: str = NARR_VOICE, rate: str = NARR_RATE) -> None:
    import edge_tts
    com = edge_tts.Communicate(text, voice, rate=rate)
    await com.save(str(out))


def narration_audio(text: str, voice: str = NARR_VOICE, rate: str = NARR_RATE) -> Path:
    """生成（或命中缓存）一段旁白 mp3。"""
    NARR_CACHE = CACHE / "narration"
    NARR_CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{voice}|{rate}|{text}".encode("utf-8")).hexdigest()[:16]
    out = NARR_CACHE / f"{key}.mp3"
    if not out.exists() or out.stat().st_size < 1000:
        for attempt in range(3):
            try:
                asyncio.run(_tts(text, out, voice, rate))
                if out.exists() and out.stat().st_size > 1000:
                    break
            except Exception as e:  # noqa: BLE001
                print(f"  [tts] 旁白合成失败（{attempt+1}/3）: {e}")
                time.sleep(1.5)
        else:
            raise RuntimeError("旁白合成失败：请检查网络（edge-tts）")
    return out


def decode_wav(src: Path, dst: Path, sr: int = 44100) -> None:
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
         "-ar", str(sr), "-ac", "1", "-acodec", "pcm_s16le", str(dst)])


def ensure_fake_mic() -> Path:
    """生成录制用短粤语 WAV（约 5–7 秒，一次 VAD 断句即可出字幕）。"""
    d = CACHE / "fake_mic"
    d.mkdir(parents=True, exist_ok=True)
    out = d / "fake_mic_yue.wav"
    if out.exists() and out.stat().st_size > 10000:
        return out
    mp3 = d / "fake_mic_yue.mp3"
    for attempt in range(3):
        try:
            asyncio.run(_tts(FAKE_MIC_TEXT, mp3, FAKE_MIC_VOICE, "+10%"))
            if mp3.exists() and mp3.stat().st_size > 1000:
                break
        except Exception as e:  # noqa: BLE001
            print(f"  [tts] 假麦克风素材合成失败（{attempt+1}/3）: {e}")
            time.sleep(1.5)
    if not mp3.exists():
        raise RuntimeError("假麦克风素材合成失败（edge-tts 网络？）")
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(mp3),
         "-ar", "16000", "-ac", "1", "-acodec", "pcm_s16le", str(out)])
    return out


def build_narration_track(scenes_meta, out_wav: Path, sr: int = 44100) -> float:
    """按实际录制时间戳把旁白拼成一条音轨。

    scenes_meta: [{text, start(rel to rec start), dur, gap}]，start 为秒。
    """
    import wave
    chunks: list[bytes] = []
    pos = 0.0
    wav_dir = CACHE / "narration_wav"
    wav_dir.mkdir(parents=True, exist_ok=True)
    gap_bytes = lambda sec: b"\x00\x00" * int(round(sec * sr))
    for meta in scenes_meta:
        start = max(meta["start"], pos)
        if start > pos:
            chunks.append(gap_bytes(start - pos))
            pos = start
        wav_path = wav_dir / (meta["audio"].stem + ".wav")
        if not wav_path.exists():
            decode_wav(meta["audio"], wav_path, sr)
        with wave.open(str(wav_path), "rb") as w:
            frames = w.readframes(w.getnframes())
        chunks.append(frames)
        pos += len(frames) / (2 * sr)
    total = max(pos, scenes_meta[-1]["end"]) if scenes_meta else pos
    if total > pos:
        chunks.append(gap_bytes(total - pos))
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(chunks))
    return total


# ----------------------------------------------------------------------------
# 字幕（ASS / SRT）
# ----------------------------------------------------------------------------
def _ass_time(t: float) -> str:
    t = max(t, 0.0)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _srt_time(t: float) -> str:
    t = max(t, 0.0)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    ms = int(round((t - int(t)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def split_caption(text: str, max_chars: int = 30) -> list[str]:
    """按标点把旁白切成适合两行以内的字幕块。"""
    text = text.replace("\n", " ").strip()
    clauses = re.split(r"(?<=[，。；：！？、—…])", text)
    clauses = [c.strip() for c in clauses if c.strip()]
    chunks: list[str] = []
    cur = ""
    for c in clauses:
        if cur and len(cur) + len(c) > max_chars:
            chunks.append(cur)
            cur = c
        else:
            cur += c
    if cur:
        chunks.append(cur)
    # 超长块再均分
    out: list[str] = []
    for ch in chunks:
        if len(ch) <= max_chars + 8:
            out.append(ch)
        else:
            n = (len(ch) + max_chars - 1) // max_chars
            step = (len(ch) + n - 1) // n
            out.extend(ch[i:i + step] for i in range(0, len(ch), step))
    return out


def _ass_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("{", "｛").replace("}", "｝")


def caption_events(scenes_meta) -> list[dict]:
    """按旁白时长按字数比例分配每块字幕的时间。"""
    events = []
    for meta in scenes_meta:
        text = meta["text"]
        dur = meta["dur"]
        start0 = meta["start"]
        parts = split_caption(text)
        total_chars = sum(len(p) for p in parts) or 1
        cur = start0
        for p in parts:
            seg = dur * len(p) / total_chars
            events.append({"start": cur, "end": cur + seg - 0.04, "text": p})
            cur += seg
    return events


def write_ass(events: list[dict], path: Path, font: str = "Microsoft YaHei") -> None:
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {VIEW_W}
PlayResY: {VIEW_H}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Narr,{font},32,&H00F2F6FA,&H000000FF,&H00120B0A,&H8C000000,-1,0,0,0,100,100,0.6,0,1,2.4,1.4,2,70,70,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for ev in events:
        txt = _ass_escape(ev["text"])
        # 较长字幕拆成两行
        if len(txt) > 18:
            mid = len(txt) // 2
            for sep in ("，", "、", "—", " ", "："):
                idx = txt.rfind(sep, 0, mid + 4)
                if idx >= 6:
                    mid = idx + 1
                    break
            txt = txt[:mid] + "\\N" + txt[mid:]
        lines.append(f"Dialogue: 0,{_ass_time(ev['start'])},{_ass_time(ev['end'])},Narr,,0,0,0,,{txt}")
    path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")


def write_srt(events: list[dict], path: Path) -> None:
    out = []
    for i, ev in enumerate(events, 1):
        out.append(f"{i}\n{_srt_time(ev['start'])} --> {_srt_time(ev['end'])}\n{ev['text']}\n")
    path.write_text("\n".join(out), encoding="utf-8")


# ----------------------------------------------------------------------------
# 录屏执行
# ----------------------------------------------------------------------------
class Demo:
    def __init__(self, page, base_url: str, shots_dir: Path | None = None):
        self.page = page
        self.base = base_url.rstrip("/")
        self.shots = shots_dir
        self._shot_idx = 0
        self.scene: dict = {}

    # -------- 小工具 --------
    def shot(self, name: str) -> None:
        if not self.shots:
            return
        self.shots.mkdir(parents=True, exist_ok=True)
        self._shot_idx += 1
        try:
            self.page.screenshot(path=str(self.shots / f"{self._shot_idx:02d}-{name}.png"))
        except Exception:  # noqa: BLE001
            pass

    def sleep(self, s: float) -> None:
        self.page.wait_for_timeout(int(s * 1000))

    def caption_count(self) -> int:
        return len(self.page.query_selector_all('[data-testid="caption-card"]'))

    def wait_idle(self, timeout: float = 35.0) -> None:
        """等待 pending 消失（没有正在处理的语音）。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            pend = self.page.query_selector('[data-testid="feed-pending"]')
            visible = pend is not None and pend.is_visible()
            if not visible:
                return
            self.page.wait_for_timeout(150)

    def wait_caption(self, n: int, timeout: float = 40.0, wait_idle: bool = True) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.caption_count() >= n:
                if wait_idle:
                    self.wait_idle(timeout=15)
                return True
            self.page.wait_for_timeout(200)
        print(f"  [warn] 等待第 {n} 条字幕超时（当前 {self.caption_count()} 条）")
        return False

    # -------- 场景动作 --------
    def act(self, kind: str, arg):
        fn = getattr(self, f"do_{kind}", None)
        if fn is None:
            raise ValueError(f"unknown action: {kind}")
        fn(arg)

    def do_slide(self, name: str):
        url = (SLIDES / f"{name}.html").as_uri()
        self.page.goto(url, wait_until="load")
        self.sleep(0.65)

    def do_app(self, _=None):
        self.page.goto(self.base + "/", wait_until="domcontentloaded")
        deadline = time.time() + 45
        ready = False
        while time.time() < deadline:
            st = self.page.query_selector('[data-testid="engine-status"]')
            if st and st.get_attribute("data-state") == "ready":
                ready = True
                break
            self.page.wait_for_timeout(250)
        if not ready:
            print("  [warn] /api/health 未就绪，继续录制（可能显示离线提示）")
        self.sleep(1.0)

    def do_tab(self, name: str):
        el = self.page.query_selector(f'[data-testid="tab-{name}"]')
        if el:
            el.click()
        self.sleep(0.7)

    def do_live(self, _=None):
        auto = self.page.query_selector('[data-testid="mode-auto"]')
        if auto:
            auto.click()
            self.sleep(0.3)
        before = self.caption_count()
        mic = self.page.query_selector('[data-testid="mic-btn"]')
        if not mic:
            raise RuntimeError("找不到 mic-btn")
        mic.click()  # 开始自动聆听
        self.sleep(0.6)
        # 自动聆听时 pending 会随下一段录音一直在，不能等 idle；出第一句就停
        self.wait_caption(before + 1, timeout=40, wait_idle=False)
        self.sleep(1.0)
        self.shot("live-captions")
        mic = self.page.query_selector('[data-testid="mic-btn"]')
        if mic:
            mic.click()  # 停止
        self.sleep(0.6)
        self.wait_idle(timeout=25)

    def do_set_my_lang(self, lang: str):
        el = self.page.query_selector('[data-testid="my-lang"]')
        if el is None:
            return
        tag = el.evaluate("e => e.tagName.toLowerCase()")
        if tag == "select":
            try:
                el.select_option(lang)
            except Exception:  # noqa: BLE001
                el.select_option(label=lang) if False else None
        else:
            opt = self.page.query_selector(f'[data-testid="my-lang"] [data-lang="{lang}"]') or \
                  self.page.query_selector(f'[data-testid="my-lang-{lang}"]')
            if opt:
                opt.click()
        self.sleep(0.45)

    def do_replay_last(self, _=None):
        cards = self.page.query_selector_all('[data-testid="caption-card"]')
        if not cards:
            self.sleep(1.0)
            return
        btn = cards[-1].query_selector('[data-testid="card-replay"]')
        if btn:
            btn.click()
        self.sleep(2.6)

    def do_sample(self, name: str):
        before = self.caption_count()
        btn = self.page.query_selector(f'[data-testid="sample-{name}"]')
        if not btn:
            raise RuntimeError(f"找不到 sample-{name}")
        btn.click()
        self.sleep(0.4)
        self.wait_caption(before + 1, timeout=45)
        self.sleep(1.0)
        self.shot(f"sample-{name}")

    def do_bigscreen(self, _=None):
        btn = self.page.query_selector('[data-testid="bigscreen-btn"]')
        if not btn:
            raise RuntimeError("找不到 bigscreen-btn")
        btn.click()
        self.sleep(0.8)
        overlay = self.page.query_selector('[data-testid="bigscreen"]')
        visible = overlay is not None and overlay.is_visible()
        if visible:
            # 让大屏保持到这段旁白说完再退出，避免「一键投屏」只闪一下
            target = float(self.scene.get("dur", 0) or 0) + 0.25
            held = 0.8
            while held < target - 0.15:
                step = min(0.3, target - 0.15 - held)
                time.sleep(step)
                held += step
            self.shot("bigscreen")
            self.page.keyboard.press("Escape")
            self.sleep(0.45)
            if overlay.is_visible():
                ex = self.page.query_selector('[data-testid="bigscreen-exit"]')
                if ex:
                    ex.click()
                self.sleep(0.4)
        else:
            self.sleep(2.5)

    def do_a11y(self, _=None):
        for _ in range(2):
            b = self.page.query_selector('[data-testid="font-plus"]')
            if b:
                b.click()
                self.sleep(0.35)
        c = self.page.query_selector('[data-testid="contrast-toggle"]')
        if c:
            c.click()
            self.sleep(0.6)
        self.shot("a11y")
        ex = self.page.query_selector('[data-testid="export-btn"]')
        if ex:
            try:
                with self.page.expect_download(timeout=8000) as dl:
                    ex.click()
                d = dl.value
                dl_dir = CACHE / "downloads"
                dl_dir.mkdir(parents=True, exist_ok=True)
                d.save_as(str(dl_dir / (d.suggested_filename or "echoway-notes.md")))
                print(f"  [download] 导出成功: {d.suggested_filename}")
            except Exception as e:  # noqa: BLE001
                print(f"  [warn] 导出下载未捕获: {e}")
        self.sleep(0.8)

    def do_photo(self, kind: str):
        keys = ("菠萝油", "茶餐厅", "菜单", "$12", "Menu") if kind == "menu" else ("Hackathon", "Workshop", "工作坊", "研讨", "Room 301")
        # 图片朗读跟随「我的收听语言」：菜单选 English（读英文译文），告示选普通话（读中文译文）。
        # 与旁白一致，同时真实演示「切换朗读语言 → 重新合成 TTS」。
        read_lang = "en" if kind == "menu" else "zh"
        label = "English" if read_lang == "en" else "普通话"
        before = self.page.inner_text('[data-testid="ocr-lines"]') if self.page.query_selector('[data-testid="ocr-lines"]') else ""
        btn = self.page.query_selector(f'[data-testid="photo-sample-{kind}"]')
        if btn is not None and not btn.is_visible():
            # 一张图处理完后示例按钮会隐藏：先点「返回示例」回到空闲态
            rst = self.page.query_selector('[data-testid="photo-reset"]')
            if rst is not None:
                rst.click()
                self.sleep(0.6)
                btn = self.page.query_selector(f'[data-testid="photo-sample-{kind}"]')
        if not btn:
            raise RuntimeError(f"找不到 photo-sample-{kind}")
        btn.click()
        deadline = time.time() + 45
        ok = False
        while time.time() < deadline:
            el = self.page.query_selector('[data-testid="ocr-lines"]')
            if el:
                # 等待结果变成目标图片的内容（且不同于上一张）
                txt = el.inner_text()
                if any(k in txt for k in keys):
                    ok = True
                    break
            self.page.wait_for_timeout(250)
        if not ok:
            print(f"  [warn] 等待 photo {kind} 结果超时")
        # 点击收听语言 chip；若已是该语言，前端不会重跑，直接继续
        chip = self.page.query_selector(f'[data-photo-lang="{read_lang}"]')
        if chip is not None:
            chip.click()
        deadline = time.time() + 30
        ready = False
        while time.time() < deadline:
            tm = self.page.query_selector('#photo-timings')
            sp = self.page.query_selector('[data-testid="photo-speak-all"]')
            el = self.page.query_selector('[data-testid="ocr-lines"]')
            tm_txt = tm.inner_text() if tm is not None else ''
            if (label in tm_txt and sp is not None and not sp.is_disabled()
                    and el is not None and any(k in el.inner_text() for k in keys)):
                ready = True
                break
            self.page.wait_for_timeout(200)
        if not ready:
            print(f"  [warn] 等待 photo {kind} 切换朗读语言（{label}）超时")
        self.sleep(2.2)
        self.shot(f"photo-{kind}")
        sp = self.page.query_selector('[data-testid="photo-speak-all"]')
        if sp:
            sp.click()
            self.sleep(2.4)


# ----------------------------------------------------------------------------
# 主流程
# ----------------------------------------------------------------------------
def record(profile: str, base_url: str, out_mp4: Path, fake_mic: Path | None,
           shots_dir: Path | None, keep_tmp: bool, headless: bool) -> None:
    from playwright.sync_api import sync_playwright

    scenes = walkthrough_scenes() if profile == "walkthrough" else short_scenes()
    CACHE.mkdir(parents=True, exist_ok=True)

    print(f"[1/5] 合成旁白（{len(scenes)} 段，{NARR_VOICE}）…")
    for sc in scenes:
        sc["audio"] = narration_audio(sc["narr"])
        sc["dur"] = media_duration(sc["audio"])
        print(f"  - {sc['id']:12s} {sc['dur']:5.2f}s  {sc['narr'][:26]}…")

    tmp = Path(tempfile.mkdtemp(prefix="echoway_demo_"))
    video_dir = tmp / "video"
    video_dir.mkdir(parents=True, exist_ok=True)
    if fake_mic is None:
        fake_mic = ensure_fake_mic()
    print(f"[2/5] 录制中（Chrome 假麦克风：{fake_mic.name}）…")
    fake_args = [
        "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream",
        f"--use-file-for-fake-audio-capture={fake_mic}",
        "--autoplay-policy=no-user-gesture-required",
        "--no-first-run",
        "--no-default-browser-check",
    ]

    meta: list[dict] = []
    t_rec = None
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=headless, args=fake_args)
        t_rec = time.monotonic()
        ctx = browser.new_context(
            viewport={"width": VIEW_W, "height": VIEW_H},
            record_video_dir=str(video_dir),
            record_video_size={"width": VIEW_W, "height": VIEW_H},
            device_scale_factor=1,
            locale="zh-CN",
            accept_downloads=True,
            reduced_motion="reduce",
        )
        try:
            ctx.grant_permissions(["microphone"])
        except Exception:  # noqa: BLE001
            pass
        page = ctx.new_page()
        page.set_default_timeout(20000)
        demo = Demo(page, base_url, shots_dir)

        for sc in scenes:
            t0 = time.monotonic()
            print(f"  ▶ {sc['id']}")
            for kind, arg in sc["actions"]:
                demo.scene = sc
                demo.act(kind, arg)
            elapsed = time.monotonic() - t0
            narr = sc["dur"]
            body = max(elapsed, narr + 0.55)
            remain = body + sc.get("tail", 0.5) - elapsed
            if remain > 0:
                demo.sleep(remain)
            t1 = time.monotonic()
            meta.append({
                "id": sc["id"], "text": sc["narr"], "audio": sc["audio"],
                "start": round(t0 - t_rec, 3), "end": round(t1 - t_rec, 3),
                "dur": round(narr, 3),
            })
            print(f"    scene {t1 - t0:5.2f}s（旁白 {narr:5.2f}s，elapsed {elapsed:5.2f}s）")

        page.close()
        video = page.video
        ctx.close()
        browser.close()
        video_path = video.path()
    t_done = time.monotonic() - t_rec
    print(f"[3/5] 录屏完成（{t_done:.1f}s）→ {video_path}")

    # 旁白音轨 + 字幕
    print("[4/5] 拼接旁白与字幕…")
    for m in meta:
        m["start"] = min(m["start"], t_done)
        m["end"] = min(max(m["end"], m["start"] + 0.1), t_done)
    narr_wav = tmp / "narration.wav"
    build_narration_track(meta, narr_wav, sr=44100)
    events = caption_events(meta)
    ass_path = tmp / "subs.ass"
    srt_path = tmp / "subs.srt"
    write_ass(events, ass_path)
    write_srt(events, srt_path)

    # 合成
    print("[5/5] ffmpeg 合成 MP4（H.264 + AAC + 烧录字幕）…")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    vf = f"ass={ass_path.name}"
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(video_path), "-i", str(narr_wav),
        "-vf", vf,
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-r", "30", "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
        "-shortest", "-movflags", "+faststart", str(out_mp4),
    ]
    try:
        run(cmd, cwd=str(tmp))
    except RuntimeError as e:
        print("  [warn] ass 字幕烧录失败，改为无字幕合成：", str(e)[:1600], flush=True)
        cmd2 = [c for c in cmd if c not in ("-vf", vf)]
        run(cmd2, cwd=str(tmp))
    srt_out = out_mp4.with_suffix(".srt")
    shutil.copyfile(srt_path, srt_out)
    (out_mp4.with_suffix(".narration.json")).write_text(
        json.dumps({"profile": profile, "scenes": [
            {k: (str(v) if isinstance(v, Path) else v) for k, v in m.items()} for m in meta
        ]}, ensure_ascii=False, indent=2), encoding="utf-8")
    dur = media_duration(out_mp4)
    print(f"✅ 完成：{out_mp4}（{dur:.1f}s，{out_mp4.stat().st_size/1e6:.1f}MB）+ {srt_out.name}")
    if not keep_tmp:
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print(f"   临时文件保留在：{tmp}")


def selftest() -> None:
    """自检：不用服务，仅验证 edge-tts 旁白、ASS 字幕、ffmpeg 合成。"""
    from playwright.sync_api import sync_playwright

    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="echoway_selftest_"))
    print("· 取标题卡截图…")
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        pg = b.new_page(viewport={"width": VIEW_W, "height": VIEW_H})
        pg.goto((SLIDES / "title.html").as_uri())
        pg.wait_for_timeout(1200)
        img = tmp / "title.png"
        pg.screenshot(path=str(img))
        b.close()
    print("· 合成旁白…")
    text = "在香港的课堂里，粤语、普通话和英语，常常挤在同一句话里。我们做了「一路同声 EchoWay」。"
    audio = narration_audio(text)
    dur = media_duration(audio)
    print(f"  旁白 {dur:.2f}s")
    print("· 拼 6 秒测试视频（截图循环）…")
    vid = tmp / "v.mp4"
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-loop", "1", "-framerate", "30", "-t", "9.5",
         "-i", str(img), "-vf", "scale=1440:900,format=yuv420p", "-c:v", "libx264", "-preset", "ultrafast",
         "-crf", "26", str(vid)])
    meta = [{"id": "t", "text": text, "audio": audio, "start": 0.3, "end": min(9.5, 0.3 + dur + 0.3), "dur": dur}]
    narr_wav = tmp / "nar.wav"
    build_narration_track(meta, narr_wav)
    events = caption_events(meta)
    write_ass(events, tmp / "subs.ass")
    out = ROOT / "_research" / "demo_selftest.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(vid), "-i", str(narr_wav),
         "-vf", "ass=subs.ass", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out)], cwd=str(tmp))
    print(f"✅ 自检完成：{out}（{media_duration(out):.1f}s）")
    # 抽一帧验证字幕是否烧录成功
    frame = out.parent / "demo_selftest_frame.jpg"
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-ss", "2.0", "-i", str(out), "-frames:v", "1", str(frame)])
    print(f"   抽帧：{frame}")
    shutil.rmtree(tmp, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="EchoWay 演示视频录制器")
    ap.add_argument("--profile", choices=["short", "walkthrough"], default="walkthrough")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--out", default=None)
    ap.add_argument("--fake-mic", default=None,
                    help="假麦克风 WAV（默认自动生成约 6s 的短粤语课堂句，一次断句即出字幕）")
    ap.add_argument("--shots-dir", default=str(ROOT / "docs" / "screenshots"))
    ap.add_argument("--no-shots", action="store_true")
    ap.add_argument("--keep-tmp", action="store_true")
    ap.add_argument("--headed", action="store_true", help="显示浏览器窗口（默认无头）")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        selftest()
        return
    out = (Path(args.out) if args.out else DEMO_DIR / (
        "echoway-walkthrough.mp4" if args.profile == "walkthrough" else "echoway-demo-60s.mp4")).resolve()
    shots = None if args.no_shots else Path(args.shots_dir).resolve()
    fake_mic = Path(args.fake_mic).resolve() if args.fake_mic else None
    if fake_mic is not None and not fake_mic.exists():
        raise SystemExit(f"假麦克风文件不存在：{fake_mic}")
    record(args.profile, args.base_url, out, fake_mic, shots, args.keep_tmp, not args.headed)


if __name__ == "__main__":
    main()
