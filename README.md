# 一路同声 · EchoWay

> **课堂实时字幕与双语笔记 · 粤 / 普 / 英**（Python FastAPI + 原生 JS，本地单机运行；拍照翻译为实验功能）  
> NexusHK 2027 · 赛道四 Voice & Multimodal（语音与多模态）· 队伍「一路」

首发场景是**课堂**：粤语、普通话、英语常常在同一节课里切换，内地来港同学听不懂粤语授课，国际交换生跟不上中英夹杂，听障同学没有实时字幕。付费方定位为培训机构/课程主办方（待试点验证），无障碍显示是基础要求，拍照翻译降为实验功能。

**一路同声 EchoWay** 把"听、看、说"合成一个闭环：现场说出的话，**本机**识别后变成另一种语言的双语字幕，并用粤语 / 普通话 / English 神经语音读给你听；看不懂的菜单、告示、幻灯片，拍下来，**本机** OCR 后逐行翻译并朗读。它为大屏投屏与读屏软件而设计，也把每阶段的真实延迟显示在界面上。

> **v0.2 课堂版收口**：首屏聚焦语言选择、开始聆听与字幕区，朗读设置与延迟详情折叠，并新增课堂笔记 / 常用句 / 设置页；示例数据与程序分离，发布版默认不带示例（验收/演示时设 `ECHOWAY_EXAMPLES=1`）；默认只允许同源请求与显式白名单，提供可选访问令牌 `ECHOWAY_ACCESS_TOKEN`（局域网/机构部署必须设置）与每客户端限流；ASR 默认保持已验证的 `beam=5`（`ECHOWAY_ASR_BEAM_SIZE` 可调）。商用验收底线与已知限制见 `docs/COMMERCIAL.md`。真实用户试点尚未进行，未过延迟与试点底线前只称试点版。

> 不是"上传整段录音等云端返回"：语音识别在本机完成（音频不离开设备），识别后翻译、字幕先上屏，朗读随后合成、不阻塞字幕；拍照翻译走同一套翻译与朗读管线。

## 演示

| 材料 | 内容 | 链接 |
|---|---|---|
| 🎬 1 分钟核心功能（CP2） | 标题 → 粤语课堂 → 英文演讲 → 课堂大屏 → 菜单拍照翻译 → 结尾；1 分 01 秒 | [echoway-demo-60s.mp4](docs/demo/echoway-demo-60s.mp4) · 直链 `https://raw.githubusercontent.com/yeii-jia/YL/main/docs/demo/echoway-demo-60s.mp4` |
| 🎬 2–3 分钟完整流程（CP3） | 12 个场景，含自动聆听、切换收听语言、英/混说、大屏、无障碍、菜单/告示拍照翻译、架构与结尾；2 分 53 秒 | [echoway-walkthrough.mp4](docs/demo/echoway-walkthrough.mp4) · 直链 `https://raw.githubusercontent.com/yeii-jia/YL/main/docs/demo/echoway-walkthrough.mp4` |
| 📝 旁白字幕 | 两版视频的 `.srt` 字幕与旁白时间轴 | [60s.srt](docs/demo/echoway-demo-60s.srt) · [walkthrough.srt](docs/demo/echoway-walkthrough.srt) |
| 🖼️ 界面截图 | 9 张 E2E 实拍 + 3 张降级探针截图 + 录屏关键帧 | [docs/screenshots/](docs/screenshots/) · [docs/screenshots/demo/](docs/screenshots/demo/) |
| 📜 录制脚本 | 每场景画面/旁白/操作与录制方法 | [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) |
| 🏷️ GitHub Release | `v1.0.0` 发布说明与附件 | `https://github.com/yeii-jia/YL/releases/tag/v1.0.0` |
| 🌐 在线展示页（静态） | 两版视频可内嵌播放 + 实测摘要 + 如实说明（非在线 Demo）；若 Pages 访问不稳定，可在仓库根目录 `python -m http.server 8080 -d docs` 后打开 `http://127.0.0.1:8080/` 看同一页面 | `https://yeii-jia.github.io/YL/` |

视频由 `tools/record_demo.py` 自动录制：Playwright 驱动真实 Chrome 打开真实服务，输入为**真实示例音频**（1 分钟版点示例按钮；完整版用 Chrome 假麦克风注入 `samples/wav/lecture_yue.wav` 模拟现场讲话），旁白为 edge-tts 神经语音，烧录中文字幕。所有识别、翻译、朗读、OCR 都是真实调用，无写死结果；视频中显示的耗时均来自当次请求。

> 本项目是**本地单机应用**（`python app.py` 后浏览器打开 `http://127.0.0.1:8000`），未部署公网在线 Demo；评审可通过视频看到真实运行，也可以按下方"快速开始"一条命令在本机复跑。`docs/E2E_REPORT.md`、`docs/EVALUATION.md` 与 `tools/` 脚本给出可复现的验证证据。

## 核心功能

| 功能 | 说明 |
|---|---|
| 🎙️ 实时同传 | 麦克风连续聆听（静音约 0.9s 自动断句，单段最长 7s）/ 按住说话 / 上传音频 / 一键示例；本机 Whisper 识别后出双语字幕 |
| 🌐 双语字幕 | 每句显示原文 + 译文（中文 ↔ English），标注识别语言与来源（麦克风/示例/上传），显示 ASR / 翻译 / 字幕上屏 / TTS / 端到端耗时（来自实测）；**字幕在识别+翻译完成时立即上屏，朗读随后合成、不阻塞字幕** |
| 🔊 神经朗读 | 按"我的收听语言"（粤语 / 普通话 / English）与所选音色朗读；可调语速；每句可重播；首次点击后浏览器才允许自动播放；**朗读后置合成**（字幕先到、声音后到；失败只标「TTS 不可用」） |
| 🖼️ 拍照翻译 | 上传/拖入/拍摄菜单、告示、幻灯片 → 本机 RapidOCR（PP-OCR 模型）逐行识别 → 逐行翻译并覆盖在图上 → 按收听语言朗读（"朗读全部"） |
| 📺 课堂大屏 | 一键全屏大字幕投屏，双行对照，自动跟随最新一句；`Esc` 或按钮退出 |
| ♿ 无障碍 | 字幕字号 ±（90%–140%，大屏 86%–128%）、高对比模式、`aria-live` 读屏播报、`role=log` 字幕流、空格键说话、Tab 焦点可见、全部语音配文字、移动端 390×844 无横向溢出 |
| 📝 课堂笔记 | 一键导出双语笔记（`echoway-captions.txt`，Markdown 文本含时间戳）；会话历史存 `localStorage`，刷新可回看 |
| ⏱️ 延迟仪表 | 每句显示 ASR / 翻译 / **字幕上屏** / TTS / 端到端真实耗时（命中缓存时标"缓存"）；字幕上屏与语音就绪分列，不隐藏等待 |
| 🔒 隐私优先 | 音频与图片只在本机识别、不落盘、不离开设备；仅待翻译文本发往 AI 翻译服务（接入赛事官方 OpenDev 大模型；未配置 Key 时回退 MyMemory）、待朗读文本发往 edge-tts；无需自备 Key、无数据库；服务端仅内存缓存音频（默认 10 分钟） |
| 🧯 降级与容错 | 翻译失败仍显示原文并标注可重试；TTS 失败不阻塞字幕；后端离线时页面给出中文提示与重试；所有错误有可读中文信息 |

## 快速开始

> 环境：Windows 10/11（主要验证环境）、macOS / Linux，**Python 3.10–3.12（推荐 3.12；3.13 当前没有 `rapidocr-onnxruntime` 兼容 wheel）**，可联网。  
> 首次运行会从 `hf-mirror.com` 镜像下载 Whisper `small` 模型（约 460MB，本机实测约 17 分钟、0.3–0.8MB/s，视网络；缓存命中后加载约 6–15 秒）与 Python 依赖。

**一键启动（推荐，Windows）**：仓库根目录双击 `start.bat`，或 PowerShell 运行 `.\start.ps1` —— 自动检测 Python 3.10–3.12、首次创建 `.venv` 并安装依赖（已装过则跳过）、启动服务、后台探测 `/api/health` 后自动打开浏览器。参数：`-Port 8010` 换端口、`-NoVenv` 用当前 Python、`-Reinstall` 强制重装依赖、`-NoBrowser` 不自动开浏览器。macOS / Linux 用 `bash start.sh`（支持 `--port/--no-venv/--reinstall/--no-browser`；**仅代码审查，未在 macOS/Linux 实机运行**）。

手动步骤（任选）：

```powershell
# 1) 进入仓库并（推荐）建虚拟环境
cd YL
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # macOS/Linux: source .venv/bin/activate

# 2) 安装依赖
pip install -r requirements.txt

# 3) 启动（有模型缓存时约 10–20 秒加载；首次需先下载约 460MB 模型，见上；随后常驻）
python app.py
```

> 发布版默认不带示例按钮（`ECHOWAY_EXAMPLES=0`）。本地演示或跑既有演示脚本前，请先设置 `ECHOWAY_EXAMPLES=1`（PowerShell：`$env:ECHOWAY_EXAMPLES='1'; python app.py`；macOS / Linux：`ECHOWAY_EXAMPLES=1 python app.py`），或把它写进本机 `.env`。

浏览器打开 **http://127.0.0.1:8000** 。  
`app.py` 一个入口同时提供 API 与前端静态页（`web/` 缺失时会显示占位页，可只当 API 用）。健康检查：`GET http://127.0.0.1:8000/api/health`。

### 可配置环境变量（常用）

| 变量 | 默认 | 说明 |
|---|---|---|
| `PORT` | `8000` | 服务端口（`HOST` 默认 `127.0.0.1`） |
| `ECHOWAY_ACCESS_TOKEN` | 空 | 可选访问令牌：设置后除 `/api/health` 外的 API 必须在页面顶部输入令牌，或由脚本带 `X-EchoWay-Token` / `Authorization: Bearer …`；令牌只存浏览器 `sessionStorage` |
| `ECHOWAY_ALLOWED_ORIGINS` | 空 | 额外允许的跨站来源（逗号分隔）；同源默认允许，不配置时不开放任何跨站来源。兼容旧名 `ECHOWAY_CORS_ORIGINS`，两者合并解析 |
| `ECHOWAY_RATE_LIMIT_PER_MIN` / `ECHOWAY_RATE_LIMIT_BURST` | `180` / `60` | 每客户端每分钟 / 短时突发请求上限；设为 `0` 关闭限流（不推荐） |
| `ECHOWAY_EXAMPLES` | `0` | 示例包开关：`1` 时才挂载 `/samples` 并让 `/api/examples` 返回粤/普/英/混说音频与菜单/告示图片 |
| `ECHOWAY_ASR_MODEL` | `small` | `base`（更快、质量差）/ `small` / `medium`；模型缓存在 `~/.cache/huggingface`，**仓库内不含权重** |
| `ECHOWAY_ASR_DEVICE` / `ECHOWAY_ASR_COMPUTE` | `cpu` / `int8` | 有 GPU 时可改 `cuda` / `float16`（未做基准） |
| `ECHOWAY_LOCAL_MT=1` | 关 | 启用本地 Marian 翻译回退（仅 `zh→en` 有本机缓存模型；另需 `pip install -r requirements-local-mt.txt`，**默认关闭**，见 `docs/EVALUATION.md §4.3`） |
| `ECHOWAY_AI_API_KEY` | 空 | 可选：AI API Key（OpenAI 兼容，正式部署填自己的；旧名 `ECHOWAY_OPENDEV_API_KEY` 兼容）；**设置后翻译优先走 AI、失败回退 MyMemory，朗读优先走 AI 合成、失败回退 edge-tts**。只放服务端环境变量或 `.env`（已 gitignore），**不要写进前端或提交到仓库**；示例见 `.env.example` |
| `ECHOWAY_AI_MODEL` / `ECHOWAY_AI_BASE_URL` / `ECHOWAY_AI_TTS_MODEL` | `deepseek-v4-flash` / `https://api.openai-next.com/v1` / `tts-1` | OpenAI 兼容端点、翻译模型与朗读模型；缺省保持已验证的 `deepseek-v4-flash`，换模型只改环境变量（旧名 `ECHOWAY_OPENDEV_*` 兼容） |
| `ECHOWAY_AUDIO_TTL_SEC` / `ECHOWAY_TTS_CACHE_TTL_SEC` | `600` / `600` | 音频与 TTS 内存缓存 TTL（秒），默认 10 分钟到期清理，不落盘 |
| `ECHOWAY_TRANSLATE_PROVIDER` | `auto` | `auto`（有 AI Key → AI 主、`mymemory` 回退；无 Key → `mymemory`）/ `ai`（同 `opendev`）/ `mymemory` / `local` |
| `HF_ENDPOINT` | 自动 | Hugging Face 镜像；不设置时启动脚本探测 `huggingface.co` 不可达则用 `https://hf-mirror.com` |

### 体验路径（约 2 分钟）

> 以下示例按钮需要以 `ECHOWAY_EXAMPLES=1` 启动；未开启时可跳过第 2、5 步的示例入口，直接使用麦克风 / 上传图片。

1. 打开首页，等右上角状态变为 **「本地引擎 · 就绪」**（`GET /api/health` 秒回、模型后台加载；首次无缓存时先显示 **「本地引擎 · 模型加载中…」** 并提示正在下载约 460MB，就绪后自动变为「就绪」；加载期间「拍照翻译」可用，语音同传会提示稍候）。
2. 点左侧 **「示例：粤语课堂」**（或 **「English lecture」/「中英混说」**），数秒后出现双语字幕与耗时；也可直接点麦克风开始说话（首次会请求麦克风权限）。
3. 切 **「我的收听语言」** 为 粤语 / 普通话 / English，点字幕上的重播按钮听对应音色。
4. 点右上角 **「课堂大屏」** 投屏；`Esc` 退出。
5. 切到 **「拍照翻译」**，点"中文菜单示例 / 英文告示示例"或上传图片，看 OCR 框、逐行译文与"朗读全部"。
6. 回首页调字号/高对比，点 **「导出笔记」** 下载 `echoway-captions.txt`。

### 五分钟复验（评审/队友）

```powershell
# 终端 1：启动服务（保持运行；要跑旧版示例 / 录屏脚本时先设 $env:ECHOWAY_EXAMPLES='1'）
python app.py

# 终端 2：当前 CI 同款轻量验证（已在本轮实际执行）
python -m unittest discover -s tests -p "test_*.py"   # 单元测试 52 项（无需服务，约 1s）
node tests/test_web_utils.mjs                          # 前端工具函数 10 项（Node 18+，无需服务与浏览器）
python tools/link_audit.py                             # 文档站内链接审计（当前 25 文件 154 链接，0 断链）

# v0.2 新验收（需要完整模型 / OCR / Playwright 环境；本机尚未完整复跑）
python tests/testset/run_testset.py --base http://127.0.0.1:8000  # 34 例 API 测试集
python tests/testset/run_ui.py --base http://127.0.0.1:8000       # 27 例新 UI 流程
python server/smoke_test.py        # 后端 48 项冒烟（旧版基线脚本，需完整依赖）

# 以下脚本针对 pre-v0.2 旧 UI，尚未迁移到 v0.2 的新页面（例如示例 data-testid、导出菜单已变化）；
# 在更新选择器 / 重录之前，不要把它们的旧报告当作当前版本的验收结果。
# python tools/ui_e2e.py
# python tools/a11y_audit.py
# python tools/state_probes.py
# python tools/record_demo.py --profile short
# python tools/record_demo.py --profile walkthrough
```

> 新测试集说明见 [`tests/testset/README.md`](tests/testset/README.md)。新测试集不依赖示例按钮（`run_ui.py` 用上传文件），基础实例可按默认 `ECHOWAY_EXAMPLES=0` 启动；只有旧版脚本 / 录屏需要示例按钮，才先设 `ECHOWAY_EXAMPLES=1` 并重启服务。
>
> 历史录屏 / 旧 E2E 的录屏前置：`python -m playwright install chromium ffmpeg`（或已有本机 Chrome；脚本使用 `channel="chrome"`）。
>
> CI：每次 push 自动运行单元测试、前端自测与链接审计（[`.github/workflows/ci.yml`](.github/workflows/ci.yml)）。没有 Node 或未装 Playwright 时，跳过对应行即可。

## 实测性能与取舍（如实记录）

硬件：AMD Ryzen 7 7735H（8 核 16 线程，无独显）、15.2 GB 内存、Windows 11、Python 3.12.10；模型：Whisper `small` int8 CPU、RapidOCR（PP-OCR ONNX，CPU）、**赛事官方 OpenDev 大模型 `deepseek-v4-flash`（OpenAI 兼容端点，可回退 MyMemory）**、edge-tts。完整分项数据、随机样本、长尾/并发与失败路径见 [`docs/EVALUATION.md`](docs/EVALUATION.md)（含 `§12` 官方模型接入实测）与 [`docs/FEASIBILITY.md`](docs/FEASIBILITY.md)。

| 环节 | 实测（本机） | 说明 |
|---|---|---|
| ASR（Whisper small, CPU int8） | 约 **5.3–8.8s** / 10–12s 音频；12-27 固定 4 样本 **3.2–6.9s**；RTF **0.28–0.85** | `base` 快 2–3 倍但粤语/混说质量明显下降，故默认 `small`；**12-27 基线中占字幕上屏 46–67%（冷）/ 约 99.7%（热）** |
| 翻译（官方 OpenDev `deepseek-v4-flash`，带内存缓存） | 单句 **2.5–4.0s**（12-27 基准 2.8–3.9s、长尾 7.9s）；整图一次性批量（6–13 行）**3.3–3.8s**；缓存命中 **3–26ms** | 粤语/混说/菜单术语质量明显优于 MyMemory；失败自动回退 MyMemory（0.7–1.1s 常态、长尾 5.7s）；本地 NMT 默认关闭 |
| TTS（edge-tts，7 个音色） | **1.2–2.4s** 常态；12-27 后置基准 **2.6–4.2s**；长尾 **6.6s**；缓存命中 **4–5ms** | **12-27 起移出字幕关键路径**：字幕上屏后才合成与播放，失败不影响字幕（见 `EVALUATION.md §12.8`） |
| OCR（RapidOCR） | 菜单 1080×1640 **1.5–3.1s**；告示 1280×960 **1.6–3.0s** | 干净样张，13 行 / 6 行全置信度识别 |
| **字幕上屏**（开口/点示例 → 字幕出现；12-27 两阶段） | 固定 4 样本：冷 **8.9s**（7.3–11.0s；首个请求启动排队剔除后 8.3s）；热缓存 **5.0s** | = ASR + 翻译，**不含 TTS**；旧同步链路（12-27 复测）冷 12.5s（9.0–16.0s）、热 5.0s |
| **语音就绪**（字幕出现 → 朗读可播；12-27 两阶段） | 冷 **12.4s**（11.4–14.6s）；热缓存 **5.0s** | = 字幕上屏 + 后置 TTS（冷 2.4–4.2s）；旧链路与字幕同在 12.5s |
| 后端单请求 `/api/utterance`（旧同步口径） | 冷（12-27 复测）**9.0–16.0s**（均 12.5s）；热 **3.4–6.1s**（均 5.0s，仅 ASR 段） | 12-25 及以前口径：含 ASR+翻译+TTS；12-27 起前端改用 `my_lang=off` 分段 |
| 后端单请求 `/api/image/translate` | 冷（12-20 实测）**8.4–9.2s**（OCR 2.6–3.1s + 批量翻译 3.3–3.8s + TTS 2.2–2.4s）；热缓存 **1.4s**；旧 MyMemory 链路 9.5–14.0s | 菜单 13 行、告示 6 行；OpenDev 把 13 次串行翻译合并为 1 次批量请求 |
| 用户视角端到端（开口/点示例 → 字幕+语音） | 冷 **11.4–14.6s**（字幕 8.9s + 后置 TTS 3.5s）；热缓存 **5.0s**；旧同步链路冷 12.5s / 热 5.0s（12-27 复测）；旧 MyMemory E2E 记录 11.9s / 7.7s（12-16） | 含前端静音断句（约 1.2–1.5s）与渲染/播放缓冲；见 E2E_REPORT 与 `EVALUATION.md §12.8` |

**关于"单句端到端 ≤3.5s"的目标**：当前实现**未达到**，我们如实标「未达」。原因：① Whisper 整段批处理，10–12s 音频在 8 核 CPU 上单项就要 3.2–8.8s，流式增量解码未实现——**12-27 基准里 ASR 占字幕上屏的 46–67%（冷）、热缓存时约 99.7%，是绝对瓶颈**；② 翻译串行在 ASR 之后（官方 OpenDev 2.5–4.0s/句；回退 MyMemory 0.8–1.1s、长尾 5.7s）；③ 无 GPU，`base` 速度换质量不可接受。12-27 已做的结构改动：**把朗读从字幕关键路径移出**（前端先以 `my_lang=off` 拿字幕，再单独 `POST /api/tts` 后置朗读），字幕上屏从「ASR+翻译+TTS」降为「ASR+翻译」，固定省掉一个 TTS 段（冷 2.4–4.2s）；同一服务、同一 4 样本对比：字幕上屏冷均 12.5s → **8.9s**（热均 5.0s → 5.0s），语音就绪 12.5s → 12.4s（基本不变）。另外 12-20 接入赛事官方 OpenDev 大模型已把图片冷启动从 12–14s 降到 8.4–9.2s（13 次串行→1 次批量）。完整原始数据、脚本、冷/热口径与逐例差异见 `docs/EVALUATION.md §12.8` 与 `docs/benchmark/`；下一步是流式 ASR / GPU / 并行翻译，而不是把目标写成已达。

## 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 语音识别 ASR | [faster-whisper](https://github.com/SYSTRAN/faster-whisper)（CTranslate2，Whisper `small`，int8） | 本机 CPU 推理；粤/普/英语音转写（粤/普输出中文；**不支持强制 `yue` 标签**，见 `EVALUATION.md §3.3`）；VAD + 静音断句 |
| AI 翻译 MT | **赛事官方 OpenDev 大模型**（`deepseek-v4-flash`，OpenAI 兼容 `https://api.openai-next.com/v1`）为主 + [MyMemory](https://mymemory.translated.net/) 回退 + 可选本地 Marian/OPUS 回退（默认关） | 内存缓存 + 分句 + 整图批量 + 降级链；不把原文冒充译文；官方 Key 只走服务端环境变量 |
| 语音合成 TTS | [edge-tts](https://github.com/rany2/edge-tts)（微软 Edge Neural TTS） | 7 个音色：粤 `zh-HK-HiuGaai/WanLung`、普 `zh-CN-Xiaoxiao/Yunxi`、英 `en-US-Aria/Guy`、`en-GB-Sonia`；语速可调 |
| 图像 OCR | [RapidOCR](https://github.com/RapidAI/RapidOCR)（PP-OCR ONNX 模型） | 本机中英文检测 + 识别，输出框坐标；逐行合并 |
| 后端 | Python 3.12 · FastAPI · Uvicorn | 单进程、零数据库；内存音频/翻译/TTS 缓存 |
| 前端 | 原生 HTML / CSS / ES Modules，无构建步骤、无 CDN 依赖 | 单页应用；离屏 Canvas 画框；无框架 |
| 测试与录制 | Playwright（Chromium，本机 Chrome）、Python 冒烟脚本、`unittest` 单元测试 + Node 自测 + GitHub Actions CI | `tests/`、`tools/`、`server/smoke_test.py`、`.github/workflows/ci.yml` |

## 架构与数据流

```
麦克风/示例/上传音频 ──► /api/utterance ──► 本机 Whisper ASR（VAD 断句）
                                                 │ 原文（中文或英文）
                                                 ▼
                                  AI 翻译（OpenDev 大模型；回退 MyMemory；缓存）
                                                 │ 译文
                                                 ▼
                          edge-tts 朗读（按收听语言）──► /api/audio/{id}
                                                 │
                                                 ▼
                         前端字幕卡 / 课堂大屏 / 导出笔记 / localStorage

图片 ──► /api/image/translate ──► 本机 RapidOCR ──► 整图批量翻译（OpenDev 1 次请求；回退逐行）──► 逐行 TTS
```

契约见 [`docs/API.md`](docs/API.md)：`GET /api/health`、`POST /api/asr`、`POST /api/translate`、`POST /api/tts`、`POST /api/utterance`、`POST /api/image/translate`、`GET /api/audio/{id}`（另有 `DELETE /api/audio/{id}`）。所有错误统一返回 `{"error":{"code","message"}}` 中文可读信息。

## 隐私与数据流（明确边界）

| 数据 | 是否离开本机 | 存储 |
|---|---|---|
| 麦克风/上传音频 | **不**（ASR 本机推理；音频不发送到任何云端） | 仅服务端内存缓存（默认 ≤10 分钟，供重播/流式取回），不落盘；不上传存储 |
| 图片 | **不**（OCR 本机推理；原图不发送到云端） | 不落盘；页面内存预览；刷新即清 |
| 待翻译文本（ASR 原文或 OCR 行文本） | **是** → AI 翻译服务（OpenDev `api.openai-next.com`；未配置 Key 或失败时回退 MyMemory） | 服务端内存缓存（24h，按文本哈希）；可选本地 MT 回退（默认关） |
| 待朗读文本（原文或译文） | **是** → edge-tts 神经语音服务（配 AI Key 时优先 AI TTS，失败回退） | 服务端内存缓存（默认 10 分钟，按文本+音色+语速） |
| 字幕历史 | 否 | 仅浏览器 `localStorage`，可"清空"一键删除 |
| API Key | 否 | 默认无需任何 Key；可选 `ECHOWAY_OPENDEV_API_KEY`（新名 `ECHOWAY_AI_API_KEY` 兼容）仅存本机环境变量 / `.env`（已 gitignore），不进前端、不入库；仓库无密钥、无模型权重 |

即：**"能离线"仅限识别与 OCR 环节**（ASR 本机、OCR 本机）；翻译与朗读需联网（OpenDev / MyMemory / edge-tts）。断网时字幕仍会以原文出现并标注翻译不可用（`docs/EVALUATION.md §4.4` 为单测模拟，真实断网演练未做）。服务端为本地单进程，默认只监听 `127.0.0.1`。

访问边界：API 默认只允许本服务同源页面调用，拒绝带恶意 `Origin` 的跨站请求，并按客户端限流；如需从其它域名调用，显式设置 `ECHOWAY_ALLOWED_ORIGINS`。共享网络或公网暴露前建议设置 `ECHOWAY_ACCESS_TOKEN`，详见 [`docs/API.md`](docs/API.md) 与 [`docs/IMPROVEMENT_LOG_20261228.md`](docs/IMPROVEMENT_LOG_20261228.md)。

## 目录结构

```
YL/
├─ app.py                  # 启动入口（python app.py → 8000）
├─ start.bat · start.ps1 · start.sh  # 一键启动（自动建 venv/装依赖/起服务/开浏览器）
├─ requirements.txt        # 运行依赖（Python 3.10–3.12；3.13 缺 rapidocr wheel）
├─ requirements.lock.txt   # 2026-12-29 实测环境锁定的依赖版本（参考/复现用）
├─ requirements-local-mt.txt  # 可选：本地 Marian 翻译回退（默认不装）
├─ .env.example             # 可选环境变量示例（OpenDev Key 只放本地 .env，不入库）
├─ server/                 # FastAPI 后端与模型管线
│  ├─ app.py               # 路由、静态资源、错误处理
│  ├─ asr.py               # faster-whisper 本机识别（VAD/静音切段/语言检测）
│  ├─ translate.py         # OpenAI 兼容模型（批量）+ MyMemory 回退 + 可选本地回退 + 缓存
│  ├─ tts.py               # AI TTS（可选）+ edge-tts 回退 + 缓存 + 状态
│  ├─ ocr.py               # RapidOCR 文字识别
│  ├─ audio_store.py       # 内存音频缓存
│  ├─ config.py            # 配置、音色表、上限
│  └─ smoke_test.py        # 后端 48 项冒烟
├─ web/                    # 前端单页应用（无构建）
│  ├─ index.html · styles.css
│  └─ js/ (app, live, photo, audio, api, store, ui, engine, util, pages, speak, examples)
├─ samples/                # 示例音频（粤/普/英/混说 mp3+wav）与图片（菜单/告示）+ README + gen_samples.py
├─ docs/                   # 产品、API、评测、验收、演示、团队、截图与视频
│  ├─ PRODUCT.md · API.md · FEASIBILITY.md · EVALUATION.md
│  ├─ ARCHITECTURE.md · E2E_REPORT.md（旧 UI）· A11Y_REPORT.md（旧 UI）· DEGRADED_PROBES.md（旧 UI）· ACCEPTANCE.md（旧 UI）· DEMO_SCRIPT.md（旧 UI）· COMMERCIAL.md · TEAM.md · USER_TEST.md · CP3_SUBMISSION.md · PLATFORM_UPDATE_1227.md
│  ├─ demo/ (两版 mp4 + srt + 旁白 json + slides/)
│  ├─ benchmark/ (12-27 固定 4 样本延迟基准 JSON + 两阶段探针 JSON)
│  └─ screenshots/ (E2E 实拍 + demo 关键帧)
├─ tests/                  # test_core.py（40 项）· test_security.py（12 项）· test_web_utils.mjs（前端 10 项）· testset/ 验收测试集
├─ tools/                  # legacy 验收脚本（ui_e2e/a11y_audit/state_probes/record_demo 针对旧 UI）· link_audit.py · latency_breakdown.py
├─ .github/workflows/ci.yml  # GitHub Actions：单测 + 前端自测 + 链接审计
└─ README.md · LICENSE
```

## 测试与验收证据

> **证据口径（2026-12-30）**：下表标为“旧版 UI / 历史”的 25 项 E2E、a11y、降级探针、截图和视频都生成于 12-27 及以前，对应 v0.2 合并前的页面，**不能当作 v0.2 当前界面结果**。v0.2 合并后尚未在完整模型环境重跑全量 E2E / 冒烟 / 录屏；已在本机完成的 12-30 集成验证见下一行与改进记录。

| 证据 | 结果 | 来源 |
|---|---|---|
| **v0.2 整合后的本地验证（12-30）** | Python **52/52**、前端 **10/10**、FastAPI 路由集成 **12/12**、Edge UI 烟测 **17/17**、文档链接 **154/154**；完整 E2E / 冒烟 / testset 未在本机复跑 | [`docs/IMPROVEMENT_LOG_20261230.md`](docs/IMPROVEMENT_LOG_20261230.md) |
| 后端冒烟（旧版 UI 基线，12-27 及以前） | **48/48 通过**（12-16 首次；12-20、12-25、**12-27 复跑均 48/48**；12-25 冷缓存 44/48→46/48 的失败项均为 edge-tts 上游瞬时抖动，重试 2→3 次后减少，见 `§12.7`） | `python server/smoke_test.py` · 摘要见 `docs/EVALUATION.md §2`、`§12` |
| 全新环境复现 | 空目录 + 全新 venv 按 README 安装启动：**48/48 通过**；同时发现并修复 PyAV 版本坑（`av 19` 不兼容 → 固定 `av<17`） | `docs/EVALUATION.md §9.2` |
| 单元测试 / 静态审计 / CI | Python **52/52**（原 39 项 + TTS 缺依赖可读降级 1 项 + 访问边界 12 项：同源/CORS、访问令牌、令牌桶限流）· 前端工具 **10/10**（新增浏览器语音包选择）· ES Module 语法检查 · 文档链接 **0 断链**；GitHub Actions 每次 push 自动跑 | `tests/` · `tools/link_audit.py` · `.github/workflows/ci.yml` |
| 一键启动（旧版验证，12-27 及以前） | Windows `start.ps1` 实机验证：复用当前 Python（`-NoVenv`）与全新克隆自动建 `.venv` 两条路径；macOS/Linux 的 `start.sh` 仅代码审查、未实机运行。**12-30 起 Python 版本检查改为 3.10–3.12** | `docs/EVALUATION.md §9.3` |
| 浏览器端到端 E2E（旧版 UI，历史证据） | **25/25 通过**（12-16 首次；12-20、12-25、**12-27 复跑均 25/25**；12-27 字幕先行后 B1 12.1s（抓取瞬间脚注 `ASR 7.4s · MT 4.4s · 字幕 11.8s · TTS 合成中`）、B2 8.9s、C1 13 行 14.9s、F4/F4b 无异常/无 5xx）。**这是旧版 UI 结果，不能代表 v0.2 当前页面** | [`docs/E2E_REPORT.md`](docs/E2E_REPORT.md) · 截图 `docs/screenshots/` |
| 无障碍静态审计（旧版 UI，历史证据） | **桌面 3 视图 + 移动端 3 视图 全部 0 问题**（对比度/可访问名/标题层级/触控尺寸/滚动）；旧版 UI 结果，v0.2 新页面需重跑 | [`docs/A11Y_REPORT.md`](docs/A11Y_REPORT.md) |
| 降级探针（旧版 UI，历史证据） | **离线态 / 无麦克风权限 均给出可读提示与替代路径**（真实浏览器拦截模拟）；v0.2 新页面需重跑 | [`docs/DEGRADED_PROBES.md`](docs/DEGRADED_PROBES.md) · `docs/screenshots/10–12` |
| 赛事官方模型接入 | 官方 OpenDev 额度（`deepseek-v4-flash`）用于翻译主链路：单句 2.5–4.0s、整图批量 3.3–3.8s、质量示例、回退与无 Key 行为、为何不用官方 ASR/TTS（12-25 用真实 Key 复验） | `docs/EVALUATION.md §12` |
| **12-27 延迟基准（历史，可复现）** | 固定 4 样本、冷/热双口径、`inline`（旧同步）vs `deferred`（字幕先行/TTS 后置）两模式；脚本 + 原始 JSON 入库，逐例耗时与核心贡献拆解；对应后端 12-27 版本 | `python tools/latency_breakdown.py` · `docs/EVALUATION.md §12.8` · `docs/benchmark/` |
| **12-27 官方 CP3 体检整改** | 问题陈述重写（谁/场景/损失）、延迟分段基准与核心贡献、真实队友认领清单、真实用户测试重启、在线展示页不可达的本地替代 | [`docs/PLATFORM_UPDATE_1227.md`](docs/PLATFORM_UPDATE_1227.md) · `docs/EVALUATION.md §12.8` |
| 延迟与质量实测（历史） | ASR/MT/TTS/OCR/端到端分项、样本、长尾、并发、错误路径 15/15（12-16~12-27） | [`docs/EVALUATION.md`](docs/EVALUATION.md) |
| 选型与可行性 | 模型对比、网络限制、本地 MT 实验、最终配置 | [`docs/FEASIBILITY.md`](docs/FEASIBILITY.md) |
| 验收清单逐项状态（旧版证据） | A–G 共 30+ 项，含证据与未完成项；需按 v0.2 新 UI 重新核对 | [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md) |
| 演示视频（旧版 UI） | 1 分钟（1:01）与完整流程（2:53），含旁白与中文字幕；对应 pre-v0.2 页面，v0.2 处理后需重录 | `docs/demo/` · 脚本 [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) |
| 真实用户测试 | **暂缓，12-27 官方反馈后重启招募**（原定 D2 12-17 未进行；`docs/USER_TEST.md` 仅方案与记录表，**不虚构数据**；12-27 起请队员按 `TEAM.md`「待认领」认领） | `docs/USER_TEST.md` · `docs/TEAM.md` |

## 已知限制（不藏）

- **延迟**：12-27 起字幕先上屏（固定 4 样本冷均 8.9s / 热均 5.0s），语音随后（冷均 12.4s / 热均 5.0s）；**仍未达 ≤3.5s** 目标（原因与缓解见上；无 GPU、批处理 ASR 是主瓶颈，流式 ASR 未实现）。
- **粤语识别**：Whisper `small` 对粤语口语做书面化中文转写（丢部分方言字/语气词），混说偶有错字；不能强制 `yue` 标签；`large` 系列未评估。
- **翻译**：依赖在线服务——接入赛事官方 OpenDev（`api.openai-next.com`，额度/限速以官方为准；未配置 Key 时回退 MyMemory，无 SLA、匿名额度有限、长尾 5.7s）；本地 NMT 默认关闭（质量差、en→zh 模型未缓存）；离线翻译不可用。
- **TTS**：依赖 edge-tts 上游接口，可能变动/受网络影响；首次自动播放需用户交互触发。
- **OCR**：只验证了干净样张（Rise 打印体）；手写、低对比、旋转/透视未验证；不支持 PDF/多页。
- **部署形态**：本地单机单进程（无多 worker、无并发压测、无公网托管 Demo）；视频为真实运行录屏证据。
- **当前证据版本**：README 中 25 项 E2E、6 视图无障碍、降级探针、48 项冒烟、截图与两版录屏是 **12-27 及以前旧版 UI 的历史证据**。v0.2 合并后尚未在完整模型环境重跑全量 E2E / 冒烟 / 录屏；新测试集 `tests/testset` 已加入但本机因 Python 3.13 缺 RapidOCR wheel 未完整执行。
- **Python 版本**：实际可用范围为 **3.10–3.12**，推荐 3.12；`rapidocr-onnxruntime` 当前没有 3.13 兼容 wheel。`start.ps1` / `start.sh` 已改为拒绝 3.13+ 并给出提示。
- **未验证**：真机 Safari/iOS/Android、真实断网演练（页面离线态与麦克风拒绝已由真实浏览器探针验证；翻译/TTS 降级为单测模拟）、真实用户测试（D2 暂缓）。
- **环境**：主要验证 Windows 11 + Chrome；macOS/Linux 未实机跑全量测试（服务为跨平台 Python；`start.sh` 仅代码审查）。

## 设计取舍

- **为什么 ASR 放本机**：隐私（音频不出设备）+ 稳定（不依赖云端额度）+ 无 Key；代价是 CPU 延迟，我们如实展示而非隐藏。
- **为什么翻译/TTS 走在线**：本机 NMT 质量不足以支撑演示（`EVALUATION §4.3`），edge-tts 的音质/延迟远好于离线 TTS；因此明确告知"翻译/朗读文本会发往在线服务"。**翻译主链接入赛事官方 OpenDev 大模型 `deepseek-v4-flash`**：粤语混说、菜名/告示术语质量明显优于 MyMemory，且整图可一次批量；失败自动回退 MyMemory。官方额度里的 ASR/TTS 经实测未采用（whisper-1 6.2s 与本地相当且更慢、gpt-4o transcribe / tts-1 上游过载、qwen3-tts 4.9–5.6s 慢于 edge-tts），见 `EVALUATION §12`。
- **为什么是原生前端**：无构建、无依赖、离线可开；录屏与审计脚本可直接点 `data-testid`，验收可复现。
- **为什么逐个阶段显示耗时**：把等待变成可解释的工程数据；缓存、失败、降级都显式呈现（"缓存""TTS 不可用""翻译暂不可用·重试"）。
- **为什么大量自动化验收**：旧版 UI 有 25 项 E2E、6 视图 a11y、48 项冒烟和视频抽帧核对；v0.2 现有 52 项 Python 单测、10 项前端工具和 34+27 例新测试集。旧版 UI 脚本需要迁移选择器 / 重录，历史结果不冒充 v0.2 当前证据。

## 团队与协作方式

5 人队伍「一路」：叶佳宇（队长）、杨志翔、陈家泰、郭弘翔、慕容志羚（学校/职责见 [`docs/TEAM.md`](docs/TEAM.md)）。
本次线上初赛采用 **Agent Teams + 人类验收** 的协作方式：Lead agent 负责产品定义/契约/集成/验收/录屏/文档；`pipeline` agent 负责后端与模型管线（`server/`、评测）；`frontend` agent 负责单页应用（`web/`）；人类成员负责选题判断、真实故事与素材、DX、验收与路演。详细分工、写范围与三天节奏见 [`docs/TEAM.md`](docs/TEAM.md)。
**12-27 官方 CP3 体检后**：真实用户测试与队友认领事项已重新列出（[`docs/TEAM.md`](docs/TEAM.md)「12-27 待认领」），需要每位队友选一块真实动手（3–15 分钟），不再只停留在职责表。

## 文档索引

| 文档 | 内容 |
|---|---|
| [`docs/PRODUCT.md`](docs/PRODUCT.md) | 问题、用户、方案、功能、指标与边界 |
| [`docs/COMMERCIAL.md`](docs/COMMERCIAL.md) | v0.2 课堂场景定位、付费方假设、商用验收底线、隐私明示与部署边界 |
| [`docs/API.md`](docs/API.md) | 全部端点、请求/响应、错误码、时限 |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | 系统架构、模块职责、实时/图片数据流、隐私边界、失败降级矩阵与扩展点 |
| [`docs/FEASIBILITY.md`](docs/FEASIBILITY.md) | 模型选型、环境与网络、ASR/MT/TTS/OCR 可行性、最终配置 |
| [`docs/EVALUATION.md`](docs/EVALUATION.md) | 历史评测（v0.1，12-16~12-27）：ASR/翻译/TTS/OCR/端到端延迟、错误路径 15/15、已知限制；v0.2 未重做全套模型基准 |
| [`docs/E2E_REPORT.md`](docs/E2E_REPORT.md) | 历史 E2E：旧版 UI 25 项结果与截图（pre-v0.2，待重跑） |
| [`docs/A11Y_REPORT.md`](docs/A11Y_REPORT.md) | 历史无障碍审计（旧版 UI；v0.2 新页面待重跑） |
| [`docs/DEGRADED_PROBES.md`](docs/DEGRADED_PROBES.md) | 历史降级探针：旧版 UI 的离线态 / 无麦克风权限验证 |
| [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md) | 历史验收清单 A–G 逐项勾选与证据（旧版 UI，需按 v0.2 重核对） |
| [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) | 历史两版视频（旧版 UI）的逐场景脚本、旁白稿、录制与核验方法 |
| [`docs/TEAM.md`](docs/TEAM.md) | 人类成员、Agent 分工、三天节奏 |
| [`docs/USER_TEST.md`](docs/USER_TEST.md) | 真实用户测试方案与记录表（D2 暂缓，未进行） |
| [`docs/CP3_SUBMISSION.md`](docs/CP3_SUBMISSION.md) | CP3 项目简介草稿、三分钟路演提纲与评委问答（12-27 已更新项目说明与平台记录） |
| [`docs/PLATFORM_UPDATE_1227.md`](docs/PLATFORM_UPDATE_1227.md) | 12-27 官方 CP3 体检反馈逐条回应、平台粘贴稿、队友认领清单 |
| [`docs/LOADING_UI_CHECK.md`](docs/LOADING_UI_CHECK.md) | 模型加载期 UI 状态与拦截行为验证（5/5） |
| [`docs/IMPROVEMENT_LOG_20261228.md`](docs/IMPROVEMENT_LOG_20261228.md) | 12-28 读仓库与选手平台后的改进清单、实施记录、验证与未完成项 |
| [`docs/IMPROVEMENT_LOG_20261230.md`](docs/IMPROVEMENT_LOG_20261230.md) | 12-30 整合 PR #2 课堂版 v0.2 的三方合并、取舍与本地验证 |
| [`docs/REVIEW_20261230.md`](docs/REVIEW_20261230.md) | 12-30 合并后复核：历史证据口径、Python 版本边界、旧脚本与新版页面不一致问题 |
| [`tests/testset/README.md`](tests/testset/README.md) | 34 例 API + 27 例浏览器验收测试集（与发布版程序分离） |
| [`CHANGELOG.md`](CHANGELOG.md) | 按日期汇总的代码与文档改动记录 |

## 排障

- **`start.ps1` 报语法错误或无法运行**：脚本以 UTF-8 BOM 保存以兼容 Windows PowerShell 5.1；若执行策略拦截，运行 `powershell -ExecutionPolicy Bypass -File .\start.ps1` 或双击 `start.bat`；也可按「快速开始」手动三步。
- **`pip install` 慢或失败**：依赖约 50 个包；可换 PyPI 镜像重试（`pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple`）。`start.ps1` 自动安装失败时会停住并在终端给出原因，重跑 `.\start.ps1 -Reinstall` 可强制重装。
- **一键启动后浏览器没自动打开**：直接访问终端打印的地址（默认 `http://127.0.0.1:8000`）；脚本在 `/api/health` 可用后即打开，此时页面可能还在「模型加载中…」，属正常。
- **首次启动慢 / 卡在加载模型**：首次需下载 `small` 约 460MB（本机实测 2026-12-16 晚约 17 分钟、0.3–0.8MB/s；缓存命中后约 6–15 秒加载，见 `docs/EVALUATION.md §9.2`）；查看终端日志，或设置 `HF_ENDPOINT=https://hf-mirror.com`；若长时间无进展可换网络/代理，或把已有 `~/.cache/huggingface/hub/models--Systran--faster-whisper-small` 复制过去（仓库内不含权重）。加载完成前 `GET /api/health` 已可秒回（`asr.ready=false`）；**页面会如实显示「本地引擎 · 模型加载中…」并提示首次下载，就绪后自动变「就绪」**（不会误报就绪；见 `docs/LOADING_UI_CHECK.md`）。
- **全新安装后 `/api/asr` 返回 500，日志 `TypeError: open() got an unexpected keyword argument 'metadata_errors'`**：装到了 PyAV 19，faster-whisper 1.2.1 不支持；执行 `pip install "av<17"`（`requirements.txt` 已加 `av>=14,<17` 约束，2026-12-16 全新 venv 复测发现）。
- **端口被占用**：`PORT=8010 python app.py`；或结束占用 8000 的旧进程。
- **麦克风无权限**：地址栏允许麦克风；或改用「示例」/「上传音频」。
- **翻译报错/超限**：若配置了 `ECHOWAY_OPENDEV_API_KEY`，检查 Key 是否过期/额度用尽（`credits.next-router.org`）与网络能否访问 `api.openai-next.com`；OpenDev 失败会自动回退 MyMemory，均失败时稍后重试（命中缓存），或 `ECHOWAY_LOCAL_MT=1` 启用本地回退（仅 zh→en，需安装 `requirements-local-mt.txt`）。
- **TTS 无声音 / 偶发 502「语音合成失败」**：检查系统音量与浏览器自动播放策略（首次交互后才允许播放）；edge-tts 端点（`speech.platform.bing.com`）在部分网络下会瞬时不可达，默认重试 2 次（共最多 3 次尝试，指数退避 0.6/1.2s；`ECHOWAY_TTS_RETRIES` / `ECHOWAY_TTS_TIMEOUT_SEC` 可调），仍失败时字幕照常显示（TTS 不阻塞字幕），稍后重试即可；也可切换音色或点字幕重播。
- **页面顶部提示「需要访问令牌」或脚本返回 401**：服务端设置了 `ECHOWAY_ACCESS_TOKEN`。在页面顶部输入同一个值即可（只保存在本次浏览器会话）；脚本带 `X-EchoWay-Token: <值>` 或 `Authorization: Bearer <值>`。`/api/health` 不需要令牌。
- **接口返回 429「请求过于频繁」**：触发每客户端限流（默认 180 次/分钟、突发 60）；等待 `Retry-After` 秒，或调整 `ECHOWAY_RATE_LIMIT_PER_MIN` / `ECHOWAY_RATE_LIMIT_BURST`。不建议关闭限流。
- **单元测试报 `No module named 'edge_tts'` 或 TTS 返回 503 `tts_unavailable`**：`edge-tts` 自 12-28 起为可选导入，缺它时单测/ASR/翻译仍可运行，但朗读不可用；执行 `pip install -r requirements.txt` 后重启服务即可。
- **在线展示页（GitHub Pages）打不开 / 图片视频加载不全**：国内网络访问 `yeii-jia.github.io` 不稳定（实测主页面 200，但图片/视频偶发连接重置）。可在本地预览同一展示页：仓库根目录执行 `python -m http.server 8080 -d docs` 后打开 `http://127.0.0.1:8080/`；或直接按「快速开始」运行本应用（`http://127.0.0.1:8000`）查看真实功能。
- **国内网络**：Hugging Face 自动走 `hf-mirror.com`；`edge-tts`、`api.openai-next.com`（OpenDev）与 MyMemory 需要可访问对应服务（OpenDev 不可达时自动回退 MyMemory）。
- **录屏失败**：`pip install playwright` 后执行 `python -m playwright install chromium ffmpeg`；确保 8000 服务已就绪且没有其它重负载任务（并发会拉长 ASR，视频里如实体现）。

## 许可与致谢

本项目代码以 MIT 许可发布（见 [`LICENSE`](LICENSE)）。使用的开源组件与在线服务：faster-whisper / CTranslate2（MIT）、Whisper（MIT）、RapidOCR（Apache-2.0）与 PP-OCR 模型（Apache-2.0）、edge-tts（LGPL-3.0）、FastAPI / Uvicorn / Pydantic（MIT/BSD）、Playwright（Apache-2.0）、MyMemory 翻译（按其服务条款）、**赛事官方 OpenDev / NextRouter 模型额度（按其使用规则，仅本机直接调用）**、Microsoft Edge 神经语音（经 edge-tts）。示例音频由 `samples/gen_samples.py` 调用 edge-tts 生成/裁剪，示例图片由脚本绘制；详见 `samples/README.md`。
