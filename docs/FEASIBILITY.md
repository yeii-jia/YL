# 技术可行性报告（FEASIBILITY）

> EchoWay 一路同声 · v0.1.0 · 实测日期 **2026-12-16**（Asia/Shanghai）
> 本文所有数字均来自本机真实运行日志，未做理想化估计；原始日志/基准 JSON 在 `_research/`（已 gitignore，不入库），可复现命令见文末。
> 配套的测试记录见 [`EVALUATION.md`](EVALUATION.md)。
>
> **2026-12-20 更新**：CP1 通过后拿到赛事官方 OpenDev 额度，翻译主链已改为官方 OpenDev 大模型（`deepseek-v4-flash`，整图批量；未配置 Key/失败时回退 MyMemory），冒烟 48/48 与 E2E 25/25 复跑通过。本文档保留 12-16 的选型与可行性记录（当时无 API Key 前提下的结论仍成立，作为回退链路数据）；新接入的模型选型、实测与合规见 [`EVALUATION.md`](EVALUATION.md) 节 12。

## 0. 结论速览（TL;DR）

| 能力 | 最终选型 | 实测结论 | 是否可用 |
|---|---|---|---|
| ASR 语音识别 | **faster-whisper `small`**，CPU int8，8 线程，VAD + 提示词 | 10–12s 音频约 **3.4–8.8s**（RTF 0.28–0.85）；粤语/混说识别质量可接受，自动检测 `zh`(0.99)；**不能传 `language=yue`**（small/base 无粤语 token，输出空串或复读，且慢 2–5 倍） | ✅ 默认引擎 |
| ASR 轻量对照 | faster-whisper `base` | 2–3 倍快（约 1.5–3.0s，RTF 0.17–0.25），但粤语同音错字明显（「早晨」→「組織」）、混说把 `large` 听成「哈拉斯」，无标点 | ❌ 仅在 `ECHOWAY_ASR_MODEL=base` 可选备用 |
| 翻译 MT | **MyMemory 免费 API**（主）+ 内存缓存；本地 Marian 仅实验、**默认关闭** | en→zh 0.7s，zh→en 短句 0.9s、长句 0.9–5.7s；常见菜单/课堂句质量好；需联网、无 SLA | ✅ 默认（需网络） |
| 本地 NMT 回退 | Helsinki-NLP `opus-mt-zh-en`（77.9M 参数，312MB） | 加载含下载 112s；能翻但不稳定（「菠萝油」→ Pineapple oil），en→zh 权重在 hf-mirror 卡 0 字节未能实测 | ⚠️ 实验性，`ECHOWAY_LOCAL_MT=1` 才启用 |
| TTS 语音合成 | **edge-tts 7.4.2**（7 个音色） | 单次 **1.1–2.4s**（偶发 6.6s 网络抖动）；有缓存后 4–5ms；无需 key | ✅ 默认（需网络） |
| OCR 文字识别 | **RapidOCR 1.4.4**（onnxruntime CPU） | 初始化 1.0s；菜单图 1080×1640 约 **3.1–5.2s**、告示 1280×960 约 **3.0–3.2s**；中英文稳定 | ✅ 默认引擎 |
| 图片翻译 | OCR → 逐行翻译（3 并发）→ 整体 TTS | 菜单 13 行共 **10.4–14.0s**；告示 6 行 **9.5–10.4s**；仅 OCR+翻译（my_lang=off）约 **1.6–4.5s** | ✅ 可用，偏慢 |
| 单句同传 `/api/utterance` | ASR → MT → TTS 一次往返 | 后端单请求 **5.6–8.4s**（正常）；CPU 被抢占/冷启动时 **11.2–18.1s** | ✅ 可用，未达 ≤3.5s 目标 |
| 离线可用性 | ASR / OCR 本机；翻译 / TTS 需联网 | 断网时 ASR/OCR 正常，翻译 503、TTS 降级（`tts:null + tts_error`） | ⚠️ 部分依赖网络 |

**一句话**：在「无 API Key、无 GPU、CPU 8 核、hf-mirror 可用、Google 翻译不可达」的约束下，ASR/OCR/TTS 三条本机或免费链路全部验证可行；翻译依赖 MyMemory 免费服务是最大外部不确定性；延迟未达到产品愿景的 ≤3.5s/句，差在 ASR 整段批处理与远程翻译/语音的往返，已在 [`EVALUATION.md`](EVALUATION.md) 中如实记录并给出改进路线。

---

## 1. 测试环境

| 项 | 值 |
|---|---|
| 机器 | AMD Ryzen 7 7735H（8 物理核 / 16 逻辑线程，Radeon 核显，无独立 GPU/CUDA） |
| 内存 | 15.2 GB |
| 系统 | Windows 11 家庭版 中文版（10.0.26300），PowerShell |
| Python | 3.12.10（系统 Python，pip 安装到全局 site-packages） |
| 关键依赖（实测版本） | fastapi 0.140.9、uvicorn 0.51.0、pydantic 2.13.4、python-multipart 0.0.34、faster-whisper 1.2.1（ctranslate2 4.9.3 + av 16.1.0 + tokenizers）、edge-tts 7.4.2、rapidocr-onnxruntime 1.4.4（onnxruntime 1.32.0、opencv-python 4.13.0.92）、numpy 2.4.6、pillow 11.3.0、requests 2.34.2、opencc-python-reimplemented 0.1.7、imageio-ffmpeg 0.6.0 |
| 可选依赖（本地 MT） | torch 2.12.1+cpu、transformers 5.20.1、sentencepiece 0.2.3（**不写入 `requirements.txt`**，见 `requirements-local-mt.txt`） |
| 无 | ffmpeg 命令行（用 imageio-ffmpeg 自带 exe 生成 WAV；运行期解码全部走 faster-whisper 自带的 PyAV） |
| 服务端口 | 默认 `127.0.0.1:8000`，可用 `PORT` 覆盖；测试用 8000 / 8010 |

测试素材（`samples/`，全部由 `samples/gen_samples.py` 真实生成）：

| 文件 | 时长 | 大小 | 说明 |
|---|---|---|---|
| `lecture_yue.mp3` | 12.19s | 71.4 KB | 粤语课堂（`zh-HK-WanLungNeural` 男声） |
| `lecture_zh.mp3` | 10.08s | 59.1 KB | 普通话课堂（`zh-CN-XiaoxiaoNeural` 女声） |
| `lecture_en.mp3` | 11.95s | 70.0 KB | 英文 workshop（`en-US-AriaNeural` 女声） |
| `lecture_mixed.mp3` | 11.28s | 66.1 KB | 粤语夹英文术语（`zh-HK-WanLungNeural`） |
| `wav/*.wav`（4 个） | 同上 | 315–381 KB | 16-bit PCM / 16 kHz / 单声道，供浏览器假麦克风 |
| `menu_zh.png` | 1080×1640 | 1.4 MB | 港式茶餐厅中文菜单，OCR 识别 **13 行**（标题/副标/8 菜名价格/标语等） |
| `notice_en.png` | 1280×960 | 0.69 MB | 英文活动告示，OCR 识别 **6 行** |

---

## 2. 网络与外部依赖实测

| 目标 | 结果 | 结论 |
|---|---|---|
| `huggingface.co` | 连接失败（curl 000） | **不可达** |
| `hf-mirror.com` | 可达，限速明显：小文件（base 141MB）约 51.5s，small 464MB 约 135.1s；大文件（opus-mt-en-zh 约 300MB）出现长时间 0 字节/中断 | 作为模型下载镜像，需重试与耐心 |
| PyPI | 可达 | `pip install` 正常 |
| MyMemory API（`api.mymemory.translated.net/get`） | 可达；免 key；有匿名配额/限速 | 主翻译提供方；无 SLA |
| edge-tts 端点 | 可达；7 个音色全部可用 | 主 TTS 提供方；无 key |
| Google 翻译 | 不可用 | 放弃 |
| 其他 API Key | 无 | 全链路不使用任何密钥 |

**HF 镜像自动探测**（`server/config.py`）：导入 faster-whisper / huggingface_hub **之前**先用 `socket` 探测 `huggingface.co:443`（短超时），不可达则 `os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")`；已设置 `HF_ENDPOINT` 时尊重用户设置。日志会打印「使用已设置的 HF_ENDPOINT=…」或「自动切换 HF_ENDPOINT」。

模型缓存（首次运行需联网下载，之后离线可用）：`Systran/faster-whisper-small` 463.7 MB（默认，必需）；`Systran/faster-whisper-base` 141 MB（仅 `ECHOWAY_ASR_MODEL=base` 时需要）；`Helsinki-NLP/opus-mt-zh-en` 430 MB（仅本地 MT 实验）。**仓库不含任何权重**，`.cache/` 在用户目录。

---

## 3. ASR 语音识别（faster-whisper）

### 3.1 候选模型与取舍

| 候选 | 体积 | 是否实测 | 结论 |
|---|---|---|---|
| `tiny` | ~75 MB | 未测 | 中文质量预期更差；省下的时间有限（small 已够快），不选 |
| `base` | 141 MB | ✅ 完整基准（`_research/bench_asr_base.json`） | 速度最好，但粤语/混说错字多、无标点，作为可选轻量模式保留 |
| **`small`** | 464 MB | ✅ 完整基准 + 服务内 smoke（`_research/bench_asr_small_vad.json`） | **默认**：质量/速度平衡最好 |
| `medium` | ~1.5 GB | ❌ 未测 | 下载在 hf-mirror 受限（按 ~1–3 MB/s 估算需 8–15 分钟）且 CPU 推理约为 small 的 2.5–3 倍（预计 RTF > 1.5，10–12s 音频需 15–25s+），与「实时」目标背道而驰，时间预算内不评估 |
| `large-v3-turbo` | ~1.6 GB | ❌ 未测 | 同上；且 large 系列才有真正的 `yue` token，但在无 GPU 机器上 RTF 不可接受 |

> 说明：这是**有意不评估**而非失败——评测环境无 GPU、下载限速、且 60–90 分钟窗口内优先保证全链路可用；若后续有 GPU 或更宽裕的离线时间，`large-v3-turbo` 是提升粤语书面语准确率的首选实验项。

### 3.2 基准方法

`_research/bench_asr.py`：faster-whisper `WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=0)`（0=自动，实际会用到 16 逻辑线程）；`transcribe(..., beam_size=5, vad_filter=True, vad_parameters={min_silence_duration_ms:500, speech_pad_ms:200}, condition_on_previous_text=False)`；**不注入提示词**。每段样本按 `auto` / `zh` / `en`（对粤语与混说还测 `yue`）各跑一次。时长取 `info.duration`；RTF = asr_ms / 音频时长。

> 服务内配置不同：`cpu_threads=8`（物理核数）、`language=zh|yue` 时注入粤语/普通话提示词、中文输出经 OpenCC `t2s` 转简体。因此服务内耗时（下表 3.3）整体快于基准脚本（下表 3.4 的 small 行是在有其他任务并发、线程自动的时段测得），**评测以服务内实测为准**。

### 3.3 默认配置（small）服务内实测

来自 `_research/smoke.log`（单独客户端、无并发、整机空闲）：

| 样本 | 请求 language | 检测 → 生效 language | 概率 | asr_ms | RTF | 文本（节选，已验证关键字） |
|---|---|---|---|---|---|---|
| lecture_yue.mp3（12.19s） | yue | zh → **yue**（映射 zh 解码） | 1.00 | 5392 | 0.44 | 「各位同学早晨,欢迎来到今天的 AI 课堂。今天我们会一起研究,怎样用语音和图像,帮大家跨越语言的障碍。」 |
| lecture_zh.mp3（10.08s） | zh | zh | 1.00 | 4715 | 0.47 | 「大家好,欢迎来到今天的课堂,接下来我们会一起学习如何用人工智能帮助同学们跨越语言的障碍。」 |
| lecture_en.mp3（11.95s） | en | en | 1.00 | 3362 | 0.28 | "Good morning everyone and welcome to today's workshop. In this session…"（含 workshop/voice/multilingual） |
| lecture_mixed.mp3（11.28s） | auto | zh（0.993） | 0.993 | 6250 | 0.55 | 「今日我地会讲下 Large Language Model 嘅应用同埋点样做 Real-Time Translation帮同学更轻重感跟上课堂…」 |
| lecture_en.mp3（11.95s） | auto | en | 0.995 | 5388 | 0.45 | 同上（auto 多一次语言检测，比显式 en 慢约 2s） |
| 静音 2s wav | auto | en（0.37，无所谓） | — | 2271 | — | `""`（空文本，不产生幻觉） |

**结论**：默认 `small` 在 10–12s 音频上 **3.4–6.3s**；若语言未知用 `auto`，粤语/混说约 6–9s（服务内 mixed auto 6.25s，基准脚本 8.8s）。RTF 0.28–0.55（服务内），叠加系统负载可到 0.85。

### 3.4 `base` vs `small` 全量对照（基准脚本，VAD=1，无提示词，`_research/bench_asr_{base,small_vad}.json`）

音频时长：yue 12.19s，zh 10.08s，en 11.95s，mixed 11.28s；`yue_wav` = 同内容 WAV，`yue_webm` = 同内容 32kbps Opus/WebM；`silence` = 2s 静音。

| 模型（加载耗时） | 样本 | 请求 | asr_ms | RTF | 检测语言(概率) | 输出质量备注 |
|---|---|---|---|---|---|---|
| base（3483ms） | yue | auto | 2825 | 0.232 | zh(0.999) | 「各位**同學組織**,歡迎來到今天的AI課堂…」❌ 把「早晨」听成「組織」；繁体、无标点 |
| base | yue | yue | 33050 | 2.711 | yue(1.0) | `Our University University University…`（复读 448 token 上限）❌ |
| base | yue | zh | 1504 | 0.123 | zh(1.0) | 同上错误文本；简体（t2s 后） |
| base | zh | auto | 2203 | 0.219 | zh(0.999) | 内容正确，繁体、无标点 |
| base | en | auto | 2074 | 0.173 | en(0.985) | 文本完整正确，缺标点空格（"workshop.In"） |
| base | mixed | auto | 2476 | 0.219 | zh(0.991) | 「今日我哋會講**哈拉斯** language model…同埋…**更輕重**…」❌ `large`→「哈拉斯」 |
| base | mixed | yue | 27890 | 2.473 | yue(1.0) | `So So So So Thanks For For For For…` ❌ |
| base | mixed | zh | 1870 | 0.166 | zh(1.0) | 同 auto 错字 |
| base | yue_wav | auto / zh | 2922 / 1967 | 0.240 / 0.161 | zh | 与 mp3 同文本（错字相同）；WAV 略慢或相当 |
| base | yue_wav | yue | 49014 | 4.020 | yue(1.0) | `各位Help Help Help…` ❌ |
| base | yue_webm | auto / zh | 3036 / 1977 | 0.249 / 0.162 | zh | 与 mp3 同文本 ✅ 可解码 |
| base | yue_webm | yue | 32780 | 2.689 | yue(1.0) | `The The Future Future Future…` ❌ |
| base | silence | auto | 1083 | 0.542 | en(0.61) | `""` ✅ |
| **small（4000ms）** | yue | auto | 8800 | 0.722 | zh(0.996) | 「各位同學**早晨**,歡迎來到今天的 AI 課堂…」✅ 语义正确（繁体，t2s 后简体） |
| small | yue | yue | 14488 | 1.188 | yue(1.0) | `""` ❌ 空串 |
| small | yue | zh | 5184 | 0.425 | zh(1.0) | 正确文本 ✅ |
| small | zh | auto | 8574 | 0.851 | zh(0.999) | 内容正确，带逗号句号 ✅ |
| small | en | auto | 7915 | 0.662 | en(0.995) | 完整正确，标点正常 ✅ |
| small | mixed | auto | 8763 | 0.777 | zh(0.993) | 「今日我地會講下 **Large Language Model** 嘅應用…**Real-Time Translation**…更輕重感…」✅ 英文术语保留 |
| small | mixed | yue | 49588 | 4.396 | yue(1.0) | `""` ❌ 空串且近 50s |
| small | mixed | zh | 5244 | 0.465 | zh(1.0) | 同 auto ✅ |
| small | yue_wav | auto / zh | 8043 / 6698 | 0.660 / 0.549 | zh | 正确 ✅（WAV 比 mp3 慢约 1.5s，AV 解码/8k→16k 重采样开销） |
| small | yue_wav | yue | 20379 | 1.672 | yue(1.0) | `""` ❌ |
| small | yue_webm | auto / zh | 9092 / 5497 | 0.746 / 0.451 | zh | 正确 ✅ **浏览器 MediaRecorder 的 webm/opus 可被直接解码**（32kbps opus 实测） |
| small | yue_webm | yue | 17465 | 1.432 | yue(1.0) | `""` ❌ |
| small | silence | auto | 3518 | 1.759 | en(0.368) | `""` ✅ |

### 3.5 关键发现：粤语 / 混说行为

1. **Whisper 把粤语检测为 `zh`**（base 0.999 / small 0.99–0.996），并把粤语口语转写成**书面中文**（「各位同學早晨」「歡迎來到今天的課堂」）；粤语用字（嚟/嘅/哋）在 `small` 的识别里多被规范化或漏掉（「欢迎来到」而非「欢迎嚟到」），只有混说句保留「嘅」「同埋」「點樣」等。
2. **`language=yue` 是坑**：`small` / `base` 的 tokenizer 没有粤语 token，强行传 `yue` 时 faster-whisper 仍报 `language=yue(1.0)`，但：
   - `small`：输出**空串**（12s 音频花 14–50s，接近全解码失败）；
   - `base`：输出 448 token 的**英文复读垃圾**（"University University…" / "So So So…"），再花 28–49s。
   - 只有 `large-v3` 系列（含 `large-v3-turbo`）带 `yue` token，本机未评估。
3. **最终处理**（`server/asr.py`）：
   - 请求 `yue` 且模型非 large-v3 → 实际以 `language="zh"` 解码（`_resolve_effective_language` 再把返回 language 标回 `yue`，满足契约「请求 yue 且检测为中文 → 返回 yue」）；
   - `ECHOWAY_ASR_YUE_TOKEN=auto` 默认；仅当模型名含 `large-v3/turbo/large` 才真正传 `yue`；可手动 `=1` 强制（不建议）；
   - 请求 `zh`/`yue` 时注入粤语/普通话提示词（`_initial_prompt_for`），引导简体书面中文与常见课堂词；`auto` 不注入以免干扰语言检测；
   - 中文输出 `opencc t2s` 转简体（`ECHOWAY_ASR_T2S=1` 默认；未装 opencc 自动跳过）：「各位同學」→「各位同学」，而「嚟/嘅/哋」不在 t2s 范围会被保留/由模型自行规范化。
4. **混说**：`auto`/`zh` 下 `small` 能同时保留英文术语（`Large Language Model`、`Real-Time Translation`）和粤语骨架，是三者中唯一可用的；`base` 会把 `large` 听错。混说句经 MyMemory 翻译后英文语义基本正确（见 EVALUATION）。
5. **OpenCC 实测**：安装 `opencc-python-reimplemented 0.1.7` 后服务日志「已启用 opencc t2s」；`base`/`small` 输出的繁体均正确转简体（t2s 不改变「嘅/哋/嚟」这类粤语方言字）。

### 3.6 输入格式与 VAD

- **webm/opus**：用 `imageio-ffmpeg` 把 `lecture_yue.mp3` 转 32kbps Opus/WebM（模拟浏览器 MediaRecorder），faster-whisper 经 PyAV **直接解码成功**，转写文本与 mp3 一致；耗时比 mp3 略高（auto 9.09s vs 8.80s）。wav 16k 同样可用（auto 8.04s）。mp3/wav/webm/m4a/ogg 均走同一解码路径。
- **VAD**：`vad_filter=True` + `min_silence_duration_ms=500, speech_pad_ms=200`；2s 静音输入返回 `text=""`（auto 2.3–3.5s、base 1.08s），避免静音幻觉；对正常语音几乎无损（对比关闭 VAD 的首轮数据，速度接近、文本相同）。可用 `ECHOWAY_ASR_VAD=0` 关闭。
- **空音频**：时长 < ~1.2s 或解码不出语音时返回 `text:""`；损坏/非音频字节 → 400 `invalid_audio`。

### 3.7 引擎收敛（最终默认）

- 模型：`Systran/faster-whisper-small`（HF 缓存名 `faster-whisper-small`）；`ECHOWAY_ASR_MODEL` 可切 `base` 等。
- 推理：`device=cpu`、`compute_type=int8`、`cpu_threads=8`（物理核；基准用自动 16 线程反而更慢/抖动）、`beam_size=5`、`condition_on_previous_text=False`、`vad_filter=True`、`language=auto` 默认。
- 启动预加载：`lifespan` 后台线程加载 ASR + OCR（不阻塞 health）；实测启动后约 **3s** 可访问 `/api/health`，**+6.5s** ASR 就绪（`load_ms≈6530`）；未就绪时 ASR 请求会等待（`ECHOWAY_ASR_WAIT_SEC=240`）。
- 并发：ASR 全程持**全局线程锁**串行（本机 8 核，并发推理只会互相拖慢且 CTranslate2 已用满核）；请求在锁内按顺序完成。TTS 并发无锁（纯网络 IO），同一 `(text,voice,rate)` 有缓存；翻译有内存缓存 + 线程池。
- 内存：`small` int8 常驻约 0.5–0.8 GB；无持久化音频/图片文件。

---

## 4. 机器翻译（MT）

### 4.1 MyMemory（主提供方，默认唯一启用）

- 端点：`https://api.mymemory.translated.net/get?q=...&langpair=zh-CN|en`（粤语→中文统一按 `zh-CN` 发；en→zh 用 `en|zh-CN`）；可选 `MYMEMORY_EMAIL` 走 `de` 参数（默认空，匿名配额）。
- 切块：`split_chunks(text, 450)` 按句号/问号/换行切句并在 450 字节内合并（MyMemory 单次 q 约 500 字节上限），逐块请求后拼回；超长单句再硬切。
- 并发：图片逐行翻译用线程池（`MYMEMORY_WORKERS=3`，最多 4）；`/api/utterance` 的多个 target 并行。
- 缓存：内存 TTLCache（24h，3000 条），key = `(原文, 源, 目标)`；命中 `ms:0, provider:"cache"`；实测命中 4ms。
- 超时/重试：单次 12s，单块失败会重试（最多 2 轮）；全部失败 → `TranslateError`（`/api/translate` 返回 503 `translate_failed`；`/api/utterance`、`/api/image/translate` 按契约在 `translations[lang]` 写入 `{text:null, error}`，不阻塞字幕/OCR，TTS 跳过并带 `tts_error`）。**不会把原文冒充译文**（前端可自行显示原文并标注翻译失败）。

实测延迟（服务内，`_research/smoke.log`）：

| 请求 | 耗时 | 结果 |
|---|---|---|
| en→zh「Good morning everyone…」（48 字符） | 674ms | 大家好，欢迎来到今天的课堂。 |
| zh→en「今天我们要学习如何使用人工智能…」（28 字符） | 972ms | Today, we're going to learn how to use artificial intelligence to help our class… |
| zh→en「茶餐厅 · 是日精选」 | 873ms | **Cha Chaan Teng · Daily Specials** |
| zh→en「菠萝油 $12」 | 860ms | **Pineapple Bun with Butter $12** |
| zh→en「各位同学早晨，欢迎嚟到今日嘅课堂。」（17 字符，首次请求） | **5723ms**（首轮长尾） | Good morning, everyone. Welcome to today's class. |
| 同句（同传链路里，缓存/暖连接） | 916ms / 0ms（命中缓存） | 同上 |
| 缓存命中 | 4ms | provider=cache |
| 整图逐行（菜单 13 行，3 并发） | 6.0–7.5s 总 | 13/13 成功 |
| 整图逐行（告示 6 行，3 并发） | 3.6–6.0s 总 | 6/6 成功 |

**质量样例（真实输出）**：

| 原文 | MyMemory 译文 | 评价 |
|---|---|---|
| 各位同学早晨，欢迎嚟到今日嘅课堂。 | Good morning, everyone. Welcome to today's class. | ✅ 流畅 |
| 各位同学早晨，欢迎来到今天的课堂。…帮大家跨越语言的障碍。 | （同传链路）Good morning, everyone. Welcome to today's AI … | ✅ 语义正确（受 ASR 文本影响会有小差异） |
| 茶餐厅 · 是日精选 | Cha Chaan Teng · Daily Specials | ✅ 港式译法准确 |
| 菠萝油 $12 | Pineapple Bun with Butter $12 | ✅ |
| 丝袜奶茶 $18 | Silk Stocking Milk Tea $18 | ✅ |
| 干炒牛河 $48 | Stir-fried Beef Chow Fun $48 | ✅ |
| 鲜虾云吞面 $42 | 需复测整图输出（smoke 中未逐行打印） | — |
| 今日推介·堂食外卖同价 | Today's Special – Same Price for Dine-In and Takeout | ✅ |
| Hackathon Workshop | 黑客马拉松工作坊 | ✅ |
| Building Multilingual Voice Agents | 构建多语言语音代理 | ✅（直译，可接受） |
| Friday 3:00 PM · Room 301, Academic Building | 周五下午3:00 · 学术楼301室 | ✅ |
| Open to all students. Bring your laptop and your curiosity. | 面向所有学生。请带上您的笔记本电脑和好奇心。 | ✅ |
| HONG KONG CAFE·EST.1987（已是英文） | 原样返回 | ✅ 逐行语言判定跳过同语种 |
| 粤语课堂 ASR 文本（含「嘅/同埋」）→ 英文 | 「…will explore how voice and vision models can help students follow a multilingual class」 | ✅ 语义基本还原 |

**局限**：无 SLA、匿名限速/配额（长文本或高峰期可能 5–7s 甚至失败）；逐行翻译无法利用上下文（菜单菜名会被按短语翻译，但菜单场景恰好稳定）；粤语口语以 `zh-CN` 送译可行，但遇到强粤语用字（「我哋」「点样」）时质量取决于 ASR 的书面化程度。

### 4.2 本地 Marian/OPUS 回退（实验性，默认关闭）

尝试：`Helsinki-NLP/opus-mt-zh-en`（77.9M 参数，pytorch_model.bin 297.6MB，缓存总计 430MB）与 `Helsinki-NLP/opus-mt-en-zh`。使用 transformers 5.20.1 + torch 2.12.1+cpu（`MarianMTModel` / `MarianTokenizer`）。

实测（`_research/local_mt_probe.log`）：

| 项 | 结果 |
|---|---|
| zh→en 加载（含 312MB 下载） | **112.1s**（首次）；模型常驻内存约 0.6–1.0GB |
| 「各位同学早晨，欢迎嚟到今日嘅课堂。」 | 739ms → 「Welcome to today's class in the morning.」⚠️ 生硬 |
| 混说句 | 2990ms → 「Today, we're going to talk about the use of large laguage model…」⚠️ 可读但有拼写/漏译 |
| 「茶餐厅 · 是日精选」 | 「The teahouse. It's a choice.」❌ 语义错误 |
| 「菠萝油 $12」 | 「Pineapple oil. $12.」❌ |
| 「鲜虾云吞面 $42」 | 「Shrimp clouds, 42 bucks.」❌ |
| en→zh | hf-mirror 下载被流控（长时间 0 字节/中断，重试无效），**未完成实测**；本地 en→zh 不可用 |

**决策**：本地 MT **不默认启用**；MyMemory 抖动时宁可返回可读错误/原文 + 错误标注，也不能给评审/演示输出「Pineapple oil」「Shrimp clouds」这类乱译。开启方式（三选一，见 `requirements-local-mt.txt` 与 `server/config.py`）：

```powershell
# 仅使用本机已缓存的 zh→en 模型（不主动下载）；MyMemory 失败时才用它
$env:ECHOWAY_LOCAL_MT = "1"                     # 等价 ECHOWAY_LOCAL_TRANSLATE=auto
# 或允许启动时后台下载缺失模型
$env:ECHOWAY_LOCAL_TRANSLATE = "on"
# 或本地优先（本地→MyMemory）
$env:ECHOWAY_TRANSLATE_PROVIDER = "local"
```

默认值：`ECHOWAY_TRANSLATE_PROVIDER=auto`、`ECHOWAY_LOCAL_TRANSLATE=off` → `provider_order=["mymemory"]`、`health.translate.fallback=null`、`local.enabled=false`，**不加载 torch/transformers、不占 CPU/内存**。`ECHOWAY_LOCAL_MT=1` 时 `provider_order=["mymemory","local"]`、`fallback="local"`、`local.enabled=true`（仅 zh→en 有缓存模型；en→zh 缺失会回退报错并汇总原因）。

### 4.3 失败行为（契约对齐）

| 场景 | `/api/translate` | `/api/utterance` | `/api/image/translate` |
|---|---|---|---|
| MyMemory 失败（超时/配额/网络/空译文） | 503 `translate_failed`，可读 message（含各提供方原因） | `translations[lang]={text:null,error,ms:0}`；ASR 结果与其它 target 正常返回；若朗读需要该译文 → `tts:null` + `tts_error:"翻译失败，无法朗读译文：…"` | 该行 `translations[lang]={text:null,error,ms:0}`，其它行正常；`failed` 计数 +1；TTS 跳过并带 `tts_error`（若主译文为空）；HTTP 仍 200 |
| 同语系（en→en、zh→zh、yue↔zh） | 200，`text=原文, ms=0, provider="passthrough"` | 同左 | 逐行判定：行语言与目标一致或「无字母（如 `$12`）」→ 原样 passthrough |
| 空/超长文本 | 400 `empty_text` / `text_too_long` | — | — |

---

## 5. 语音合成（edge-tts）

- 引擎：`edge-tts 7.4.2`，`Communicate(text, voice, rate).stream()` 在内存收集 MP3 字节（不落盘）；单次超时 20s，失败重试 2 次（指数退避 0.6/1.2s，共最多 3 次尝试；`ECHOWAY_TTS_RETRIES` 可调）。返回 `audio/mpeg`；服务把它存入内存音频缓存并返回 `/api/audio/{id}`，同时 `X-TTS-Ms / X-TTS-Voice / X-TTS-Cached` 响应头给前端计时。
- 音色（7 个，`/api/health.voices` 为准；label 中文名与 `docs/API.md` 一致）：

| 音色 id | 语言 | 角色 | 服务内实测耗时（`/api/tts`） | 字节数（MP3） |
|---|---|---|---|---|
| `zh-HK-HiuGaaiNeural` | yue 粤语 | 晓佳 女声 | 2331ms（17 字） | 32.7 KB |
| `zh-HK-WanLungNeural` | yue 粤语 | 云龙 男声 | 1895ms（17 字）；独立进程冷调用 1096ms | 25.3 KB |
| `zh-CN-XiaoxiaoNeural` | zh 普通话 | 晓晓 女声 | 1935ms（51 字）/1325ms（107 字，图片朗读） | 71.7 / 125.7 KB |
| `zh-CN-YunxiNeural` | zh 普通话 | 云希 男声 | 1129ms（14 字） | 19.7 KB |
| `en-US-AriaNeural` | en | Aria US 女声 | 1485ms（44 字）；独立进程冷调用 1108ms | 22.6 KB |
| `en-US-GuyNeural` | en | Guy US 男声 | 1445ms（158 字，同传英文译文） | 66.8 KB |
| `en-GB-SoniaNeural` | en | Sonia UK 女声 | 未单独测（同端点，预期同量级）；在音色表中可选 | — |

- 耗时区间：**1.1–2.4s** 正常；服务刚启动后首轮偶发 2.6–2.8s；09:16 一次观测到 **6.63s**（网络抖动）；因此文档写 **1.2–6.6s** 是含长尾的保守范围。`/api/tts` 缓存命中 5ms（`X-TTS-Cached: 1`）。
- 缓存：key=`(text, voice, rate)`，TTL 1h、最多 300 条；`/api/utterance` 与 `/api/image/translate` 的 TTS 结果同时进入音频缓存（`/api/audio/{id}`，TTL 20 分钟，≥ 契约 15 分钟）。
- 音色自动纠正：请求音色与朗读语言不符时（如菜单 `my_lang=en` 读英文却传了粤语音色 `zh-HK-WanLungNeural`），服务记录日志并改用朗读语言默认音色（`read_lang` 决定），不报错。
- 默认音色：`yue→zh-HK-HiuGaaiNeural`、`zh→zh-CN-XiaoxiaoNeural`、`en→en-US-AriaNeural`。
- 朗读文本选择（契约）：`/api/utterance` 当 `my_lang` 与 ASR 源语言同语系（如 zh 原文 + `my_lang=yue`、yue 原文 + `my_lang=yue`）读原文；否则读 `my_lang` 对应译文（若该目标不在 `targets` 中会自动补翻）；`my_lang=off` 不合成（`tts:null`）。`/api/image/translate` 按**我的收听语言**朗读（与实时同传、逐行点读一致）：`my_lang=en` 读英文（有英文译文读译文，否则读英文原文）；`my_lang=zh`/`yue` 读中文（有中文译文读译文，否则读中文原文；`yue` 用粤语音色）；某行既无该语言译文、源语又不是该语言时回退主译文；`my_lang=off` 不合成（`tts:null`）；全部行文本按序拼接，截断 300 字。
- 网络断开时 `/api/tts` → 503 `tts_failed`（可读）；`/api/utterance` 不阻塞，返回 `tts:null + tts_error`。

---

## 6. OCR 与图片翻译（RapidOCR）

- 引擎：`RapidOCR()`（rapidocr-onnxruntime 1.4.4，onnxruntime 1.32.0 CPU），模型随 pip 包自带（PP-OCRv4 检测 + 识别），无需下载；PIL 打开内存字节 → RGB numpy 传入，**不落盘**；输出 `[box(4 点), text, score]`。
- 初始化：1047ms（启动时后台预热，health `ocr.ready`）。
- 图像预处理：`OCR_MAX_SIDE=1920` 等比缩放（坐标换算回原图）；`OCR_MERGE_ROWS=1` 把同一视觉行内多个文本框合并（如「菜名」+「$12」），过滤低置信度/空文本；行按 y 排序；保留原始 `box`（4 点，原图像素坐标）供前端画框。
- 实测（`_research/smoke.log` 与 09:14–09:17 预探）：

| 图片 | 尺寸 | OCR 耗时 | 识别行数 | 示例 | 翻译总耗时（3 并发逐行） | TTS | 整请求总耗时 |
|---|---|---|---|---|---|---|---|
| `menu_zh.png` | 1080×1640 | 3.14s（预探 3.67s / 并发时 5.2s） | 13 行（8 菜名+价格合并为 8 行，另有标题/副标/标语/HONG KONG CAFE 等） | 「菠萝油 $12」「丝袜奶茶 $18」「干炒牛河 $48」「鲜虾云吞面 $42」「冻柠茶 $20」「西多士 $28」「叉烧饭 $45」「是日例汤 $15」全中 | 7.52s（预探 6.15s） | Aria 1.39s（300 字截断） | **12.09s**（预探 11.3–14.0s） |
| `menu_zh.png`（`my_lang=off`） | 同上 | 3.1s | 13 行 | 同上 | 3.9–6.0s | — | 约 7–10s |
| `notice_en.png` | 1280×960 | 3.01s（预探 3.23s） | 6 行 | 「Hackathon Workshop」「Building Multilingual Voice Agents」「Friday 3:00 PM · Room 301, Academic Building」「Open to all students. Bring your laptop and your curiosity.」全中 | 6.05s（预探 3.59s） | Xiaoxiao 1.33s | **10.41s**（预探 9.5–10.4s） |
| `notice_en.png`（`my_lang=off`，二次运行命中翻译缓存） | 同上 | 1.59s | 6 行 | 同上 | 3ms（全缓存） | — | **1.61s** |

- OCR 质量：两张图在 1080–1280px 宽、字号 ≥ 约 28px 下稳定识别；菜单标题用书法/粗衬线字体也能识别（「茶餐厅·是日精选」）；英文告示全大写标题 + 混合大小写正文都正确。**若 OCR 差，调整排版/字号/对比度**（`gen_samples.py` 已按此调过：深色字/暖纸底、无花哨纹理干扰）。
- 图片翻译语义：`source` 默认 `auto`（按行判断：中文行→en，英文行→zh）；请求 `source=zh` 时中文菜单逐行译英；`targets` 缺省按 source：`zh→["en"]`、`en→["zh"]`、`mixed→["en","zh"]`；`my_lang` 决定字幕主语言与朗读：中文菜单 + `my_lang=yue` → 英文字幕 + 英文 TTS 音色（用户是粤语使用者，看/听英文）；`my_lang=zh` → 中文原文 + 中文音色（原样）；`my_lang=en` → 英文译文 + 英文音色。
- 非图片字节 → 400 `invalid_image`；>12MB → 413 `image_too_large`；空图/无文字 → 200 但 `lines:[]`（可读提示由前端展示）。坐标 `box` 为原图像素坐标（4 点：左上、右上、右下、左下）。
- 失败隔离：单行翻译失败不影响其它行；TTS 失败不影响 OCR/翻译结果（`tts:null + tts_error`）。

---

## 7. 端到端延迟与「≤3.5s」目标

产品愿景里「单句端到端 ≤3.5s」需要流式 ASR + 低延迟 MT + 流式 TTS 并行；v1 是**整段批处理**：

```
录音(2–5s 或静音断句) → 上传 webm → ASR(3.4–9s) → MT(0.7–5.7s) → TTS(1.2–2.4s，偶发 6.6s) → 播放
```

| 环节 | 实测 | 说明 |
|---|---|---|
| ASR（small，10–12s 音频） | 3.4–8.8s（RTF 0.28–0.85） | 显式 `en` 最快 3.4s；`auto` 多 2s；粤语/混说 5.4–8.8s |
| MT（MyMemory） | 0.7–5.7s | 通常 0.8–1.1s；首轮长句 5.7s；批量逐行 3.6–7.5s 总 |
| TTS（edge-tts） | 1.2–2.4s（长尾 6.6s） | 缓存命中 5ms |
| **后端单请求 `/api/utterance`** | **5.6–8.4s**（正常） | 粤→英 7.7s、英→zh 8.4s、粤→yue 7.3s、zh→off 5.6s |
| 同上（CPU 被其它任务抢占/冷启动） | 11.2–18.1s | 09:17 与下载并发时观测：mixed auto ASR 11.4s + MT 5.4s + TTS 1.4s = 18.1s |
| 拍照翻译整请求（含 TTS） | 9.5–14.0s | 正常 10.4–12.1s；OCR+翻译（off）1.6–10s |
| 前端「点示例 → 字幕出现」（12-27 起：字幕先行、朗读后置） | 冷 **7.3–11.0s**（均 8.9s；剔除首请求启动排队 8.3s）、热 3.4–6.6s（均 5.0s） | 固定 4 样本（`tools/latency_breakdown.py --mode deferred`）；字幕 = ASR + 翻译 + 渲染/上传；朗读不再占用字幕等待，详见 `EVALUATION.md §12.8` |
| 前端「点示例 → 语音就绪」（12-27 后置口径） | 冷 11.4–14.6s（均 12.4s）、热 5.0–5.1s | 与旧同步口径（字幕=语音同一刻）对照：12-27 同服务复测 inline 冷 9.0–16.0s 均 12.51s、热 4.7–5.8s 均 5.00s |
| 前端「点示例 → 字幕出现」（旧同步口径，12-16 原链路） | 约 **10–19s/句** | = 录音/上传窗口 + 后端单请求（含 TTS）+ 前端渲染/播放缓冲；现已改口径，保留作历史对照 |

**未达 ≤3.5s 的原因（诚实归因）**：

1. **整段批处理，没有流式 ASR**：Whisper 必须等整句（当前按 10–12s 示例整段）解码完才返回；`small` int8 在 8 核 CPU 上 RTF 0.43–0.85，光 ASR 就超过 3.5s。Whisper 自带的 streaming 需要分段 + 交叉解码，本机 CPU 上会进一步放大总耗时。
2. **远程翻译往返**：MyMemory 单次 0.7–1.1s 属正常，长句 5.7s，无本地低延迟 NMT（本地 Marian 质量不达标且加载重）；无法并行于 ASR（要等文本）。
3. **远程 TTS 往返**：edge-tts 单次 2.4–4.2s（12-27 基准）；**12-27 起 TTS 后置，不再阻塞字幕**，但「有声」时刻仍比字幕晚 2.4–4.2s。
4. **硬件**：无 GPU；`base` 虽快 2–3 倍，但粤语/混说质量不可接受。

**已做/可做的缓解**：**12-27 起字幕先行、朗读后置**（前端以 `my_lang=off` 调 `/api/utterance` 先拿 ASR+翻译，字幕立即上屏；随后按 `readPlan(cap, myLang)` 单独 `POST /api/tts` 后置合成并播放；字幕关键路径固定省一个 TTS 段 2.4–4.2s，同服务 12-27 实测冷均 12.5→8.9s）；音频/TTS/翻译三级内存缓存（重播/重复示例 4ms–0.4s）；`/api/asr`、`/api/translate`、`/api/tts` 拆开供前端流水线；`base` 轻量模式可选。**后续路线**（未实现）：VAD 流式分段（每 1.5–2s 出增量字幕）、小模型 + 热词/上下文缓存、本地量化 NMT 或低延迟翻译服务、TTS 边生成边播放、GPU/Apple Silicon 部署。

---

## 8. 最终默认配置

| 配置项 | 默认值 | 环境变量 |
|---|---|---|
| 监听 | `127.0.0.1:8000` | `HOST` / `PORT` |
| ASR 模型/设备/精度/线程 | `small` / `cpu` / `int8` / `8` | `ECHOWAY_ASR_MODEL` / `_DEVICE` / `_COMPUTE` / `_CPU_THREADS` |
| ASR beam / VAD / t2s / yue token | `5` / `True` / `True` / `auto`（非 large → 映射 zh） | `ECHOWAY_ASR_BEAM_SIZE` / `_VAD` / `_T2S` / `_YUE_TOKEN` |
| 翻译提供方顺序 | `["mymemory"]`（本地回退关） | `ECHOWAY_TRANSLATE_PROVIDER=auto|mymemory|local`、`ECHOWAY_LOCAL_MT=1` / `ECHOWAY_LOCAL_TRANSLATE=auto|on` |
| MyMemory | 12s 超时、3 并发、匿名（可选 `MYMEMORY_EMAIL`） | `ECHOWAY_MYMEMORY_TIMEOUT_SEC` / `_WORKERS` / `MYMEMORY_EMAIL` |
| TTS | edge-tts，单次 20s 超时、3 次尝试（失败重试 2 次，指数退避）；默认音色见 §5 | `ECHOWAY_TTS_TIMEOUT_SEC` / `_RETRIES` |
| OCR | RapidOCR onnxruntime；最长边 1920；行合并开 | `ECHOWAY_OCR_MAX_SIDE` / `ECHOWAY_OCR_MERGE_ROWS` |
| 缓存 | 音频 20min/400 条；TTS 1h/300 条；翻译 24h/3000 条 | `ECHOWAY_AUDIO_TTL_SEC` / `_AUDIO_CACHE_MAX` / `_TTS_CACHE_*` / `_TRANSLATE_CACHE_*` |
| HF 镜像 | 自动探测：huggingface.co 不通 → `HF_ENDPOINT=https://hf-mirror.com` | `HF_ENDPOINT` |
| 日志级别 | INFO | `ECHOWAY_LOG_LEVEL` |

启动流程（`python app.py`）：加载 `server.app` → uvicorn 起服务（约 3s）→ 后台线程加载 Whisper（约 +6.5s）与 RapidOCR（约 +1s）；`/api/health` 在模型就绪前返回 `ready:false`，就绪后 `ready:true` 及 `load_ms`。**不依赖 `_research/`**；`web/` 缺失时 `/` 返回可读提示而非崩溃；`samples/` 缺失只影响示例静态访问。

---

## 9. 已知限制

1. **准确率**：`small` 对粤语口语转写为书面中文时偶尔丢方言语气（「嚟到」→「来到」）、个别词听错（混说句「更轻松」→「更轻重感」）；`base` 明显更差，仅作轻量实验。无粤语专用 `yue` token（large-v3 未评估）。
2. **延迟**：见 §7；旧同步口径单句 10–19s（12-27 复测冷 9.0–16.0s、热 3.4–6.1s）；12-27 起字幕先行（冷均 8.9s、热 5.0s；语音就绪冷均 12.4s），**均未达 ≤3.5s**，ASR 是字幕上屏的主要耗时（冷占 46–67%、热约 99.7%，`EVALUATION.md §12.8`）。
3. **翻译依赖 MyMemory**：无 SLA；断网/限流时 `/api/translate` 503、同传/图片翻译降级为「原文 + 错误」。本地 Marian 默认关闭且质量低、仅 zh→en 有缓存；en→zh 未下载成功。
4. **TTS 依赖 edge-tts 端点**：断网不可用；音色固定 7 个；`edge-tts` 为逆向 Edge 朗读接口，上游变动可能失效。
5. **OCR**：手写体、花哨排版、低对比/小字号、旋转/透视严重的照片未验证；当前示例图是「干净可 OCR」的样张；OCR 耗时 3–5s 对 1080p 级图片，超大图会先缩放。
6. **并发**：ASR 串行锁；多人同时请求会排队；翻译/TTS 并发受外部服务限制；单进程内存缓存，重启即清空；不支持多 worker（每 worker 会重复加载模型）。
7. **输入约束**：音频 ≤25MB、图片 ≤12MB、文本 ≤1000 字符、建议音频 ≤30s（单次分段）；超长音频未自动切段。
8. **浏览器兼容**：MediaRecorder webm/opus 已实测可解码（32kbps）；Safari 的 mp4/aac 走 PyAV 理论可用，未在真机 Safari 验证。
9. **未评估项**：`medium` / `large-v3-turbo` / `tiny`；GPU 推理；本地 en→zh；真机 iOS/Android；长音频分段。

---

## 10. 复现方法

```powershell
# 1) 安装依赖（首次约 2–4 分钟；small 模型首次启动需联网下载 ~464MB，走 hf-mirror 约 2–3 分钟）
python -m pip install -r requirements.txt
# 可选：本地 MT 实验（默认关闭，不装也能跑）
# python -m pip install -r requirements-local-mt.txt

# 2) 启动（默认 127.0.0.1:8000；PORT 可覆盖）
python app.py

# 3) 自动化冒烟（48 项；需服务已启动）
python server/smoke_test.py
# 4) 重新生成素材（需联网调用 edge-tts；图片始终重绘）
python samples/gen_samples.py --force
# 5) 12-27 可复现延迟基准（固定 4 样本；先启动服务并等 /api/health 的 asr.ready=true）
python tools/latency_breakdown.py --mode inline   --out latency_inline.json
python tools/latency_breakdown.py --mode deferred --out latency_deferred.json
```

历史研究基准脚本（在 `_research/`，不入库）：`python _research/bench_asr.py --models base,small --vad 1`；`python _research/local_mt_probe.py`；`python _research/tts_probe.py`。**12-27 起固定 4 样本延迟基准已入库**：`tools/latency_breakdown.py`，原始 JSON 在 `docs/benchmark/`。历史原始输出：`_research/bench_asr_base.json`、`_research/bench_asr_small_vad.json`、`_research/smoke.log`、`_research/local_mt_probe.log`、`_research/server_run.log`。

> 说明：`_research/` 是本地研究草稿/日志目录（`.gitignore`），不随仓库提交；本文与 `docs/EVALUATION.md` 是入库版本，数字一致。
