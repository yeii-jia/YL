# EchoWay API 契约 (v1)

后端：FastAPI，默认监听 `http://127.0.0.1:8000`，同时托管 `web/` 静态资源。
所有 API 前缀 `/api`，JSON UTF-8。错误统一返回：

```json
{ "error": { "code": "asr_failed", "message": "可读的错误说明" } }
```
（HTTP 4xx/5xx；前端需展示中文提示并允许重试。）

## 语言代码
`yue` 粤语 / `zh` 普通话（中文） / `en` English。请求里的 `source` 可为 `auto|yue|zh|en`。

## 访问控制与限流（v1 · 2026-12-28 新增）
- **同源**：浏览器请求的 `Origin` 必须等于本服务来源，或命中 `ECHOWAY_ALLOWED_ORIGINS`（逗号分隔；兼容旧名 `ECHOWAY_CORS_ORIGINS`，两者合并解析）。没有 `Origin` 的本地脚本与健康检查可调用；带非法 `Origin` 的请求直接 `403 origin_not_allowed`，并在业务处理前拦截。
- **可选访问令牌**：设置 `ECHOWAY_ACCESS_TOKEN` 后，除 `GET /api/health` 外，所有 `/api/*` 需要 `X-EchoWay-Token: <token>` 或 `Authorization: Bearer <token>`。缺失返回 `401 auth_required`，错误返回 `401 invalid_token`。页面顶部会显示令牌输入框，令牌只保存到 `sessionStorage`。
- **限流**：按直连客户端 IP 的令牌桶（不信任 `X-Forwarded-For`），默认 `180` 次/分钟、突发 `60`；超限返回 `429 rate_limited` 与 `Retry-After`，可用 `ECHOWAY_RATE_LIMIT_PER_MIN` / `ECHOWAY_RATE_LIMIT_BURST` 调整（`0` 关闭）。反向代理部署时请在代理层按真实用户 IP 另做限流。
- 跨站预检 `OPTIONS` 只对合法来源返回 CORS 许可；允许的来源响应会带 `Access-Control-Allow-Origin`，并暴露 `X-TTS-Ms / X-TTS-Voice / X-TTS-Cached`。
- 本地脚本示例：`curl -H "X-EchoWay-Token: $ECHOWAY_ACCESS_TOKEN" -H "Content-Type: application/json" -d '{"text":"hello","source":"en","targets":["zh"]}' http://127.0.0.1:8000/api/translate`（`/api/health` 本身保持公开）。

---

## GET `/api/health`
返回服务状态、已加载模型、可朗读音色、上限。前端启动时调用一次。

```json
{
  "status": "ok",
  "name": "EchoWay",
  "version": "0.1.0",
  "asr": { "engine": "faster-whisper", "model": "small", "device": "cpu", "compute_type": "int8", "ready": true, "load_ms": 2300 },
  "translate": {
    "provider": "opendev",
    "fallback": "mymemory",
    "ready": true,
    "provider_order": ["opendev", "mymemory"],
    "opendev": { "enabled": true, "model": "deepseek-v4-flash", "base_url": "https://api.openai-next.com/v1", "timeout_sec": 25 },
    "local": { "ready": false, "enabled": false, "mode": "off" }
  },
  "tts": { "provider": "edge-tts", "configured": true, "ready": true, "verified": false, "fallback": null },
  "ocr": { "engine": "rapidocr", "ready": true },
  "auth": { "required": false, "ok": true },
  "examples_enabled": false,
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
`ready` 为 false 时仍可启动服务（端点会返回可读错误）。`tts.configured/ready=false` 表示既未安装 `edge-tts`、也未配置 AI TTS Key；此时字幕与翻译仍可用、朗读返回 `503 tts_unavailable`。当配置了 `ECHOWAY_AI_API_KEY` 时优先 AI TTS、失败自动回退 edge-tts；`verified` 只有本进程真实合成成功过才为 true。**音色列表以 serverside 为准**，前端不要写死（可内置同一份兜底）。
`translate` 提供方由环境变量决定：默认 `auto`——配置了 `ECHOWAY_AI_API_KEY`（兼容旧名 `ECHOWAY_OPENDEV_API_KEY`）时 `provider="opendev"`（主）`fallback="mymemory"`；未配置时 `provider="mymemory"`；也可用 `ECHOWAY_TRANSLATE_PROVIDER=opendev|ai|mymemory|local` 强制（`ai` 与 `opendev` 等价）。`opendev` 块只暴露 `enabled/model/base_url/timeout_sec`，**不回显 Key**。缺省模型为已验证的 `deepseek-v4-flash`。
`auth.required` 表示服务端是否启用访问令牌；`auth.ok` 表示本次 `/api/health` 请求携带的令牌是否有效。页面只在 `required=true` 且 `ok=false` 时显示令牌输入框。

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
    "en": { "text": "Good morning everyone, welcome to today's class.", "ms": 2610, "provider": "opendev" }
  },
  "total_ms": 2610
}
```
默认回退链：`opendev`（若配置 Key）→ `mymemory` → 本地 NMT（若已安装/已下载）→ 503 错误；失败时 `translations[tgt]` 为 `{ "text": null, "error": "翻译失败（zh→en）：opendev: …；mymemory: …" }`。缓存命中时 `ms` 为 0，`provider` 为 `"cache"`。`provider` 字段取值：`opendev` / `mymemory` / `local` / `cache` / `passthrough`（同语系或空文本原样返回）。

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
    "en": { "text": "Good morning everyone, welcome to today's class.", "ms": 2610, "provider": "opendev" }
  },
  "tts": null,
  "total_ms": 2960
}
```
- `tts` 可为 `null`（`my_lang` 为空/`off`，或 TTS 失败时 `tts: null`，并在顶层加 `"tts_error": "..."`，**不要让整个请求失败**）。
- `translations` 若翻译失败：该目标的值可为 `{ "text": null, "error": "..." }`；`asr.text` 仍照常返回。**朗读文本优先用 `tts.text`**：源语与 `my_lang` 一致时读原文，否则读译文。
- 音频保留在服务端内存缓存中供 `/api/audio/{id}` 读取（默认 10 分钟到期清理，可用 `ECHOWAY_AUDIO_TTL_SEC` 调整）。前端实时同传当前用 `my_lang=off` 只取 ASR + 翻译（`tts: null`），随后单独调用 `POST /api/tts` 朗读；兼容调用方仍可传 `my_lang=yue|zh|en` 让本端点内联返回 TTS。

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
      "translations": { "en": { "text": "Pineapple bun", "ms": 280, "provider": "opendev" } }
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
- 翻译策略：逐行翻译（每行尽量短）；`targets` 含 `en` 时英文译文；含 `zh` 时中文译文。若行本身已是目标语言，可原样返回。**OpenDev 为主时，同一目标语言的全部行在一次批量请求内完成**（`translate_ms` 为整批耗时，非逐行求和）；某行失败会回退 MyMemory 逐条补译，仍失败则该行 `text: null`。`translate_ms` 命中翻译缓存时可为 0。
- TTS 文本为所有行译文按顺序拼成的一段（过长时截断到约 300 字），`audio_url` 同上。
- 失败时：整图 OCR 失败 → 400/422 JSON；翻译失败时译文 `text: null`，仍返回 OCR 行。

---

## GET `/api/examples`
返回可选示例清单（示例数据与程序逻辑分离）。`ECHOWAY_EXAMPLES=0`（默认）时返回：
```json
{ "enabled": false, "audio": [], "photo": [] }
```
设为 `1` 后返回 `enabled: true` 与 4 条课堂音频、2 张图片示例（URL 均在 `/samples/` 下）；同时 `/samples/...` 才会被挂载，关闭时访问返回 404。开启示例时该接口与其他 `/api/*` 一样受访问令牌与限流保护。

---

## 静态资源
- `GET /` → `web/index.html`
- `GET /assets/...` → `web/` 下静态文件
- `GET /samples/...` → 仅在 `ECHOWAY_EXAMPLES=1` 时挂载的示例包目录（示例音频/图片，供前端"示例"按钮和演示用）；默认关闭时返回 404。
