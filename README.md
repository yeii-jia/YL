# 一路同声 · EchoWay

> **粤 · 普 · 英 实时同传与无障碍字幕助手**  
> NexusHK 2027 · 赛道四 Voice & Multimodal（语音与多模态）· 队伍「一路」

在港校课堂、黑客松现场、茶餐厅和诊所里，**粤语、普通话、英语常常在同一句话里切换**。内地来港同学听不懂粤语授课，国际交换生跟不上中英夹杂，听障同学没有实时字幕，旅客看不懂菜单和告示。

**一路同声 EchoWay** 把"听、看、说"合成一个闭环：现场说出的话，**本机**识别后立刻变成另一种语言的双语字幕，并用粤语 / 普通话 / English 神经语音读给你听；看不懂的菜单、告示、幻灯片，拍下来，**本机** OCR 后逐行翻译并朗读。它为大屏投屏与读屏软件而设计，也把每阶段的真实延迟显示在界面上。

> 不是"上传整段录音等云端返回"：语音识别在本机完成（音频不离开设备），字幕边听边出，朗读与翻译并行；拍照翻译走同一套翻译与朗读管线。

## 演示

- 演示视频（1 分钟 · 核心功能）：`docs/demo/echoway-demo-60s.mp4`（待录制后补链接）
- 演示视频（2–3 分钟 · 完整流程）：`docs/demo/echoway-walkthrough.mp4`（待录制后补链接）
- GitHub Release：待发布
- 演示流程脚本：`docs/DEMO_SCRIPT.md`

## 核心功能

| 功能 | 说明 |
|---|---|
| 🎙️ 实时同传 | 麦克风连续聆听（自动断句）/ 按住说话 / 上传音频 / 一键示例；本机 Whisper 识别粤·普·英 |
| 🌐 双语字幕 | 每句显示原文 + 译文（中文 ↔ English），标注语言、置信度与各阶段耗时 |
| 🔊 神经朗读 | 用"我的收听语言"（粤语 / 普通话 / English）的神经音色朗读，音色可选、可调语速 |
| 🖼️ 拍照翻译 | 上传/拍摄菜单、告示、幻灯片 → 本机 PP-OCR 框选每行 → 逐行翻译并覆盖在图上 → 朗读译文 |
| 📺 课堂大屏 | 一键全屏大字幕投屏，双行对照，自动跟随最新一句 |
| ♿ 无障碍 | 大字号、高对比、aria-live 读屏播报、空格键说话、Esc 退出、全部语音配文字 |
| 📝 课堂笔记 | 一键导出双语笔记（Markdown / TXT），浏览器本地保存历史会话 |
| ⏱️ 延迟仪表 | 实时显示 ASR / 翻译 / TTS / 端到端毫秒数，不把等待藏起来 |
| 🔒 隐私优先 | 音频与图片只在本机处理、不落盘；仅翻译文本发送到翻译服务（支持本地回退） |

## 运行

> 目标环境：Windows / macOS / Linux，Python 3.10+，首次运行需联网下载模型（约 0.5–1 GB）与依赖。  
> 详细步骤见下方"快速开始"，常见问题见"排障"。

### 1. 安装

```powershell
# 进入仓库
cd YL

# （推荐）创建虚拟环境
python -m venv .venv
.\.venv\Scripts\Activate.ps1     # macOS/Linux: source .venv/bin/activate

# 安装依赖
pip install -r requirements.txt
```

### 2. 启动

```powershell
python app.py
```

首次启动会自动加载/下载本机语音识别模型（faster-whisper Whisper，默认 `small`，int8 CPU），随后在浏览器打开：

**http://127.0.0.1:8000**

> 国内网络如 Hugging Face 下载缓慢，启动脚本会自动优先使用镜像 `https://hf-mirror.com`；也可手动设置 `HF_ENDPOINT`。
> 想换更小/更大的模型：设置环境变量 `ECHOWAY_ASR_MODEL=base|small|medium`。

### 3. 体验

- 打开后点击左侧 **「示例：粤语课堂」/「示例：English lecture」**，或直接点麦克风说话，几秒内即可看到双语字幕与朗读。
- 点右上角 **「课堂大屏」** 进入投屏大字幕；`Esc` 退出。
- 切到 **「拍照翻译」**，上传/选择示例菜单或告示，查看 OCR 框与逐行译文。
- 点左下角 **「导出笔记」** 下载 Markdown 双语课堂记录。

## 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 语音识别 ASR | [faster-whisper](https://github.com/SYSTRAN/faster-whisper)（CTranslate2，Whisper `small`，int8） | 本机 CPU 推理，支持粤/普/英，自动语言检测 |
| 机器翻译 MT | MyMemory 神经翻译 API（主）+ 本地 Marian/OPUS 模型（回退） | 带内存缓存与降级链，文本长度分句 |
| 语音合成 TTS | [edge-tts](https://github.com/rany2/edge-tts)（微软 Edge Neural TTS） | 粤语 `zh-HK`、普通话 `zh-CN`、英语 `en-US/en-GB` 多音色 |
| 图像 OCR | [RapidOCR](https://github.com/RapidAI/RapidOCR)（PP-OCR ONNX） | 本机中英文检测 + 识别，输出坐标框 |
| 后端 | Python 3.12 · FastAPI · Uvicorn | 单进程，零数据库；内存缓存音频 |
| 前端 | 原生 HTML / CSS / ES Modules，无构建步骤、无 CDN 依赖 | 单页应用，浏览器直接运行，离线可用（TTS/翻译除外） |
| 测试 | Playwright（端到端 + 录屏）、Python 脚本冒烟测试 | 见 `tools/` |

## 目录结构

```
YL/
├─ app.py                 # 启动入口（python app.py）
├─ requirements.txt
├─ server/                # FastAPI 后端与模型管线
│  ├─ app.py              # 路由、静态资源、错误处理
│  ├─ asr.py              # faster-whisper 本机识别
│  ├─ translate.py        # 翻译（MyMemory + 本地回退 + 缓存）
│  ├─ tts.py              # edge-tts 神经语音合成
│  ├─ ocr.py              # RapidOCR 文字识别
│  └─ config.py           # 配置、音色表
├─ web/                   # 前端单页应用（静态资源）
├─ samples/               # 内置示例音频（粤/普/英）与示例图片（菜单/告示）
├─ docs/                  # 产品说明、API 契约、架构、分工、演示脚本、截图
├─ tools/                 # 示例生成/录屏/冒烟测试等脚本
└─ README.md
```

## 设计要点与取舍

- **为什么不做"云端大模型一把梭"**：评审看重延迟与真实可用。我们把 ASR 放在本机（隐私 + 稳定 + 免 API Key），翻译用带缓存的服务并保留本地回退，TTS 用低延迟神经音色；界面如实展示每段耗时。
- **粤语与普通话**：两者共享书面中文，EchoWay 以「中文 + English」双语字幕呈现，并按用户选择的收听语言（粤语 / 普通话 / English）用对应神经音色朗读。语音识别对粤语/普通话均返回中文文本（Whisper 可能标注为 `zh`；界面语言标签按实际检测结果展示）。
- **混说**：ASR 以句为单位做语言检测，英文术语保留原文并进入翻译上下文；示例音频包含真实的中英混说课堂片段。
- **失败不阻塞**：翻译失败仍显示原文；TTS 失败不阻塞字幕；任一引擎未就绪时 `/api/health` 明确标注，界面给出中文提示与重试。
- **本地处理**：音频/图片不落盘，内存缓存 15 分钟；浏览历史存 `localStorage`，可一键清除。

## 团队与分工

- 人类成员与 Agent Teams 分工见 [`docs/TEAM.md`](docs/TEAM.md)。
- 产品定义见 [`docs/PRODUCT.md`](docs/PRODUCT.md)，接口契约见 [`docs/API.md`](docs/API.md)。
- 实测性能数据与选型记录见 `_research/FEASIBILITY.md`（本地研究记录）与 README 末尾性能表。

## 排障

- **首次启动慢**：需下载 Whisper 模型（`small` 约 460MB）与依赖；后续启动会命中本机缓存（`~/.cache/huggingface`）。
- **麦克风无权限**：浏览器地址栏允许麦克风；或改用「示例」/「上传音频」。
- **翻译报错/超限**：MyMemory 匿名额度有限；可设置 `ECHOWAY_TRANSLATE_PROVIDER=local` 使用本地 NMT，或稍后重试（会命中缓存）。
- **TTS 无声音**：检查系统音量与浏览器自动播放策略（首次交互后才会允许播放）；可切换音色或点击字幕上的重播按钮。
- **国内网络**：Hugging Face 不可直连时默认走 `hf-mirror.com`；`edge-tts` 与 MyMemory 需可访问对应服务。

## License

MIT
