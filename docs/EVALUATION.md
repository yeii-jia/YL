# 评测记录（EVALUATION）

> **历史评测（v0.1）**：主要实测日期为 2026-12-16 至 12-27，对应 v0.1 / 旧版 UI 与旧默认值（beam=5、缓存 20 分钟/1 小时等）；v0.2 合并后缓存 TTL 默认改为 10 分钟、新增 AI TTS 可选路径，但未在本机重做全套模型基准。文中的延迟、冒烟与 E2E 数字请作为历史基线阅读。

> EchoWay 一路同声 · v0.1.0 · 实测日期 **2026-12-16**（Asia/Shanghai）
> 本文记录「真实调用、无写死结果」的评测数据：自动化冒烟 `server/smoke_test.py`（48 项）+ 分模块基准 + 延迟对照。
> 选型背景、候选模型取舍与未评估项见 [`FEASIBILITY.md`](FEASIBILITY.md)。原始日志与基准 JSON 在 `_research/`（gitignore，不入库），可复现命令见文末。

## 1. 测试环境

| 项 | 值 |
|---|---|
| 机器 | AMD Ryzen 7 7735H（8C/16T，Radeon 核显，**无 GPU/CUDA**）· 15.2 GB RAM |
| 系统 | Windows 11 家庭版 中文版（10.0.26300）· PowerShell |
| Python | 3.12.10 |
| 服务 | v0.1.0 · `python app.py` · `127.0.0.1:8000` · 单进程 |
| 默认模型/引擎 | faster-whisper **small**（CPU int8，8 线程，VAD，beam 5）；MyMemory（本地 MT 关闭）；edge-tts 7.4.2；RapidOCR 1.4.4（onnxruntime CPU） |
| 关键依赖版本 | fastapi 0.140.9、uvicorn 0.51.0、python-multipart 0.0.34、faster-whisper 1.2.1（ctranslate2 4.9.3 / av 16.1.0）、edge-tts 7.4.2、rapidocr-onnxruntime 1.4.4、onnxruntime 1.32.0、opencv-python 4.13.0.92、numpy 2.4.6、pillow 11.3.0、requests 2.34.2、opencc-python-reimplemented 0.1.7、imageio-ffmpeg 0.6.0 |
| 启动耗时 | 服务可访问约 3s；ASR 就绪 +6.5s（`load_ms=6533`）；RapidOCR 初始化 1047ms |
| 网络 | huggingface.co 不通 → 自动 `HF_ENDPOINT=https://hf-mirror.com`；MyMemory、edge-tts 可达；Google 翻译不可用；无任何 API Key |

## 2. 自动化冒烟：48/48 通过

- 命令：先 `python app.py`（8000 端口），另开终端 `python server/smoke_test.py`；脚本只通过 HTTP 调用运行中的服务，校验返回内容/关键字/错误码/响应头，**不读取服务内部状态**。
- 最终运行：2026-12-16 09:24:36–09:26:08，整机空闲（无并发下载/录制），**48/48 通过**；09:42:13–09:44:10 复跑 **48/48 通过**；**14:27:57–14:29:12 在「图片朗读改按收听语言」的最终代码上再跑 48/48 通过**（health 2/2、static 4/4、asr 6/6、translate 8/8、tts 5/5、utterance 4/4、image 4/4、errors 15/15；`load_ms=5018`、`ocr load_ms=1480`、`provider=mymemory/local=False`、voices=7；image 用例 `menu_zh=en→en/Aria 读英文译文、yue→yue/WanLung 读中文原文`），日志 `_research/smoke_final.log`。
- 开发过程中的失败项均为**测试断言问题**，已修正并保留说明：① TTS 魔数断言按 `ff fb` 写，而 edge-tts 输出 MPEG-2 Layer III（`ff f3` 帧头 / 部分带 `ID3`），服务返回的 200 + 音频字节本来正常 → 断言改为 `ID3` 或 `ff f3/fb/f2/f0`；② `GET /api/asr` 原先被根挂载 StaticFiles 吞掉返回 404，已加 API 兜底路由返回 405 JSON（`method_not_allowed` + `Allow: POST`）；③ 图片 TTS 语义与断言不一致 → 统一为「按我的收听语言朗读」（见 §5 语义确认）。

| 分组 | 项数 | 通过 | 平均耗时 | 说明 |
|---|---|---|---|---|
| health | 2 | 2 | 22 ms | `/api/health` 秒回（<500ms），字段齐全 |
| static | 4 | 4 | 33 ms | `/`（web 首页）、`/samples/...` 音频与图片、静态资源 |
| asr | 6 | 6 | 4573 ms | 4 段示例（yue/zh/en/mixed）+ en auto + 静音空文本 |
| translate | 8 | 8 | 1256 ms | zh→en 长句/短句、en→zh、auto、同语系 passthrough、多 target、缓存 |
| tts | 5 | 5 | 1373 ms | 4 个音色（默认 + 指定）+ 缓存命中 |
| utterance | 4 | 4 | 7263 ms | 粤→en、英→zh、粤→yue（读原文）、zh→off（仅字幕） |
| image | 4 | 4 | 6064 ms | 菜单（含 TTS + 音色纠偏）、告示（含 TTS）、告示仅 OCR+翻译、坏图 400 |
| errors | 15 | 15 | 9 ms | 参数/上限/404/405/CORS 等契约错误 |
| **合计** | **48** | **48** | — | 无 5xx；无写死结果 |

**health 实测**（`GET /api/health`，22ms）：
`status=ok, name=EchoWay, version=0.1.0, asr={engine:faster-whisper, model:small, device:cpu, compute_type:int8, ready:true, load_ms:6533}, translate={provider:mymemory, fallback:null, ready:true, local:{enabled:false, mode:"off"}, provider_order:["mymemory"]}, tts={provider:edge-tts, ready:true}, ocr={engine:rapidocr, ready:true}, voices:7 个, limits:{max_audio_mb:25, max_image_mb:12, max_text_chars:1000}`。

## 3. ASR 评测（faster-whisper small，CPU int8）

### 3.1 服务内实测（`_research/smoke.log`，与基准脚本的差异见 §3.4）

| 用例 | 音频 | 请求 language | 检测(概率) | 返回 language | asr_ms | RTF | 识别文本（真实输出，已校验收到的关键字） | 判定 |
|---|---|---|---|---|---|---|---|---|
| 粤语课堂 | `lecture_yue.mp3` 12.19s | yue | zh(1.00) | **yue**（契约：请求 yue 检测中文） | 5392 | 0.44 | 「各位同学早晨,欢迎来到今天的 AI 课堂。今天我们会一起研究,怎样用语音和图像,帮大家跨越语言的障碍。」 | ✅ 关键词 课堂/语音/语言；语义完整、简体；「嚟到」→「来到」属书面化 |
| 普通话课堂 | `lecture_zh.mp3` 10.08s | zh | zh(1.00) | zh | 4715 | 0.47 | 「大家好,欢迎来到今天的课堂,接下来我们会一起学习如何用人工智能帮助同学们跨越语言的障碍。」 | ✅ 全对（课堂/语言/人工智能） |
| 英文 workshop | `lecture_en.mp3` 11.95s | en | en(1.00) | en | 3362 | 0.28 | "Good morning everyone and welcome to today's workshop. In this session, we will explore how voice and vision models can help students follow a multilingual class." | ✅ 全对；显式 en 不打语言检测，最快 |
| 粤英混说 | `lecture_mixed.mp3` 11.28s | auto | zh(0.993) | zh | 6250 | 0.55 | 「今日我地会讲下 Large Language Model 嘅应用同埋点样做 Real-Time Translation帮同学更轻重感跟上课堂…」 | ✅ 术语保留（large language model / real-time translation）；⚠️ 「更轻松」→「更轻重感」 |
| 英文 auto | `lecture_en.mp3` 11.95s | auto | en(0.995) | en | 5388 | 0.45 | 同上英文 | ✅（auto 多一次检测，比显式 en 慢约 2s） |
| 静音 | 2s 全零 wav | auto | en(0.37) | en | 2271 | — | `""`（空文本） | ✅ 不产生幻觉；前端忽略空文本 |

**语言识别**：粤语/混说稳定判为 `zh`（0.99+），英文 `en`（0.99+）；`auto` 下无 `yue` 检测（模型无粤语 token，见 §3.3）。`language` 请求值 `yue` 时返回 `yue`（实测 1.00）；`zh`/`en` 原样；未知值 → 400 `invalid_language`。

### 3.2 识别质量（对照文字稿）

| 参考 | small 输出 | 评价 |
|---|---|---|
| 各位同学早晨，欢迎嚟到今日嘅 AI 课堂。今日我哋会一齐研究，点样用语音同图像，帮大家跨越语言嘅障碍。 | 各位同学早晨,欢迎来到今天的 AI 课堂。今天我们会一起研究,怎样用语音和图像,帮大家跨越语言的障碍。 | 语义 100% 保留；粤语口语被规范为书面中文；`嚟/嘅/哋` 多被替换，属 Whisper 多语种模型的正常行为；标点为半角逗号 + 句号 |
| 大家好，欢迎来到今天的课堂。接下来我们会一起学习，如何用人工智能帮助同学们跨越语言的障碍。 | 大家好,欢迎来到今天的课堂,接下来我们会一起学习如何用人工智能帮助同学们跨越语言的障碍。 | 内容全对，标点略简化 |
| Good morning everyone, and welcome to today's workshop. In this session, we will explore how voice and vision models can help students follow a multilingual class. | Good morning everyone and welcome to today's workshop. In this session, we will explore how voice and vision models can help students follow a multilingual class. | 全对（仅逗号省略） |
| 今日我哋会讲下 large language model 嘅应用，同埋点样做 real-time translation，帮同学更轻松咁跟上课堂。希望大家会钟意。 | 今日我地会讲下 Large Language Model 嘅应用同埋点样做 Real-Time Translation帮同学更轻重感跟上课堂…（smoke 截断显示） | 英文术语大小写规范化、保留粤语骨架；「更轻松」误为「更轻重感」，句末「希望大家会钟意」在 smoke 预览中未显示（完整文本见 `_research/bench_asr_small_vad.json` 第 5 行，含「希望大家會鍾意」） |

**`base` 对照**（详见 `FEASIBILITY.md §3.4`）：`base` 快 2–3 倍（1.5–3.0s，RTF 0.12–0.25），但粤语「早晨」→「組織」、混说 `large`→「哈拉斯」、中文无标点、英文缺标点空格；仅作为 `ECHOWAY_ASR_MODEL=base` 的轻量选项，不默认。

### 3.3 重要坑：**不支持强制 `yue` 标签**

| 请求 | 模型 | 实测 | 结论 |
|---|---|---|---|
| `yue` | small | 12s 粤语音频花 **14.5–49.6s**（取决于 CPU 并发），输出 `""` | 禁用：映射为 `zh` 解码 |
| `yue` | base | 花 **27.9–49.0s**，输出 448 token 英文复读（"University University…" / "So So So…" / "The Future Future…"） | 禁用：映射为 `zh` 解码 |
| `auto` / `zh` | small | 3.4–8.8s，输出正确中文 | ✅ 采用 |

因此：**请求 `language=yue` 时服务以 `zh` 解码**（small/base/medium 没有粤语 token），返回再把 `language` 标为 `yue`；仅当模型为 `large-v3` 系列才真正传 `yue`（`ECHOWAY_ASR_YUE_TOKEN=auto`；可 `=1` 强制，不建议）。`auto` 下不会自动检测为 `yue`；前端若需要「粤语」标记，应显式传 `language=yue`。这条限制已写入 `FEASIBILITY.md §3.5` 与 README 已知限制。

### 3.4 耗时口径（RTF 0.28–0.85 的由来）

| 测量 | 配置 | 样本 | asr_ms | RTF |
|---|---|---|---|---|
| 服务内（smoke，整机空闲） | `cpu_threads=8`，显式语言，VAD | 10–12s 四段 | 3362–6250 | 0.28–0.55 |
| 服务内（同传/图片链路） | 同上，含 `auto` | 粤语 12.19s auto→zh | 5328–6036 | 0.44–0.50 |
| 基准脚本首轮（`_research/bench_asr_small_vad.json`） | `cpu_threads=0`（自动 16 线程），VAD，无提示词，与其它任务并发 | 10–12s 四段 auto | 7915–8800 | 0.66–0.85 |
| 基准脚本（强制 `zh`，auto/zh） | 同上 | 10–12s 四段 | 4715–6698 | 0.43–0.55 |
| 基准脚本（`yue` 强制） | 同上 | — | 14488–49588 | 1.19–4.40（不可用） |

**对外口径**：Whisper small int8 处理 10–12s 音频 **5–9s**（RTF 0.43–0.85，含自动语言检测/并发波动）；显式语言且空闲时低至 **3.4s**（RTF 0.28）。服务内基准（脚本）测得的 7.9–8.8s 来自「自动 16 线程 + 并发任务」时段，物理核 8 线程并不更慢。

### 3.5 格式兼容性（实测）

| 输入 | 解码 | 文本与 mp3 | 耗时（small，auto / zh） |
|---|---|---|---|
| MP3 44.1k 单声道 | PyAV 直接解码 | — | 8.80s / 5.18s（基准） |
| WAV 16k 16-bit PCM | PyAV 直接解码 | 一致 | 8.04s / 6.70s（基准） |
| **WebM/Opus 32kbps**（模拟浏览器 MediaRecorder） | **PyAV 直接解码成功** | 一致 | 9.09s / 5.50s（基准） |
| 2s 静音 WAV | 正常 | `""` | 3.52s（基准）/ 2.27s（服务内） |
| 非音频字节 | 解码失败 | — | 400 `invalid_audio` |

**结论**：浏览器 MediaRecorder 的 webm/opus 无需转码、无需落盘，可直接送 faster-whisper。

## 4. 翻译评测

### 4.1 延迟（MyMemory，单次/批量）

| 请求 | 字符数 | 耗时 | 备注 |
|---|---|---|---|
| en→zh "Good morning everyone…" | 48 | 674ms | 正常 |
| zh→en「今天我们要学习如何使用人工智能…」 | 28 | 972ms | 正常 |
| zh→en「茶餐厅 · 是日精选」 | 10 | 873ms | 正常 |
| zh→en「菠萝油 $12」 | 7 | 860ms | 正常 |
| zh→en「各位同学早晨，欢迎嚟到今日嘅课堂。」（服务首次翻译请求） | 17 | **5723ms** | 首轮长尾（连接/限速）；同句在同传链路 916ms / 缓存 0ms |
| en→zh + zh→en（同传链路） | 51–162 | 788–916ms | 正常 |
| 逐行批量：菜单 13 行（3 并发） | ~110 | 总 5.9–7.5s | 均值约 0.45–1.5s/行 |
| 逐行批量：告示 6 行（3 并发） | ~190 | 总 3.6–6.0s | 含首轮长尾 |
| 缓存命中 | — | **4ms** | `provider=cache, ms=0` |
| 同语系（en→en） | 11 | 0ms | `provider=passthrough` |

**对外口径**：MyMemory 单次 **0.7–5.7s**（通常 0.8–1.1s；首轮长句 5.7s）；整图逐行总耗时 3.6–7.5s。

### 4.2 质量样例（真实输出）

| 方向 | 原文 | 译文 | 评价 |
|---|---|---|---|
| zh→en | 各位同学早晨，欢迎嚟到今日嘅课堂。 | Good morning, everyone. Welcome to today's class. | ✅ 流畅 |
| zh→en | 茶餐厅 · 是日精选 | Cha Chaan Teng · Daily Specials | ✅ 港式译法准确 |
| zh→en | 今日推介·堂食外卖同价 | Today's Special – Same Price for Dine-In and Takeout | ✅ |
| zh→en | 菠萝油 $12 | Pineapple Bun with Butter $12 | ✅ |
| zh→en | 丝袜奶茶 $18 | Silk Stocking Milk Tea $18 | ✅ |
| zh→en | 干炒牛河 $48 | Stir-fried Beef Chow Fun $48 | ✅ |
| zh→en | 冻柠茶 $20 / 西多士 $28 / 叉烧饭 $45 / 是日例汤 $15 | （整图 13/13 行全部翻译成功；逐行结果见 `_research/img_menu.json`） | ✅ 无失败行 |
| en→zh | Good morning everyone, and welcome to today's workshop. In this session, we will explore how voice and vision models can help students follow a multilingual class. | 大家好，早上好！欢迎参加今天的研讨会。在本节课中，我们将探讨语音和视觉模型如何帮助学生跟… | ✅ 语义完整、中文自然 |
| en→zh | Hackathon Workshop | 黑客马拉松工作坊 | ✅ |
| en→zh | Building Multilingual Voice Agents | 构建多语言语音代理 | ✅ 直译可接受 |
| en→zh | Friday 3:00 PM · Room 301, Academic Building | 周五下午3:00 · 学术楼301室 | ✅ |
| en→zh | Open to all students. Bring your laptop and your curiosity. | 面向所有学生。请带上您的笔记本电脑和好奇心。 | ✅ |
| en→zh | Hackathon Workshop — Building Multilingual Voice Agents（告示 6/6 行） | 见 `_research/img_notice.json` | ✅ 无失败行 |
| 粤语→en | 各位同学早晨，欢迎嚟到今日嘅课堂。 | Good morning, everyone. Welcome to today's class. | ✅ 书面化后即可正确翻译 |
| 混说→en | 今日我地会讲下 Large Language Model 嘅应用同埋点样做 Real-Time Translation… | （smoke 中同传链路）Good morning, everyone. Welcome to today's AI … | ✅ 英文术语保留在译文中；整句语义正确 |

### 4.3 本地 Marian 回退（实验，默认关闭）

| 项 | 实测 |
|---|---|
| 模型 | `Helsinki-NLP/opus-mt-zh-en` 77.9M 参数；首次加载含 312MB 下载 **112.1s** |
| 「各位同学早晨，欢迎嚟到今日嘅课堂。」 | 739ms → "Welcome to today's class in the morning." ⚠️ 生硬 |
| 混说句 | 2990ms → "Today, we're going to talk about the use of large laguage model…" ⚠️ 可读但有错字 |
| 「茶餐厅 · 是日精选」 | "The teahouse. It's a choice." ❌ |
| 「菠萝油 $12」 | "Pineapple oil. $12." ❌ |
| 「鲜虾云吞面 $42」 | "Shrimp clouds, 42 bucks." ❌ |
| en→zh | hf-mirror 下载被流控（0 字节/中断），未完成 → 不可用 |

**决策与默认**：本地 MT 质量不足以用于演示/评审，**默认关闭**（`ECHOWAY_LOCAL_TRANSLATE=off`、`provider_order=["mymemory"]`、`health.translate.fallback=null`、`local.enabled=false`）；`ECHOWAY_LOCAL_MT=1`（或 `ECHOWAY_LOCAL_TRANSLATE=auto|on` / `ECHOWAY_TRANSLATE_PROVIDER=local`）才启用，且默认不加载 torch/transformers。开启后：`provider_order=["mymemory","local"]`，仅 zh→en 有本机缓存模型；en→zh 缺失时回退失败并在错误信息里说明。详见 `FEASIBILITY.md §4.2`。

### 4.4 翻译失败路径（模拟断网）

在进程内把 `translate._mymemory_chunk` 替换为抛 `TranslateError("MyMemory 网络错误：ConnectionError: simulated offline")` 后调用 `translate_text('各位同学早晨，欢迎来到今天的课堂。','zh','en')`：

```
translate_text -> translate_failed 503 | 翻译失败（zh→en）：mymemory: MyMemory 网络错误：ConnectionError: simulated offline
```

对应 HTTP 行为：`/api/translate` → 503 `translate_failed`；`/api/utterance` → 200，`translations.en={text:null,error,ms:0}`、其余字段正常、`tts` 视情况为 null + `tts_error`；`/api/image/translate` → 200，失败行 `{text:null,error}` 并计入 `failed`，其它行正常，TTS 跳过并带 `tts_error`。**不返回原文冒充译文**；前端按验收 F2「翻译失败时仍显示原文并标注失败/可重试」处理（`text:null` 时回显原文）。未做真实断网演练，此为代码路径 + 单元模拟验证。

## 5. TTS 评测（edge-tts 7.4.2）

| 用例 | 音色 | 文本 | 耗时 | 结果 |
|---|---|---|---|---|
| `POST /api/tts` yue 默认 | `zh-HK-HiuGaaiNeural` | 17 字粤语 | 2331ms | 200 · 32.7KB MP3 · `X-TTS-Ms=2331` |
| `POST /api/tts` yue 指定 | `zh-HK-WanLungNeural` | 17 字粤语 | 1895ms | 200 · 25.3KB |
| `POST /api/tts` en 默认 | `en-US-AriaNeural` | 44 字英文 | 1485ms | 200 · 22.6KB |
| `POST /api/tts` zh 指定 | `zh-CN-YunxiNeural` | 14 字中文 | 1129ms | 200 · 19.7KB |
| 重复请求（相同 text/voice/rate） | `en-US-AriaNeural` | 同上 | **5ms** | `X-TTS-Cached=1`，字节一致 |
| 同传粤→en 朗读译文 | `en-US-GuyNeural` | 158 字英文 | 1445ms | 66.8KB |
| 同传英→zh 朗读译文 | `zh-CN-XiaoxiaoNeural` | 51 字中文 | 1935ms | 71.7KB |
| 同传粤→yue 朗读原文 | `zh-HK-HiuGaaiNeural` | 51 字中文 | 1260ms | 90.4KB |
| 图片朗读（菜单英文译文，截断 300 字） | `en-US-AriaNeural` | 300 字英文 | 1390ms | 207.4KB |
| 图片朗读（告示中文译文） | `zh-CN-XiaoxiaoNeural` | 107 字中文 | 1325ms | 125.7KB |
| 独立进程冷调用 | WanLung / Aria | 短句 | 1096ms / 1108ms | 网络正常时冷启动也在 ~1.1s |

**耗时口径**：**1.2–6.6s**（正常 1.1–2.4s；长文本/网络抖动时 2.6–2.8s，09:16 一次 6.63s；缓存命中 4–5ms）。`X-TTS-Ms`、`X-TTS-Voice`（响应头）与 `/api/health.voices` 供前端/仪表读取。音色不匹配自动纠正：菜单请求传 `voice=zh-HK-WanLungNeural` 而朗读语言为 `en` → 日志「忽略与朗读语言(en)不匹配的音色…改用默认音色」，实际 `voice=en-US-AriaNeural`、`tts.lang=en`。

## 6. OCR 与图片翻译评测（RapidOCR 1.4.4）

| 用例 | 图片 | 耗时分解 | 行数/翻译 | 结果 |
|---|---|---|---|---|
| 菜单 + `my_lang=en`（含 TTS，传错配音色被纠正） | `menu_zh.png` 1080×1640 | OCR **3135ms** + 翻译 **7518ms** + TTS 1390ms（Aria）→ 总 **12090ms** | 13 行 / 13 成功 / 0 失败 | 200，`tts.lang=en`，`voice=en-US-AriaNeural`，`audio_url` 可取回音频；菜名价格全中；读英文译文 |
| 告示 + `my_lang=zh`（含 TTS） | `notice_en.png` 1280×960 | OCR **3007ms** + 翻译 **6047ms** + TTS 1325ms（Xiaoxiao）→ 总 **10414ms** | 6 行 / 6 成功 | 200；`Hackathon Workshop`→黑客马拉松工作坊 等；TTS 中文 |
| 告示 + `my_lang=off`（仅 OCR+翻译，第二次运行） | 同上 | OCR 1589ms + 翻译 **3ms**（内存缓存）+ TTS off → 总 **1606ms** | 6 行 | 200，`tts=null`；证明缓存有效 |
| 预探首轮（09:14–09:17，含并发） | 菜单 / 告示 | 菜单 OCR 3.67s + 翻译 6.15s + TTS 2.63s = 11.3–14.0s；告示 OCR 3.23s + 翻译 3.59s + TTS 2.71s = 9.5–10.4s | 13 / 6 | 同量级 |
| 非图片字节 | — | 148ms | — | 400 `invalid_image`（可读中文） |

**识别文本**（真实输出，菜单 13 行节选）：`HONG KONG CAFE·EST.1987`、`茶餐厅·是日精选`、`今日推介·堂食外卖同价`、`菠萝油 $12`、`丝袜奶茶 $18`、`干炒牛河 $48`、`鲜虾云吞面 $42`、`冻柠茶 $20`、`西多士 $28`、`叉烧饭 $45`、`是日例汤 $15`。
**告示 6 行**：`NexusHK 2027 · Student Workshop`、`Hackathon Workshop`、`Building Multilingual Voice Agents`、`Friday 3:00 PM · Room 301, Academic Building`、`Open to all students. Bring your laptop and your curiosity.`、`EchoWay · Voice & Multimodal Track · Light refreshments provided`。

**语义确认**：图片 TTS 按**我的收听语言**朗读（与实时同传、逐行点读同一语义）——`my_lang=en` → 读英文（有英文译文读英文译文，如中文菜单；没有则读英文原文，如英文告示）；`my_lang=zh` / `yue` → 读中文（有中文译文读中文译文，如英文告示；没有则读中文原文，如中文菜单；`yue` 用粤语音色）；`my_lang=off` → 不合成（`tts:null`）。实测（`menu_zh.png`）：`my_lang=en` → `en-US-AriaNeural` + 英文译文（截断 300 字）；`my_lang=yue` → `zh-HK-WanLungNeural` + 中文原文（136 字）；`my_lang=zh` → `zh-CN-XiaoxiaoNeural` + 中文原文；`my_lang=off` → `tts:null`。音色参数只在与朗读语言匹配时采用，否则自动纠正（菜单 `my_lang=en` + 传入 WanLung → Aria）。utterance 中文同族（zh 原文 + `my_lang=yue`）读原文（已实测 `tts.lang=yue`、`voice=zh-HK-HiuGaaiNeural`、`read_original`）。

## 7. 端到端延迟与「≤3.5s」目标

> 12-27 更新：前端改为「字幕先行 / 朗读后置」，延迟拆成「字幕上屏」与「语音就绪」两个时刻；固定 4 样本、冷/热双口径的基准与原始 JSON 见 **§12.8**。本节 7.1–7.3 为 12-16 首测口径，保留历史原值。

### 7.1 后端单请求实测（整机空闲）

| 用例 | ASR | 翻译 | TTS | 后端总耗时（`total_ms`） |
|---|---|---|---|---|
| 粤语 MP3 → `my_lang=en`（读英文译文） | 5328ms | 916ms | 1445ms（Guy） | **7692ms** |
| 英文 MP3 → `my_lang=zh`（读中文译文） | 5655ms | 788ms | 1935ms（Xiaoxiao） | **8381ms** |
| 粤语 MP3 → `my_lang=yue`（读原文） | 6036ms | 0ms（译文命中缓存） | 1260ms（HiuGaai） | **7298ms** |
| 普通话 MP3 → `my_lang=off`（仅字幕） | 4565ms | 1059ms | — | **5626ms** |
| 菜单图片整请求（`my_lang=en`，OCR+逐行翻译+TTS） | OCR 3135ms | 7518ms | 1390ms | **12050ms** |
| 告示图片整请求（`my_lang=zh`，OCR+逐行翻译+TTS） | OCR 3007ms | 6047ms | 1325ms | **10384ms** |

### 7.2 端到端（用户视角：点示例/开口 → 字幕+语音出现）

| 口径 | 数值 | 依据 |
|---|---|---|
| 后端 `/api/utterance` 单请求 | **5.6–8.4s**（正常空闲）；**11.2–18.1s**（与其它任务并发/冷启动时） | 上表 + 09:17 并发日志（mixed auto：ASR 11.4s + MT 5.4s + TTS 1.4s = 18.1s） |
| 后端 `/api/image/translate` 整请求 | **9.5–14.0s**（正常 10.4–12.1s；仅 OCR+翻译/缓存命中 1.6–10s） | 上表 + 预探 |
| 前端端到端（录音窗口/上传 + 后端 + 渲染/播放缓冲） | 约 **10–19s/句** | `PRODUCT.md` 对外口径；同机 `tools/ui_e2e.py` 的主流程记录（`docs/E2E_REPORT.md`） |
| 分阶段合计（ASR 5–9s + MT 0.7–5.7s + TTS 1.2–6.6s） | 6.9–21.3s | 与 10–19s 区间一致 |

### 7.3 为什么没达到「单句端到端 ≤3.5s」

1. **整段批处理 ASR**：Whisper 需解码完整句（10–12s 音频）才出文本；small int8 在 8 核 CPU 上 3.4–8.8s，单项已超 3.5s。流式 VAD 分段/增量解码未实现。
2. **翻译串行在 ASR 之后**：MyMemory 0.8–1.1s 常态、长尾 5.7s；本地 NMT 质量不达标且加载重（112s / 0.6–1.0GB）。
3. **TTS 在译文之后**（字幕展示后并行播放）：edge-tts 1.2–2.4s、长尾 6.6s；无法零延迟。
4. **无 GPU**：`base` 快 2–3 倍但粤语/混说质量不可接受；`medium/large` 未评估（下载 + CPU RTF 更差）。
5. 补充：前端「自动聆听」还有录音窗口（静音断句约 1.2–1.5s）与上传开销，故 UI 端到端 10–19s。

**已实现缓解**：字幕先于 TTS 展示（TTS 不阻塞）；三级内存缓存（重复请求 4ms–0.4s）；同传一次往返省去多次 HTTP；`/api/asr`、`/api/translate`、`/api/tts` 独立端点支持前端自行流水线。**后续路线**：VAD 流式分段、热词/上下文缓存、量化本地 MT 或低延迟翻译服务、TTS 流式播放、GPU 部署。详见 `FEASIBILITY.md §7`。

## 8. 错误与降级（实测 15/15）

| 场景 | HTTP | `error.code` | message 示例 |
|---|---|---|---|
| `POST /api/asr` 缺 `audio` | 422 | `invalid_request` | 请求参数错误：audio: Field required |
| `POST /api/asr` `language=fr` | 400 | `invalid_language` | 不支持的语言参数：fr（可选 auto / yue / zh / en） |
| `POST /api/translate` 空文本 | 400 | `empty_text` | 文本不能为空 |
| `POST /api/translate` `targets=["fr"]` | 400 | `invalid_targets` | 不支持的 targets：fr（可选 en / zh） |
| `POST /api/translate` `source=jp` | 400 | `invalid_language` | 不支持的 source：jp（可选 auto / yue / zh / en） |
| `POST /api/tts` 空文本 | 400 | `empty_text` | 朗读文本不能为空 |
| `POST /api/tts` 未知音色 `xx-YY-Nope` | 400 | `invalid_voice` | 未知音色：xx-YY-Nope |
| `POST /api/utterance` `my_lang=fr` | 400 | `invalid_my_lang` | 不支持的 my_lang：fr（可选 yue / zh / en / off） |
| `GET /api/audio/notexist` | 404 | `audio_not_found` | 音频不存在或已过期（内存缓存保留 20 分钟） |
| `GET /api/audio/..bad..` | 404 | `audio_not_found` | 音频不存在或已过期（已做 id 白名单，防路径穿越） |
| `GET /api/unknown` | 404 | `not_found` | 资源不存在：/api/unknown |
| `GET /api/asr`（方法不允许） | **405** | `method_not_allowed` | 该接口不支持 GET 方法（允许：POST）+ `Allow: POST` |
| `POST /api/translate` 非 JSON body | 422 | `invalid_request` | 请求参数错误：0: JSON decode error |
| CORS 预检（`Origin` 非本机） | 200 | — | `Access-Control-Allow-Origin: *`、`Access-Control-Allow-Methods: DELETE, GET, HEAD, OPTIONS, PATCH, POST, PUT` |
| CORS 实际请求 | 200/4xx | — | 响应含 `Access-Control-Allow-Origin: *` |
| 非图片上传 | 400 | `invalid_image` | 无法解析图片（支持 png/jpg/webp）：UnidentifiedImageError… |
| 翻译全部失败（模拟断网） | 503（translate）/ 200 降级（utterance/image） | `translate_failed` | 翻译失败（zh→en）：mymemory: MyMemory 网络错误… |
| TTS 失败 | 503（tts）/ 200 降级（utterance/image） | `tts_failed` | `tts:null` + `tts_error`（不阻塞字幕/OCR）；未做真实断网演练 |

## 9. 已知限制与未验证项（评测视角）

- 准确率：粤语书面化丢方言字（「嚟到」→「来到」）、混说「更轻松」→「更轻重感」；`base` 更差。无 `yue` 专用能力（large-v3 未评估）。
- 延迟未达 ≤3.5s（见 §7）；`medium/large-v3-turbo` 未测（下载限速 + CPU RTF 差）。
- 翻译强依赖 MyMemory（无 SLA、匿名配额）；本地 MT 默认关闭（质量差，en→zh 未下载成功）。
- TTS 依赖 edge-tts 端点；音色 7 个；上游接口可能变动。
- OCR 仅验证干净样张；手写/低对比/旋转/透视未验证；3–5s/张。
- ASR 串行锁；单进程内存缓存（重启清空）；不支持多 worker；音频 ≤25MB、建议 ≤30s；图片 ≤12MB；文本 ≤1000 字。
- 未验证：真机 Safari mp4/aac 上传、iOS/Android、多用户并发压测、长音频自动切段。
- 评测未覆盖：真实断网演练（翻译/TTS 降级为单元模拟 + 代码路径审查）、UI 端到端（由 `tools/ui_e2e.py` 另行记录于 `docs/E2E_REPORT.md`）。

## 9.1 干净副本启动验证（无 `_research/`、无 `.cache/`、无 `web/`）

为确认 `python app.py` 不依赖研究目录与测试产物，把 `app.py`、`server/`、`samples/`、`requirements.txt` 复制到 `%TEMP%\echoway_clean_test`（不含 `_research/`、`.cache/`、`web/`），`PORT=8011 python app.py` 启动后实测（2026-12-16 09:45–09:47）：

| 检查 | 结果 |
|---|---|
| 启动与就绪 | 约 15s 内 `health.ok`；`asr ready=True`（`load_ms=5832`）；无 `web/` 时根路径返回占位页 200（1083 字节） |
| 静态示例 | `/samples/lecture_yue.mp3` 200（73152 B）、`/samples/menu_zh.png` 200（1459108 B） |
| `POST /api/asr`（yue WAV） | 200，`language=yue`，文本「各位同学早晨,欢迎来到今天的 AI 课堂…」；耗时 48.3s（与 UI E2E/录屏并发抢 CPU 的长尾，空闲基准见 §3.4） |
| `POST /api/translate` auto→en | 200（2927ms，`Good morning, everyone. Welcome to today's class.`） |
| `POST /api/tts` en | 200（1104ms，15120 B，`en-US-AriaNeural`） |
| `POST /api/image/translate`（菜单 `my_lang=off`） | 200，13 行全部有译文；首轮 11.6s（OCR+逐行翻译），二次走缓存 1.65s（OCR 1604ms + 翻译 4ms）；响应结构 `{id,width,height,source_lang,lines:[{source,box,score,translations:{en:{text,ms,provider}}}],ocr_ms,translate_ms,total_ms,tts}` |

结论：运行期只依赖 `samples/` 与 `web/`（`web/` 缺失也能启动并显示占位页）；模型缓存走用户目录 `~/.cache/huggingface`（首次联网从 hf-mirror 下载，仓库内无权重）；`server/`、`app.py` 无 `_research/`、`.cache/` 引用。验证后 8011 已停止，测试副本已删除。

## 9.2 全新克隆 + 全新 venv 复现（按 README 走一遍，2026-12-16 15:24–16:10）

目的：以「评审/路人拿到仓库」的视角验证 README 的「快速开始」真能跑起来，并把依赖坑暴露出来。

做法：把远端 `main` 的提交树（`b6e0939`，与 GitHub 远端一致）导出到空目录 `_research/freshclone`（本机经代理对 GitHub 大文件传输不稳：`git clone` 与 API tarball 均在 8–16MB 处停滞/超时，故用 `git archive HEAD` 从本地仓库导出同一提交树；文件内容与远端 `b6e0939` 逐文件一致），然后严格按 README：`python -m venv .venv` → `pip install -r requirements.txt` → `PORT=8012 python app.py`（全新 `HF_HOME`）→ `python server/smoke_test.py --base http://127.0.0.1:8012`。

| 步骤 | 实测结果 |
|---|---|
| `pip install -r requirements.txt`（全新 venv） | 约 10 分钟（PyPI 下载 50 余包 + 解压 opencv/onnxruntime/ctranslate2 等大轮子）；**首次装到 `av 19.1.0`** |
| 全新 `HF_HOME` 首次启动 | 自动探测 `HF_ENDPOINT=hf-mirror.com`；下载 `faster-whisper-small` 约 460MB，本机 15:45→16:03 约 17 分钟（平均约 0.45MB/s，0.3–0.8MB/s 波动）；下载期间 `/api/health` 秒回、`asr.ready=false`；16:02:55 就绪（`load_ms=1060949`，含下载等待）。验证时设 `HF_HUB_DISABLE_XET=1` 走普通 HTTP 下载（首测未设时 xet 路径也在下载，为可观测进度改为普通 HTTP，未等其完成） |
| 首次冒烟（未修依赖前） | **38/48**：10 项 ASR/utterance 失败，日志 `TypeError: open() got an unexpected keyword argument 'metadata_errors'` —— faster-whisper 1.2.1 解码调用 `av.open(..., metadata_errors="ignore")`，av 19 已移除该参数；**只在全新 venv 会踩到**（开发机是 av 16.1.0） |
| 修复 | `requirements.txt` 增加 `av>=14,<17`（本机验证 16.1.0）；README 排障加对应条目；重新 `pip install -r requirements.txt` 后 av 变为 16.1.0 |
| 模型缓存命中后重启 | 15s 内就绪（`asr load_ms=6379`、OCR `3270ms`）；`GET /` 200（52307 B）、`GET /samples/lecture_yue.mp3` 200（73152 B） |
| 复跑冒烟 | **48/48 通过**：ASR 6/6（yue 6612ms / zh 5286ms / en 3895ms / mixed 6816ms）、utterance 4/4（平均 9821ms）、image 4/4（平均 7283ms）、errors 15/15 |

结论与修正：

- **依赖修复**：`requirements.txt` 已固定 `av<17`（见文件内注释）；其余全新环境解析到的版本（fastapi 0.168.1 / uvicorn 0.57.0 / numpy 2.5.5 / opencv 5.1.0.95 / pillow 13.0.0 / onnxruntime 1.32.0 / faster-whisper 1.2.1 / edge-tts 7.4.2）实测通过全部 48 项冒烟。
- **首次下载时长**：460MB 下载确实取决于网络（本次约 17 分钟）；README 已补充说明「首次启动含下载可能数分钟～十几分钟；模型就绪前 health 秒回、`asr.ready=false`；可换网络/代理或复用已有 HF 缓存」。
- **加载期 UI（本次复现顺带发现并修复）**：`/api/health` 在模型下载期间即返回 `status=ok`、`asr.ready=false`，旧前端会把右上角误报为「本地引擎 · 就绪」，用户此时点示例/麦克风会被服务端挂起等待（最多 240 秒）后报错。已修复：`web/js/engine.js` 区分 loading/error/ready（加载期显示「本地引擎 · 模型加载中…」+ 首次下载提示 toast，就绪后提示可开始同传）；`web/js/live.js` 在加载期对示例/上传/麦克风/PTT 先拦截并提示稍候重试（拍照翻译不依赖 Whisper，仍可用）；`server/asr.py` 启动日志明确提示首次会从镜像下载；README 同步说明。验证：`tools/loading_ui_check.py`（模拟 health 的 loading→ready→error 状态转换 + 拦截行为，输出见 `docs/LOADING_UI_CHECK.md`，5/5 通过）、E2E 复跑（25/25，见 `docs/E2E_REPORT.md`）与降级探针复跑（F1 后端离线 / F3 麦克风被拒 均 PASS，见 `docs/DEGRADED_PROBES.md`）。
- 复验用 8012 端口，与 8000 主服务并存；验证后已停止并清理（`_research/freshclone`、`_research/fresh_hf2`、`_research/fresh_hf` 均为被忽略目录，不在仓库内）。

## 9.3 工程化验证（2026-12-17）

目的：把「能跑」变成「别人能复现、改动不踩坑」，并验证一键启动、单元测试、CI 与文档链接。

| 项目 | 结果 |
|---|---|
| 一键启动 `start.ps1`（复用当前 Python） | `.\start.ps1 -Port 8012 -NoVenv -NoBrowser`：识别 Python 3.12.10 → 启动成功 → `/api/health` = `ok`、`asr.ready=true`。踩坑与修复：① Windows PowerShell 5.1 下脚本必须带 UTF-8 BOM，否则中文字符串被按 GBK 解析报语法错误；② Python 日志经 `2>&1` 合并后逐行 `Write-Host`，避免显示成 `NativeCommandError` 报错样式 |
| 全新克隆 + `start.ps1`（自动建 venv） | 本地克隆提交 `830c8f5` 到空目录（`_research/startclone`，git 忽略），`.\start.ps1 -Port 8013 -NoBrowser`：建 `.venv` 约 26s（装完 587MB）→ `pip install -r requirements.txt` 约 **8.3 分钟**（PyPI 官方源）→ 启动；模型复用 `~/.cache/huggingface`：RapidOCR 就绪 4.2s、Whisper small 就绪 13.4s（含 Hugging Face API 元数据检查；从启动到就绪约 1 分钟）；`/api/health` = `ok`、`GET /` 52308 B；**冒烟 48/48 通过**（ASR 6/6、utterance 4/4 平均 8506ms、image 4/4 平均 7985ms、errors 15/15，日志 `_research/smoke_clone.log`） |
| 单元测试 | `python -m unittest discover -s tests -p "test_*.py"`：**27/27**（约 0.15s）—— 配置/音色契约、音频缓存往返/TTL/并发、翻译语言归一/切块/缓存/离线失败文案/批量部分失败/provider 链；`node tests/test_web_utils.mjs`：**8/8**（语言归一、时间、转义、语速格式、uid） |
| 文档链接审计 | `python tools/link_audit.py`：18 文件、60 站内链接、**0 断链** |
| GitHub Actions CI | `.github/workflows/ci.yml`：push 自动跑 Python 3.12 单测（27）+ compileall + Node 20 前端自测（8）+ 链接审计 |
| 顺带修复 | 语速 0 的显示：`rateText(0)` 原为 `0%`，与界面静态值 `+0%`、API 契约 `"+0%"` 不一致 → 统一为 `+0%`（`web/js/util.js`、`web/index.html` 的 `aria-valuetext`） |
| GitHub Pages 展示页 | `https://yeii-jia.github.io/YL/` 200（6850 B）；页内 5 个本地资源全部 200（两版 MP4 支持 Range → 206、`video/mp4`）；Playwright（Chrome，390×844 移动视口）打开展示页：两版视频均 `readyState=4`（时长 61.11s / 173.13s，与成片一致）、无横向溢出（396/396）、页面含「如實說明（本地單機應用，非公網在線 Demo）」与 Release/仓库链接（`_research/pages_verify.py` 为研究用临时脚本，未入库；截图 `_research/pages_mobile.png`） |
| Release 资产完整性 | GitHub Release `v1.0.0` 两个资产重新下载并与本地成片比对：`echoway-demo-60s.mp4` 3,478,357 B，SHA-256 `32da6a6e1d94201273c401b9e2eb6ffc81693993c101ce795627aeea94192d27`；`echoway-walkthrough.mp4` 9,840,818 B，SHA-256 `845c00349bd204e1064d16271d0891ab4edd900b427df336777b25765ba37279`；大小与哈希均一致 |
| 对运行中服务复跑冒烟（12-17 18:01） | `python server/smoke_test.py --base http://127.0.0.1:8000`：**48/48 通过**（tts 5/5 平均 1062 ms；utterance 4/4 平均 8342 ms；image 4/4 平均 5748 ms；errors 15/15 平均 7 ms；`health.asr` model=small load_ms=4365、ocr load_ms=994、translate provider=mymemory local=False） |
| 远端仓库与本地一致性（公开仓库视角，12-17 18:03） | GitHub API 校验：仓库 `public`、默认分支 `main`；验证时远端 `main` HEAD 与本地 HEAD 相同（`31b5f29`）；`git ls-tree -r HEAD` 与远端 `git/trees/main?recursive=1` 逐文件比对 **102/102 个文件一致**（路径与 blob SHA-1 全等；无缺失、无多余、无内容不一致）；`_research/`、`.cache/` 等忽略目录未泄漏；两个视频 blob 3,478,357 / 9,840,818 B 与本地一致（`_research/remote_verify.py`，研究用未入库） |
| CI 运行记录（12-17 18:05 查） | 12-17 推送的 6 个提交（`578f26e`、`12c55c0`、`9a5ce48`、`31b5f29`、`f867b4f`、`a8ad736`）对应的 `CI` 工作流运行结论全部 `success`；GitHub Pages 自动构建同批成功（1 次被新提交取消后由后继构建成功） |
| 从 GitHub 远端克隆后一键复跑（12-17 18:21） | `git clone https://github.com/yeii-jia/YL.git`（经本地代理，71.8s）得 102 文件（克隆内无 `_research/`、`.cache/`、`.venv/`）；`start.ps1 -Port 8014 -NoBrowser` 新建 venv（586.7 MB）、安装依赖并启动，从开始到服务就绪 390s（pip 官方源 + 复用本机模型缓存：Whisper small load_ms=7601、RapidOCR 4254 ms）；`python server/smoke_test.py --base http://127.0.0.1:8014`：**48/48 通过**（ASR 4555 ms、翻译 942 ms、TTS 1032 ms、单句端到端 8299 ms、图片 6117 ms、错误 15/15；日志 `_research/remote_clone_smoke.log`，研究用未入库） |

说明：一键启动在 Windows PowerShell 5.1 实机验证；`start.sh`（macOS/Linux）只做了代码审查，未在 macOS/Linux 实机执行。

## 10. 复现命令

```powershell
# 一键启动（Windows）：.\start.ps1（或双击 start.bat；macOS/Linux: bash start.sh）
python -m unittest discover -s tests -p "test_*.py"   # 单元测试 39 项（无需服务）
node tests/test_web_utils.mjs                          # 前端自测 8 项（无需服务）
python tools/link_audit.py                             # 文档站内链接审计
python -m pip install -r requirements.txt
python app.py                               # 终端 1（默认 127.0.0.1:8000；PORT 可覆盖）
python server/smoke_test.py                 # 终端 2：48 项冒烟（约 90–120s）
# 原始日志：_research/smoke.log、_research/server_run.log
# 基准（研究用）：python _research/bench_asr.py --models base,small --vad 1
# 可选：接入赛事官方 OpenDev 模型（Key 只放本机环境变量或 .env，见 .env.example）
#   $env:ECHOWAY_OPENDEV_API_KEY='sk-...'; python app.py    # 默认模型 deepseek-v4-flash
```

## 11. 与验收清单的对应（后端/评测范围）

| 验收项 | 状态 | 证据 |
|---|---|---|
| A1 单命令启动、8000 端口、API+静态 | ✅ | `python app.py`；`GET /` 200；`GET /api/health` 22ms |
| A2 示例素材内置（4 音频 + 菜单 + 告示） | ✅ | `samples/`（MP3/WAV/PNG + README + gen_samples.py） |
| A3 health 秒回、模型状态、voices 7 个 | ✅ | 22ms；字段见 §2 |
| B1/B2 示例同传字幕（原文简体 + 英文/中文译文） | ✅（API 层） | smoke utterance 4 项；原文简体、译文正确；UI 呈现见 E2E |
| B3 切换收听语言后音色/文本同步切换 | ✅（API 层） | 粤→en Guy / 英→zh Xiaoxiao / 粤→yue HiuGaai 读原文 / off 不读 |
| B6 延迟字段真实（asr_ms/mt ms/tts ms/total_ms） | ✅ | smoke 与日志逐条记录，未造假 |
| C1 菜单 OCR ≥4 行含「菠萝油」「$12」+ 英文 | ✅ | 13 行、8 菜名全中；`box` 原图坐标 |
| C2 告示含 Hackathon/Workshop/Room 301 + 中文 | ✅ | 6 行全中 |
| C3 朗读全部按「我的收听语言」朗读 | ✅ | menu my_lang=en → en/Aria（读英文译文）；menu my_lang=yue → yue/WanLung（读中文原文）；notice my_lang=zh → zh/Xiaoxiao（读中文译文）；音色纠偏（menu en + 传入 WanLung → Aria） |
| C4 上传/超限/非图片可读错误 | ✅ | 400 `invalid_image`；上限 413 `image_too_large`（代码路径） |
| E3 隐私说明（语音/图片本机处理、不落盘、15 分钟缓存） | ✅ | 服务端仅内存缓存；音频缓存 20min ≥15min；图片/音频绝无临时文件 |
| F1 后端离线不白屏 | （前端范围） | `/api/health` 可达性由前端处理 |
| F2 翻译失败仍显示原文并标注；TTS 失败不阻塞 | ✅（API 契约） | `{text:null,error}` / `tts:null+tts_error`；前端据此回显原文；见 §4.4/§8 |
| G3 评测记录（ASR 样本/耗时/语言识别、翻译、TTS/OCR） | ✅ | 本文 |
| G4 无密钥、无大模型权重入库 | ✅ | 仓库无权重、无 key；Whisper/RapidOCR 模型在用户 `~/.cache` 首次联网下载；可选 `ECHOWAY_OPENDEV_API_KEY` 只存本机环境变量/`.env`（已 gitignore），不进前端、不入库（`git grep -i "sk-rf"` 为空；见 §12.6） |

> UI 相关验收（B4/B5/B7、C 系列交互、D 无障碍、E1/E2、F3/F4、G2 录制）由 lead 的 `tools/ui_e2e.py` / `tools/a11y_audit.py` / `tools/record_demo.py` 记录，见 `docs/E2E_REPORT.md` 等。

## 12. 赛事官方 OpenDev 模型接入（2026-12-20）

### 12.1 背景与设计

CP1 通过后，平台为每位队员开通赛事官方 **OpenDev 通行证**（`credits.next-router.org`，每个检查点 US$100 额度；邮件原文见提醒，`openi`/`opendev` 字段在 `/api/credits`）。额度通过 OpenAI 兼容端点 `https://api.openai-next.com/v1` 提供（`/v1/models` 实测 **434 个模型**：Claude / GPT / Gemini / DeepSeek / Qwen / GLM / 图像与视频模型等）。使用规则要求：**Key 仅限本人、本机/自写程序直接调用**，不得交给他人或接入 NewAPI / OneAPI / sub2api 等中转聚合系统——本项目是本地单机应用，服务端直接调用，不提供公网代理，符合规则。

目标：用官方额度提升翻译质量（粤语混说、菜单/告示术语）并验证真实可用性，同时保留无 Key 时可用。

实现（`server/translate.py` / `server/config.py` / `server/app.py`）：

- 新增提供方 `opendev`：`POST {base}/chat/completions`，`Authorization: Bearer $ECHOWAY_OPENDEV_API_KEY`，默认模型 `deepseek-v4-flash`（`ECHOWAY_OPENDEV_MODEL` 可换）、超时 25s。普通文本走 `system`（严格译文要求）→ `user`；单句/多目标逐目标调用。
- 默认链 `auto`：**有 Key → `["opendev", "mymemory"]`；无 Key → `["mymemory"]`**（`ECHOWAY_TRANSLATE_PROVIDER=opendev|mymemory|local` 可强制）。`opendev` 失败（401/429/超时/空文本/非法 JSON）会把失败原因写入错误串并回退 `mymemory`（再本地 NMT，若开启）；`translations[*].provider` 如实标注 `opendev` / `mymemory` / `cache` / `passthrough`。
- **图片批量**：同一目标语言的整图行文本在一次请求内翻译（`translate_many` → `_translate_opendev_batch`，按行编号 JSON 输出）；批量失败（长度不符/空行/非 JSON）自动回退逐条 `translate_text`（逐行 MyMemory），某行仍失败则 `text:null` 不阻塞其他行。
- 缓存：key 带 provider 命名空间（`opendev:`），不与 MyMemory 缓存混用；命中返回 `provider="cache", ms=0`。
- 安全：Key 只从环境变量 `ECHOWAY_OPENDEV_API_KEY`（或本地 `.env`，已 gitignore）读取；`/api/health` 只暴露 `enabled/model/base_url/timeout_sec`，**不回显 Key**；日志不打印 Key；仓库新增 `.env.example`（占位符）；`git grep -i "sk-rf"` 无命中。

### 12.2 模型选型实测（直连 3 句：混说→en / 菜单→en / 告示→zh，单次耗时 ms）

| 模型 | 混说→en | 菜单→en | 告示→zh | 备注 |
|---|---|---|---|---|
| `deepseek-v4-flash` | 1924 | 2152 | 2088 | 质量好、稳定，**选用** |
| `gpt-5.4-mini` | 2746 | 3038 | 2252 | 质量好，略慢 |
| `glm-5.3-flash` | 2715 | 6031 | 3457 | 波动大 |
| `qwen3.8-flash` | 3699 | 12534 | 4242 | 明显偏慢（有长尾） |
| `deepseek-v4.1-flash` | 3888 | 5003（空） | 4153 | 慢且出现空译文，弃用 |

### 12.3 在线实测（12-20 10:01–10:08，本机，OpenDev 开启，8000 端口）

`/api/translate`（单句）：

| 句子 | 端到端 | 翻译阶段 | 译文（`deepseek-v4-flash`） |
|---|---|---|---|
| 混说→en | 3082ms | 3042ms | "Today we will talk about Large Language Model applications and how to do Real-Time Translation." |
| 告示→zh | 4040ms | 4016ms | "黑客松工作坊——301室，下午2点。请携带笔记本电脑。" |
| 菠萝油 $12→en | 3045ms | 3039ms | "Pineapple bun with butter $12" |
| 同句重复 | 5–26ms | 0ms（cache） | — |

`/api/utterance`（冷翻译、冷 TTS）：

| 输入 | 端到端 | 翻译阶段（opendev） | TTS |
|---|---|---|---|
| `lecture_yue.mp3` yue→en | 11935ms | 2557ms | en-US-AriaNeural 2662ms |
| `lecture_en.mp3` en→zh | 10260ms | 2860ms | zh-CN-XiaoxiaoNeural 2216ms |

`/api/image/translate`（冷 / 热）：

| 输入 | 冷启动总耗时 | OCR | 翻译（批量） | TTS | 热缓存 |
|---|---|---|---|---|---|
| 菜单 `menu_zh.png`（13 行，my_lang=en） | **9193ms** | 3100ms | 3792ms（13 行一次批量：11 opendev + 1 cache + 1 passthrough） | Aria 2206ms | 1411ms |
| 告示 `notice_en.png`（6 行，my_lang=zh） | **8401ms** | 2563ms | 3333ms（6 行一次批量） | Xiaoxiao 2416ms | 1441ms |

对比旧链路（12-16，MyMemory 逐行）：菜单冷 12.05s → **9.2s**，告示冷 10.4s → **8.4s**（整图由 13/6 次串行请求变为 1 次批量请求）。单句翻译阶段 OpenDev 2.5–4.0s，略慢于 MyMemory 常态 0.8–1.1s（但无首轮 5.7s 限速长尾）；翻译质量（尤其粤语混说与术语统一）更好。

### 12.4 复验

| 项目 | 结果 |
|---|---|
| 冒烟（12-20 10:07） | **48/48 通过**（asr 6/6 平均 4461ms；utterance 4/4 平均 4900ms；image 4/4 平均 1023ms；translate 8/8 平均 9ms、tts 5/5 平均 7ms（命中缓存）；errors 15/15 平均 7ms；`health.translate`: provider=opendev、local=False）。修复测试两处环境敏感断言：菜单 TTS 文案 `pineapple bun` 不区分大小写（OpenDev 输出 "Pineapple bun with butter"）；整图翻译缓存命中时 `translate_ms=0` 合法。 |
| E2E（12-20 10:08） | **25/25 通过**（`docs/E2E_REPORT.md`）：B1 7.1s（ASR 6.8s、MT/TTS 缓存）、B2 4.5s（ASR 4.5s、缓存）、C1 13 行 4.9s、C2 6 行且旧结果清空；截图 01–09 已更新。 |
| 单元测试 | **36/36**（12-20 当时；新增 8 项：带 OpenDev 的 provider 顺序、无 Key 跳过、`_clean_llm_text`、单句+缓存、opendev 失败回退 mymemory、批量、批量失败回退逐条、批量解析；12-25 新增 TTS 重试/退避 3 项后为 **39/39**，见 §12.7）；`node tests/test_web_utils.mjs` 8/8；`link_audit` 0 断链（12-20 为 20 文件 87 链接，12-25 为 20 文件 91 链接）。 |
| 无 Key 启动（8015） | `health.translate`: provider=`mymemory`、order=`["mymemory"]`、opendev.enabled=false、local=false；`/api/translate` 由 mymemory 返回——无 Key 时行为与 12-16 一致。 |
| MyMemory 对比（同时刻直连 3 句） | 混说 1895ms → "Today, we're going to talk about Large Language Model applications and how to do Real-Time Translation."；菠萝油 1671ms → "Pineapple Bun with Butter $12"；告示 1589ms → "黑客马拉松工作坊 — 301室，下午2点。请携带您的笔记本电脑。"。三句简单样本两者均可接受；OpenDev 胜在整图批量一致性/术语统一与更稳（无 5.7s 首轮长尾），MyMemory 胜在单句更快且免 Key。 |

- **平台同步（12-20 11:31）**：`POST /api/team/repo/refresh` 后 `commits_total=27`、`commits_7d=27`、`days_7d=3`（12-16/12-17/12-20）、`last_commit=09bbcbd`、`has_release=true`；CP2 自动项 `auto_ok=true`（active/run/evidence 全满足）、状态 `review`（人工审核中）；CP3 `waiting`；平台每周进度 D3 已发布（475 字）；CP2 备注已更新为含 OpenDev 接入说明。

### 12.5 官方额度里的 ASR / TTS 为何未采用

实测（直连 `/v1/audio/transcriptions`、`/v1/audio/speech` 等）：`whisper-1` 识别 yue 6.2s（输出繁体、不更快）/ mixed 4.7s，与本地 small（4.4–6.0s）相当或更慢；`gpt-4o-mini-transcribe`、`gpt-4o-transcribe` 返回 `upstream_rate_limit`（上游过载）；`tts-1` 全部上游过载；`qwen3-tts-flash`（Cherry）4.9–5.6s，慢于 edge-tts 1.2–2.4s。结论：**只把官方额度用在 LLM 翻译**；ASR 保留本地 Whisper（隐私 + 稳定），TTS 保留 edge-tts。官方额度中的图像/视频模型与赛道四当前产品形态无关，未接入。

### 12.6 合规与限制

- Key 仅存本机环境变量/`.env`（gitignore）；仓库、前端、日志、视频、文档均不含 Key；未接入任何中转/聚合；不向他人分发。
- 若 OpenDev 限流/超时/额度用尽：自动回退 MyMemory（`provider` 如实标注），不影响可用性；回退路径由单测与无 Key 启动验证。
- 图片批量请求把整图 6–13 行文本放一个请求，已验证；行数特别多/超长图片的 token 上限未压测。
- 官方翻译为在线调用：待翻译文本现在默认发往 `api.openai-next.com`（OpenDev），未配置 Key 时发往 MyMemory；界面与 README 隐私表已同步更新。

### 12.7 12-25 复验（用户提供 OpenDev Key；TTS 抖动与重试加固）

**背景 1：在线展示页打不开（网络原因，非部署问题）。** 12-25 用户在本机 Chrome 打开 `https://yeii-jia.github.io/YL/` 报 `ERR_CONNECTION_RESET`（「连接已重置」、「无法访问此网站」）。核查：GitHub API 显示仓库 public、`has_pages=true`、最近一次 Pages 部署为 2026-12-24 02:40:58Z；`curl --http1.1` 主页面偶发 200，而图片/视频资源间歇被重置（`Recv failure: Connection was reset`）；本机未启用系统代理（WinINET/WinHTTP 直连）。→ 属于本机网络到 GitHub Pages 的不稳定，仓库与部署正常。**本地替代入口**（均已实测）：本应用 `http://127.0.0.1:8000`（`python app.py`）；同一展示页 `http://127.0.0.1:8080/`（`python -m http.server 8080 --bind 127.0.0.1 -d docs`，3 张截图 1440px、2 段视频 61.11s / 173.125s 完整加载）。README 排障已记录这两种本地预览方式。

**背景 2：用户提供 OpenDev Key。** Key 只写入本机 `.env`（已 gitignore，不入库；`git grep` 无命中）；`app.py` 新增启动时自动读取项目根目录 `.env`（commit `218e2e3`）。本机 8000 端口、OpenDev 开启、模型 `deepseek-v4-flash` 下复验：

| 请求 | 结果 |
|---|---|
| `POST /api/translate` 中文→英 | 200，2.7s，`provider=opendev` |
| `POST /api/utterance` `lecture_yue.mp3` 粤→英 | 200，13.8s（ASR 6.5s、翻译 opendev 3.4s、TTS en-US-AriaNeural 3.9s） |
| `POST /api/image/translate` `menu_zh.png` 13 行（my_lang=en） | 200，9.8s（OCR 3.7s、翻译 4.3s：12 opendev + 1 passthrough、TTS 1.4s） |
| `GET /api/health` | `translate.provider=opendev`、`order=["opendev","mymemory"]`、ASR/TTS/OCR 就绪；不回显 Key |

**E2E（12-25 14:28）**：**25/25 通过**（`docs/E2E_REPORT.md`、截图 01–09 更新）：B1 粤语示例端到端 12.8s（ASR 12.6s、MT/TTS 命中缓存）、B2 英文示例 10.7s、C1 菜单 13 行 17.8s（OCR 真实）、C2 告示 6 行且旧结果清空、F4/F4b 无异常/无 5xx。页面隐私文案同步补上 OpenDev 大模型（`web/index.html` 实时/拍照隐私提示、关于页流程图与 MT 说明、延迟表与隐私清单），与 README 隐私表一致。

**TTS 抖动与重试加固（12-25）。** 12-25 14:05–14:20 期间 edge-tts 上游 `speech.platform.bing.com:443` 在本机网络下间歇不可达（`ClientConnectorError` / `ClientConnectionResetError` / `TTSError: 语音合成超时（>20s）`），同一窗口内其它 TTS 调用正常（1.2–2.4s），属上游网络瞬时抖动，非功能回归：

| 时间 | 配置 | 结果 | 失败项 |
|---|---|---|---|
| 12-25 14:04（冷缓存） | `TTS_RETRIES=2`（共 2 次尝试） | **44/48** | 4 项均为 edge-tts 网络失败；ASR 6/6、翻译 8/8、错误契约 15/15 全过 |
| 12-25 14:17（冷缓存） | `TTS_RETRIES=3`（共 3 次尝试） | **46/48** | 2 项均为 edge-tts（`zh-CN-XiaoxiaoNeural`、`zh-HK-WanLungNeural` 各连续 3 次瞬时失败；同窗口 TTS 5/5 成功） |
| 12-25 14:33（热缓存） | `TTS_RETRIES=3` | **48/48** | —（翻译/TTS 命中缓存；ASR 真实 6.9–8.8s；`health.asr: small load_ms=4587`、`translate provider=opendev`） |

- 评估过的 TTS 替代方案（均放弃）：① OpenDev `/v1/audio/speech`：`qwen3-tts-flash`（Cherry/Ethan/Serena × zh/yue/en）当时全部 400 `upstream_error`；② 有道 `dict.youdao.com/dictvoice`：连接被重置/500；③ Google Translate TTS：200 但单句 23s，太慢。→ 主链路维持 edge-tts。
- 改动：`ECHOWAY_TTS_RETRIES` 默认 2→3（失败重试 2 次），退避改为指数 0.6s / 1.2s（`_backoff_seconds`，上限 3s），单次超时仍 20s；新增 TTS 重试单测 3 项（退避序列、两次失败后成功、全部失败抛 `TTSError`）→ 单测 **39/39**（`tests/test_core.py`）。降级行为不变：TTS 失败时 `/api/utterance`、`/api/image/translate` 仍 200，字幕/译文照常返回（`tts:null` 或按行标注）。
- 启智（OpenI）200 算力积分：需队员账号登录且本机 CPU 已能完整运行（模型预热约 5–7s、单句 10–15s），本次未使用；如需公网 Demo 可后续用该算力部署。

### 12.8 12-27 整改复验：可复现延迟基准与「字幕先行 / 朗读后置」（回应官方 CP3 体检）

**官方 CP3 体检（12-27）的要点**：① 问题陈述像产品说明书，没有交代"谁 / 在什么场景 / 具体损失"；② 延迟只列了分段，没告诉评审哪一段是团队的核心贡献；③ 看不到真实用户测试与清晰的队友分工（建议写清"预期谁做什么"并请一位真实队友认领一块）；④ 功能很全，但缺少"能跑起来"的实证，要求提交一次**可复现的 E2E 延迟基准（固定 4 个样本）**，说明各耗时段。对应处理：①③ 见 [`PRODUCT.md`](PRODUCT.md) §1、[`PLATFORM_UPDATE_1227.md`](PLATFORM_UPDATE_1227.md)、[`TEAM.md`](TEAM.md)「12-27 待认领」；②④ 见本节。

#### (1) 改动：朗读移出字幕关键路径（12-27，无后端 API 变更）

旧链路（12-16 起，截至 12-25）：浏览器 `POST /api/utterance` → 服务端同步执行 ASR → 翻译 → TTS → 一次性返回；**字幕必须等 TTS 合成完才上屏**（旧脚注四项中「字幕上屏」与「语音」同一刻出现，TTS 的 2.4–4.2s 全部计入用户等字幕的时间）。

12-27 起（`web/js/live.js`，后端未改）：

- 前端请求 `/api/utterance` 时固定传 `my_lang=off`（服务端本就支持：识别出 `off`/空时只做 ASR + 翻译并返回 `tts:null`），**字幕在 ASR + 翻译完成时立即上屏**，卡片右下显示「TTS 合成中」；
- 随后前端按 `readPlan()`（`web/js/util.js`，规则与后端"同族读原文、跨族读译文"一致）单独调用 `POST /api/tts`；完成后卡片刷新为 `TTS x.xs · 端到端 x.xs`，并在朗读开关开启时自动播放（`speaker.playBlob`），失败只显示「TTS 不可用」，**不阻塞字幕**；
- 延迟仪表与脚注改为 5 项：`ASR / MT / 字幕上屏 / TTS / 端到端`；`端到端 = 字幕上屏 + TTS`；重播/暂停仍可用（重播走同一 `POST /api/tts`）。
- 自测：Node 8→**9 项**（新增 `pickText/readPlan` 用例）；浏览器探针 `_research/two_phase_probe.py`（原始结果 [`docs/benchmark/two_phase_probe_1227.json`](benchmark/two_phase_probe_1227.json)）：冷 TTS 下字幕 **10.53s** 先上屏且 `data-tts-state=pending`，TTS **3.08s** 后完成（脚注 `ASR 7.2s · MT 3.2s · 字幕 10.4s · TTS 3.1s · 端到端 13.5s`），自动朗读 `is-playing`、重播/停止正常，无控制台异常 / 无 5xx，`localStorage` 不含 `blob:` 音频 URL。

#### (2) 可复现延迟基准（固定 4 样本；脚本 + 原始 JSON 入库）

`tools/latency_breakdown.py` 固定使用仓库内置 4 段示例，每例按**冷**（新起服务、缓存为空后的第一次）与**热**（同进程第二次；翻译/TTS 命中缓存，ASR 无缓存、每次真实推理）各跑 1 次：

| 用例 | 音频 | 源语言设置 | 收听 / 朗读语言 |
|---|---|---|---|
| 粤语课堂 → 英文 | `samples/lecture_yue.mp3`（12.2s） | yue | en |
| 普通话课堂 → 英文 | `samples/lecture_zh.mp3`（10.1s） | zh | en |
| 英文课堂 → 中文 | `samples/lecture_en.mp3`（10.8s） | en | zh |
| 中英混说 → 英文 | `samples/lecture_mixed.mp3`（11.7s） | auto | en |

复跑（服务已启动；每轮模式前建议重启服务得到冷缓存）：

```powershell
python tools\latency_breakdown.py --mode inline   --out latency_inline.json    # 12-25 及以前的同步口径
python tools\latency_breakdown.py --mode deferred --out latency_deferred.json  # 12-27 前端两阶段口径
```

口径：`字幕上屏 = 客户端从发出 /api/utterance 到收到响应`（含 ASR + 翻译 + HTTP 往返）；旧口径 `inline` 的响应已含 TTS，故其字幕上屏 = 语音就绪；新口径 `deferred` 的语音就绪 = 字幕上屏 + 随后 `/api/tts` 往返。计时为**真实 HTTP 往返**，不含自动聆听的静音断句窗口（约 1.2–1.5s）与浏览器渲染（数十 ms）。原始结果（12-27 14:00 / 14:09，OpenDev `deepseek-v4-flash`、Whisper `small` int8、edge-tts、`TTS_RETRIES=3`，单次测量）：[`docs/benchmark/latency_inline_1227.json`](benchmark/latency_inline_1227.json)、[`docs/benchmark/latency_deferred_1227.json`](benchmark/latency_deferred_1227.json)。

**表 A · 旧口径（inline，服务端同步 TTS；12-27 13:59–14:00 采集；单位 s）**

| 场景 | 轮次 | ASR | 翻译 | TTS | 字幕上屏 = 语音就绪 | 服务端合计 |
|---|---|---|---|---|---|---|
| 粤语课堂 → 英文 | 冷 | 6.17 | 3.61 | 2.35 | **12.16** | 12.15 |
| 粤语课堂 → 英文 | 热 | 5.81 | 0.00（缓存） | 0.00（缓存） | 5.83 | 5.82 |
| 普通话课堂 → 英文 | 冷 | 4.88 | 7.92 | 3.14 | **15.96** | 15.95 |
| 普通话课堂 → 英文 | 热 | 4.66 | 0.00（缓存） | 0.00（缓存） | 4.67 | 4.66 |
| 英文课堂 → 中文 | 冷 | 3.17 | 3.22 | 2.63 | **9.05** | 9.02 |
| 英文课堂 → 中文 | 热 | 3.32 | 0.00（缓存） | 0.00（缓存） | 3.36 | 3.33 |
| 中英混说 → 英文 | 冷 | 6.92 | 2.81 | 3.11 | **12.86** | 12.85 |
| 中英混说 → 英文 | 热 | 6.11 | 0.00（缓存） | 0.00（缓存） | 6.12 | 6.11 |
| **平均（4 例）** | **冷** | **5.29** | **4.39** | **2.81** | **12.51** | **12.49** |
| **平均（4 例）** | **热** | **4.97** | 0.00 | 0.00 | **5.00** | **4.98** |

**表 B · 新口径（deferred，字幕先行 / TTS 后置；12-27 14:09–14:10 采集；单位 s）**

| 场景 | 轮次 | ASR | 翻译 | TTS（后置） | 字幕上屏 | 语音就绪 | 服务端合计（ASR+MT+TTS） |
|---|---|---|---|---|---|---|---|
| 粤语课堂 → 英文 | 冷 | 5.61 | 2.97 | 3.54 | **11.01**\* | **14.56**\* | 12.14 |
| 粤语课堂 → 英文 | 热 | 5.29 | 0.00（缓存） | 0.00（缓存） | 5.30 | 5.31 | 5.29 |
| 普通话课堂 → 英文 | 冷 | 5.34 | 2.96 | 3.17 | **8.31** | **11.49** | 11.48 |
| 普通话课堂 → 英文 | 热 | 4.75 | 0.00（缓存） | 0.00（缓存） | 4.76 | 4.77 | 4.75 |
| 英文课堂 → 中文 | 冷 | 3.37 | 3.89 | 4.16 | **7.27** | **11.44** | 11.42 |
| 英文课堂 → 中文 | 热 | 3.41 | 0.00（缓存） | 0.00（缓存） | 3.42 | 3.42 | 3.41 |
| 中英混说 → 英文 | 冷 | 6.00 | 2.99 | 3.14 | **9.00** | **12.15** | 12.13 |
| 中英混说 → 英文 | 热 | 6.56 | 0.00（缓存） | 0.00（缓存） | 6.58 | 6.59 | 6.57 |
| **平均（4 例）** | **冷** | **5.08** | **3.20** | **3.50** | **8.90** | **12.41** | **11.79** |
| **平均（4 例）** | **热** | **5.00** | 0.00 | 0.00 | **5.01** | **5.02** | **5.01** |

\* 粤语冷例的客户端等待比服务端自报字幕耗时（8.60s）多约 2.4s：这是重启后首个请求撞上服务启动收尾的一次性排队（其它三例客户端与服务端差 ≤8ms；inline 对照首例无此排队）。按服务端自报，该例字幕 8.60s、语音就绪 12.15s；剔除该排队后冷均字幕约 **8.29s**、语音约 **11.81s**。

**怎么读这两张表**

- **旧口径**：字幕上屏 = 语音就绪 = ASR + 翻译 + TTS，冷均 **12.51s**（9.05–15.96s），热均 **5.00s**。
- **新口径**：字幕上屏 = ASR + 翻译，冷均 **8.90s**（7.27–11.01s；剔除首例排队 8.29s），热均 **5.01s**；语音就绪 = 字幕上屏 + 后置 TTS，冷均 **12.41s**（11.44–14.56s），热均 **5.02s**。**同一轮内，字幕比语音稳定早一个 TTS 段：冷 2.4–4.2s（粤 3.54 / 普 3.17 / 英 4.17 / 混 3.15s）。**
- **核心贡献（回应反馈 ②）**：我们做的不是"把 ASR 变快"（整段批处理 Whisper 在无 GPU 下 3.4–6.9s/句，流式 ASR 是 roadmap），而是**把"用户何时看到字"从"用户何时听到声"里拆出来**：朗读后置后，字幕关键路径从 `ASR+MT+TTS` 变为 `ASR+MT`，固定省掉一个 TTS 段（冷 2.4–4.2s，约占新口径语音就绪的 20–27%）；语音就绪本身不变（12.51→12.41s，在噪声内）。**ASR 仍是绝对瓶颈**：冷占字幕上屏 46–67%（3.37–6.00s）、热占约 99.7%（4.75–6.56s），所以「≤3.5s」在现有 CPU 批处理 ASR 下不可能达成，下一步是流式 / GPU。
- **波动与对照**：单次测量，OpenDev 单句在 2.8–7.9s 间波动（旧口径 zh 冷翻译 7.92s vs 新口径 2.96s），因此旧→新总量差（12.51→8.90，−3.61s）混合了翻译网络波动；**结构性结论以"同轮字幕上屏 vs 语音就绪之差 = TTS 段"为准**。改造前 12-20 / 12-25 的旧口径记录（§12.3、§12.7）保留原值。

#### (3) 12-27 复验（同一服务：OpenDev 开启、`deepseek-v4-flash`、Whisper small int8、TTS_RETRIES=3）

| 检查 | 结果 |
|---|---|
| **E2E（14:11–14:12）** | **25/25 通过**（`docs/E2E_REPORT.md`、截图 01–09 更新）：B1 12.1s，抓取瞬间脚注 `ASR 7.4s · MT 4.4s · 字幕 11.8s · TTS 合成中`，随后 `03-live-en-zh.png` 可见第 1 句 `TTS 2.5s · 端到端 14.3s`、第 2 句 `字幕 8.9s · TTS 合成中`；B2 8.9s；C1 菜单 13 行 14.9s；C2 告示 6 行；F4/F4b 无异常 / 无 5xx。 |
| **两阶段探针** | PASS（见上文 (1)；[`docs/benchmark/two_phase_probe_1227.json`](benchmark/two_phase_probe_1227.json)） |
| **冒烟（14:13–14:15）** | **48/48 通过**：health 2/2、static 4/4、asr 6/6 均 4868ms、translate 8/8 均 2809ms、tts 5/5 均 1531ms、utterance 4/4 均 7772ms（部分缓存暖）、image 4/4 均 2146ms、errors 15/15；`health.asr: small load_ms=4009`、`ocr load_ms=846`、`translate provider=opendev` |
| **单测 / 静态 / 链接** | Python **39/39**（12-25 后未改后端逻辑）；Node **9/9**；`node --check` 三文件通过；文档链接审计 **0 断链**（文件/链接数见 README 五分钟复验行） |
| **无障碍审计** | 桌面 3 视图 + 移动 3 视图 **0 问题**（`docs/A11Y_REPORT.md` 更新；新增「字幕上屏」仪表沿用原网格与对比度） |
