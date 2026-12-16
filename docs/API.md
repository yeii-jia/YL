# EchoWay API 契约 (v1)

后端：FastAPI，默认监听 `http://127.0.0.1:8000`，同时托管 `web/` 静态资源。
所有 API 前缀 `/api`，JSON UTF-8。错误统一返回：

```json
{ "error": { "code": "asr_failed", "message": "可读的错误说明" } }
```
（HTTP 4xx/5xx；前端需展示中文提示并允许重试。）

## 语言代码
`yue` 粤语 / `zh` 普通话（中文） / `en` English。请求里的 `source` 可为 `auto|yue|zh|en`。

---

## GET `/api/health`
返回服务状态、已加载模型、可朗读音色、上限。前端启动时调用一次。

```json
{
  "status": "ok",
  "name": "EchoWay",
  "version": "0.1.0",
  "asr": { "engine": "faster-whisper", "model": "small", "device": "cpu", "compute_type": "int8", "ready": true, "load_ms": 2300 },
  "translate": { "provider": "mymemory", "fallback": "local", "ready": true },
  "tts": { "provider": "edge-tts", "ready": true },
  "ocr": { "engine": "rapidocr", "ready": true },
  "voices": [
    { "id": "zh-HK-HiuGaaiNeural", "lang": "yue", "label": "粤语 · 晓佳（女声）" },
    { "id": "zh-HK-WanLungNeural", "lang": "yue", "label": "粤语 · 云龙（男声）" },
    { "id": "zh-CN-XiaoxiaoNeural", "lang": "zh", "label": "普通话 · 晓晓（女声）" },
    { "id": "zh-CN-YunxiNeural", "lang": "zh", "label": "普通话 · 云希（男声）" },
    { "id": "en-US-AriaNeural", "lang": "en", "label": "English · Aria (US 女声)" },
    { "id": "en-US-GuyNeural", "lang": "en", "label": "English · Guy (US 男声)" },
    { "id": "en-GB-SoniaNeural", "lang": "en", "label": "English · Sonia (UK 女声)" }
  ],
  "limits": { "max_audio_mb": 25, "max_image_mb": 12, "max_text_chars": 1000 }
}
```
`ready` 为 false 时仍可启动服务（端点会返回可读错误）。**音色列表以 serverside 为准**，前端不要写死（可内置同一份兜底）。

---

## POST `/api/asr`
`multipart/form-data`：
- `audio`: 音频文件（webm/opus、mp3、wav、m4a、ogg 皆可）
- `language`: 可选，`auto`(默认) | `yue` | `zh` | `en`

响应 `200`：
```json
{
  "text": "各位同学早晨，欢迎嚟到今日嘅课堂。",
  "language": "zh",
  "language_probability": 0.93,
  "duration_ms": 3420,
  "asr_ms": 1860,
  "segments": [ { "text": "各位同学早晨，欢迎嚟到今日嘅课堂。", "start": 0.0, "end": 3.4 } ]
}
```
- `language` 必须是 `yue|zh|en` 之一。Whisper 对中文语音可能识别为 `zh`；若 `language` 请求为 `yue` 且检测为中文，则返回 `yue`。检测为 `en` 返回 `en`。
- `text` 为空（静音）时返回 `text: ""`，前端忽略该条。
- 音频时长建议 ≤ 30s（单次分段）。

---

## POST `/api/translate`
`application/json`：
```json
{ "text": "各位同学早晨，欢迎嚟到今日嘅课堂。", "source": "zh", "targets": ["en"] }
```
- `source`: `yue|zh|en|auto`。`en` 时目标通常为 `zh`；中文时目标为 `en`。允许 `targets` 包含 `["en","zh"]`（若目标与源同语系则原样返回，`ms: 0`）。
- 单次 `text` ≤ 1000 字符。

响应 `200`：
```json
{
  "source": "zh",
  "translations": {
    "en": { "text": "Good morning everyone, welcome to today's class.", "ms": 420, "provider": "mymemory" }
  },
  "total_ms": 420
}
```
失败时回退链：`mymemory` → 本地 NMT（若已安装/已下载）→ 503 错误。缓存命中时 `ms` 为 0 且 `provider` 可为 `"cache"`。

---

## POST `/api/tts`
`application/json`：`{ "text": "Good morning", "lang": "en", "voice": "en-US-AriaNeural", "rate": "+0%" }`（`voice` 可省略，按 `lang` 选默认音色；`rate` 可选 `-20%`~`+20%`）。
响应：`200`，`Content-Type: audio/mpeg`，响应体为 mp3 字节。耗时可通过响应头 `X-TTS-Ms` 返回。
失败时返回 JSON 错误（HTTP 502/503）；前端应容错（不阻塞字幕显示）。

---

## POST `/api/utterance`  ★ 实时同传主接口（一次往返：ASR → 翻译 → TTS）
`multipart/form-data`：
- `audio`: 音频文件
- `source`: `auto`(默认) | `yue` | `zh` | `en`
- `my_lang`: `yue` | `zh` | `en` —— 用户想收听/朗读的语言；若为空或 `off` 则不合成语音
- `voice`: 可选，指定 TTS 音色；缺省按 `my_lang` 选默认
- `targets`: 可选，逗号分隔，默认自动：源为中文 → `en`，源为 `en` → `zh`；也可传 `en,zh` 强制双语
- `rate`: 可选，TTS 语速

响应 `200`：
```json
{
  "id": "u_7f3a2c",
  "asr": {
    "text": "各位同学早晨，欢迎嚟到今日嘅课堂。",
    "language": "zh",
    "language_probability": 0.93,
    "duration_ms": 3420,
    "asr_ms": 1860,
    "segments": []
  },
  "translations": {
    "en": { "text": "Good morning everyone, welcome to today's class.", "ms": 420, "provider": "mymemory" }
  },
  "tts": {
    "lang": "en",
    "voice": "en-US-AriaNeural",
    "ms": 680,
    "audio_url": "/api/audio/u_7f3a2c",
    "text": "Good morning everyone, welcome to today's class."
  },
  "total_ms": 2960
}
```
- `tts` 可为 `null`（`my_lang` 为空/`off`，或 TTS 失败时 `tts: null`，并在顶层加 `"tts_error": "..."`，**不要让整个请求失败**）。
- `translations` 若翻译失败：该目标的值可为 `{ "text": null, "error": "..." }`；`asr.text` 仍照常返回。**朗读文本优先用 `tts.text`**：源语与 `my_lang` 一致时读原文，否则读译文。
- 音频保留在服务端内存缓存中供 `/api/audio/{id}` 读取（至少保留 15 分钟）。

`GET /api/audio/{id}` → `audio/mpeg` 字节；过期/不存在返回 404 JSON。

---

## POST `/api/image/translate`  ★ 拍照翻译
`multipart/form-data`：
- `image`: 图片（png/jpg/webp，≤ 12MB）
- `my_lang`: `yue` | `zh` | `en` 或 `off`（是否把译文读出来）
- `targets`: 可选，`en` / `zh` / 自动（中文图 → `en`；英文图 → `zh`；混合 → `en,zh`）

响应 `200`：
```json
{
  "id": "i_91be20",
  "width": 1024,
  "height": 768,
  "source_lang": "zh",
  "ocr_ms": 410,
  "translate_ms": 620,
  "lines": [
    {
      "source": "菠萝油",
      "box": [[120, 210], [260, 210], [260, 270], [120, 270]],
      "score": 0.98,
      "translations": { "en": { "text": "Pineapple bun", "ms": 200, "provider": "mymemory" } }
    }
  ],
  "tts": {
    "lang": "en",
    "voice": "en-US-AriaNeural",
    "ms": 900,
    "audio_url": "/api/audio/i_91be20",
    "text": "Pineapple bun. Milk tea. ..."
  },
  "total_ms": 1900
}
```
- `box` 为原图像素坐标 4 点（左上、右上、右下、左下）。
- `source_lang`: `zh`（中文/粤语为主）| `en` | `mixed`。
- 翻译策略：逐行翻译（每行尽量短）；`targets` 含 `en` 时英文译文；含 `zh` 时中文译文。若行本身已是目标语言，可原样返回。
- TTS 文本为所有行译文按顺序拼成的一段（过长时截断到约 300 字），`audio_url` 同上。
- 失败时：整图 OCR 失败 → 400/422 JSON；翻译失败时译文 `text: null`，仍返回 OCR 行。

---

## 静态资源
- `GET /` → `web/index.html`
- `GET /assets/...` → `web/` 下静态文件
- `GET /samples/...` → 仓库 `samples/` 目录（示例音频/图片，供前端"示例"按钮和演示用）
