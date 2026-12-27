# 架构与数据流（EchoWay 一路同声）

> 面向评审与维护者：本文说明系统边界、模块职责、请求链路、关键设计决策与扩展点。数字均为本机实测（见 [`EVALUATION.md`](EVALUATION.md)），不是目标值。

## 1. 系统形态与设计原则

- **单个本地进程**：`python app.py` 启动 FastAPI 服务，默认只监听 `127.0.0.1:8000`；同一个进程既提供 `/api/*`，也静态托管 `web/`（无构建、无 Node 运行时依赖）。没有数据库、没有消息队列、没有 Docker。
- **浏览器端只做采集与呈现**：麦克风采集、VAD 分段、WAV 编码、播放、状态机与无障碍全部在 `web/js/` 完成；模型推理只发生在本地 Python 进程。
- **真实模型、真实链路**：Whisper `small` int8（faster-whisper，本机 CPU）、RapidOCR（PP-OCR ONNX，本机 CPU）、AI 翻译：赛事官方 OpenDev 大模型（`deepseek-v4-flash`，OpenAI 兼容接口，在线，可失败可降级；未配置 Key 时回退 MyMemory）、edge-tts（在线，7 个音色）。没有 mock 数据；示例素材是真实录制的音频与真实拍摄/制作的图片。
- **先本地、后在线**：语音识别与图片 OCR 不出设备；**只有待翻译文本与待朗读文本**发往 AI 翻译服务（OpenDev；回退 MyMemory）与 Edge TTS，界面与文档都明说这一点。
- **等待可解释**：每个请求返回分阶段耗时（ASR / 翻译 / TTS / 端到端），前端逐项展示；缓存命中、降级与错误都显式呈现，不静默。
- **可自动化验收**：`data-testid` 契约 + `tools/` 下脚本（E2E、无障碍、降级探针、录屏、加载期检查、链接审计）+ `server/smoke_test.py` 48 项，全部可复跑。

## 2. 进程与模块

```
┌──────────────────────────── 浏览器（Chrome / Edge，单页应用 web/）────────────────────────────┐
│  app.js 导航/设置/字号/高对比/快捷键     live.js 实时同传 + 课堂大屏 + 导出     photo.js 拍照翻译 │
│  audio.js 录音/VAD/PTT/播放   engine.js 健康轮询与离线态   api.js 请求封装   store.js 状态+事件  │
└───────────────────────────────────────┬──────────────────────────────────────────────────────┘
                                        │ 同源 HTTP（/api/*，multipart / JSON，无 WebSocket）
┌───────────────────────────────────────▼──────────────────────────────────────────────────────┐
│ FastAPI 单进程（server/app.py，端口 8000，仅本机）                                             │
│  /api/health  /api/asr  /api/translate  /api/tts  /api/utterance  /api/audio/{id}              │
│  /api/image/translate   GET /（web/index.html）   /styles.css /js/*（StaticFiles）             │
│  懒加载并常驻：asr.py(faster-whisper)  ocr.py(RapidOCR)  translate.py(OpenDev 大模型+MyMemory 回退+可选本地)        │
│  tts.py(edge-tts)  audio_store.py(内存音频缓存, TTL 1200s)  config.py(环境变量/音色/上限)        │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

| 模块 | 行数 | 职责与关键点 |
|---|---:|---|
| `server/app.py` | 738 | 全部路由、请求校验、错误包装、静态托管、启动日志；`ECHOWAY_*` 环境变量收敛在 `config.py`；音频以内存 `AudioStore` 提供 `/api/audio/{id}` |
| `server/asr.py` | 274 | faster-whisper `small`（int8、CPU、`vad_filter`/提示词开启）；懒加载；返回文本、语言、耗时；不支持强制 `yue` 标签 |
| `server/translate.py` | 720 | 语言规范化、混说分句、OpenDev 大模型调用与批量/整图翻译、MyMemory 回退与缓存、失败信息拼接（`翻译失败（zh→en）：opendev: …；mymemory: …`）、可选本地 Marian 回退（默认关） |
| `server/tts.py` | 168 | edge-tts 合成到内存（mp3），7 音色 + 语速参数；返回 `audio_url/voice/lang/ms/cached` |
| `server/ocr.py` | 223 | RapidOCR 按行输出（框 + 文本 + 置信度 + 脚本判定语言）；懒加载，首次约 1–4s |
| `server/audio_store.py` | 79 | 线程安全 TTL 缓存（默认 1200s、上限条数），`put(prefix)/get/stats`，淘汰最旧；音频不落盘 |
| `server/config.py` | 228 | 环境变量默认值、音色表（粤/普/英各 2 个 + 多语 Guy 1 个）、语速钳制（-20%..+20%）、上传上限、OpenDev 配置（不回显 Key） |
| `web/js/live.js` | 1577 | 实时同传主控：自动 VAD / 按住说话、示例与上传、字幕卡、阶段耗时、延迟仪表、大屏 overlay、导出、键盘快捷键 |
| `web/js/photo.js` | 923 | 拍照翻译：示例/上传/拖拽、OCR 行卡片、逐行译文、全部朗读/停止、切换收听语言时重新分析（约 1.7s 缓存命中） |
| `web/js/audio.js` | 556 | `getUserMedia`、AudioWorklet/脚本节点采集、VAD（0.9s 静音 / 7s 上限 / 0.3s 最短）、PTT（最长 12s）、WAV 16k 单声道编码、播放与语速 |
| `web/js/engine.js` | 254 | `/api/health` 轮询、模型加载期状态（loading/ready/offline）、离线与加载中拦截提示 |
| `web/js/store.js` · `api.js` · `ui.js` · `util.js` · `app.js` | 109 · 134 · 47 · 201 · 219 | 状态与事件总线、`fetch` 封装与错误分类、toast/横幅、格式化与语言名/`rateText`、页签与设置/字号/高对比 |

## 3. 数据流

### 3.1 实时同传（`POST /api/utterance`）

```
麦克风 16k PCM ──VAD 断句（或 PTT 松开）──► WAV(16k mono) ──multipart──► /api/utterance {audio, my_lang, rate}
   │                                                                              │
   │                                        ┌─────────────────────────────────────┘
   │                                        ▼
   │                          ① ASR：faster-whisper small int8（VAD 提示词）
   │                             → {text, lang}（粤/普输出中文；英输出英文）
   │                          ② 翻译目标 = 与「我的收听语言」相反的语对
   │                             zh/yue → en；en → zh；混说按句拆分、分句翻译（OpenDev 大模型整段批量优先，翻译缓存；生成失败逐句回退 MyMemory）
   │                          ③ TTS：按「我的收听语言」朗读 —— 读原文（粤/普/英）或译文；off 跳过
   │                             edge-tts：zh→晓晓/云希，yue→晓佳/云龙，en→Aria/Guy；可调语速
   │                          ④ 响应：transcript + translations（可部分失败：text=null + error）+ tts|null + 分阶段耗时
   ▼
字幕卡（识别语言 / 来源·时间 / 译句（失败显示"翻译暂不可用·重试"）/ 阶段耗时 chip / 音色与语速）
   + 自动播放（浏览器首播需用户交互）；卡片同时进入大屏与导出缓冲
```

- **字幕与朗读解耦（12-27）**：前端先以 `my_lang=off` 调 `/api/utterance` 拿字幕（ASR+翻译），字幕立即上屏（`timing.caption` = 字幕上屏；卡片脚注先显示「ASR · MT · 字幕」+「TTS 合成中」）；随后按 `readPlan(cap, myLang)`（同族读原文、跨族读译文、`off`/空跳过）调 `POST /api/tts` 后置合成并自动播放（`speaker.playBlob`，id=`auto:<capId>`）；TTS 失败只在卡片标「TTS 不可用」，不影响字幕；`timing.total` = 字幕上屏 + TTS 合成（`EVALUATION.md §12.8`）。
- 失败语义：ASR 失败 → 4xx/5xx 结构化错误，卡片不产生；翻译失败 → HTTP 200、`translations[*].text=null`、`error` 可读；TTS 失败 → `tts` 缺失/带错误，字幕照常显示；离线 → 前端 `engine.js` 直接拦截并提示"无法连接本地引擎"，不发起请求。
- 缓存：翻译（按语言对+文本）与 TTS（按音色+语速+文本）进程内缓存，重复句命中显示"缓存"且耗时≈0–5ms；ASR 无缓存（每次真实推理）。
- 实测（本机，12-27 固定 4 样本）：ASR 3.2–6.9s、翻译 OpenDev 2.9–7.9s、TTS 2.4–4.2s；**字幕上屏冷 7.3–11.0s（均 8.9s）、热 3.4–6.6s（均 5.0s）；语音就绪冷 11.4–14.6s（均 12.4s）、热 5.0–5.1s**；旧同步口径（字幕与语音同一刻）12-27 复测冷 9.0–16.0s（均 12.51s）、热 4.7–5.8s（均 5.00s）。详见 `EVALUATION.md §12.8`；12-20 接入官方 OpenDev 前后对比见 `EVALUATION.md` 节 12（12-16 原链路 10–19s 保留在节 7）。

### 3.2 拍照翻译（`POST /api/image/translate`）

```
示例图片 / 上传 / 拖拽 ──► /api/image/translate {image, my_lang, rate}
  → ① RapidOCR 本机识别（按行：文本 + 置信度 + 语言判定），首次约 1.6–3.7s、缓存后约 1.0–3.0s（见 `EVALUATION.md` 节 6）
  → ② 逐行翻译：译文语言 = 源语言的反向（zh→en / en→zh；混说行按字符集判）→ OpenDev 大模型整图一次批量（失败逐行回退 MyMemory；逐行缓存）
  → ③ 整图 TTS：按「我的收听语言」朗读（读原文或译文；off 跳过）；音色随收听语言
  → 响应：lines[]（原文 + 译文 + 行级失败信息）+ 分阶段耗时 + tts|null
前端：行卡片（可折叠）、全部朗读/停止、阶段耗时；「继续选择」回初始态；切换收听语言会触发重新分析（缓存命中约 1.7s）
```

- 失败语义：非图片/坏图 → 400 `invalid_image`（≈150ms）；个别行翻译失败 → 该行保留原文并显示可读错误；OCR 文本与译文都保留在响应中。
- 实测：菜单 13 行 9.2s（12-20 OpenDev 冷；12-16 MyMemory 链路 12.0–12.6s）、告示 6 行 8.4s（旧 10.4s）；OCR 缓存命中后 1.4–1.7s；旧结果在重新选图/切换语言时清空，避免旧行残留。

### 3.3 课堂大屏、导出与无障碍

- **课堂大屏**：`live.js` 的 overlay（`[data-testid="bigscreen"]`），放大最近 N 条字幕卡，支持 86–128% 字号与高对比；`Esc` 或"退出大屏"关闭；不影响字幕流。演示视频用 5.2s 停留便于核验（`DEMO_SCRIPT.md` 节 C）。
- **导出**：从字幕缓冲生成 `echoway-captions.txt`（`<a download>`，真实下载事件被 E2E 捕获；12-16 版 844–846 B / 12-17 版 1311 B）。
- **无障碍**：字号 90–140%（E2E 实测 17.92→20.16 px）、高对比开关、键盘可达（页签 1/2/3、说话空格、大屏 Esc 等 13 项脚本验证）、`aria-live` 字幕播报、`aria-pressed`/`aria-checked` 同步、图标按钮可访问名、移动端 390×844 无横向溢出；`A11Y_REPORT.md` 六视图 0 问题（渐变文字对比度不适用，已注明跳过逻辑）。
- **加载期与降级**：模型加载中（`asr.ready=false`）自动听写被拦截并提示"本地引擎加载中…"；后端离线时页签与示例点击给可读提示；麦克风被拒时给替代入口（示例/上传）。分别由 `LOADING_UI_CHECK.md` 5/5、`DEGRADED_PROBES.md`（F1/F3）与真实行为覆盖。

## 4. 关键设计决策与取舍

| 决策 | 选择与理由 | 代价 / 未做 |
|---|---|---|
| ASR 放本机 | 隐私（音频不出设备）+ 不依赖云额度/Key + 可离线 | CPU 延迟高（10–12s 音频 3.4–8.8s）；无流式增量解码 |
| 模型 `small` int8 | 质量/速度平衡；`base` 更快但错字明显（`FEASIBILITY`） | 未评估 `large`；无 GPU |
| 翻译：官方 OpenDev 大模型为主、MyMemory 回退（12-20） | CP1 通过拿到赛事官方额度后接入官方 OpenAI 兼容接口（`api.openai-next.com`，`deepseek-v4-flash`）：译文更一致、术语（「菠萝油」→ "Pineapple bun"）稳定、整图可一次批量；无 Key/失败时回退免 Key 的 MyMemory，仍可 5 分钟复跑 | 增加在线依赖与约 2.5–4.0s/句延迟；OpenDev 不可用时回退 MyMemory（无 SLA、长尾 5.7s）；本地 Marian 质量不足（`EVALUATION` 节 4.3，默认关闭） |
| TTS 用 edge-tts | 音质/延迟/音色数量远好于离线 TTS | 依赖上游网络；首次自动播放需交互 |
| OCR 用 RapidOCR | CPU 即可、按行输出、中英混排稳定 | 只验证干净样张；手写/旋转未验证 |
| 原生前端无构建 | 录屏/审计脚本可直接点 `data-testid`，评审可复现；无工具链风险 | 代码规模集中在 `live.js/photo.js`；未做组件化 |
| 单进程、无库、音频内存缓存 | 一条命令可跑、易清理、无持久化隐私面 | 不支持水平扩展/多 worker；重启丢缓存 |
| 「我的收听语言」语义统一（12-17） | 实时与图片的**朗读语言**都跟随收听语言；图片译文方向仍由源语言决定；切换语言触发重新分析 | 图片"不朗读时译文方向"与收听语言无关，文档已说明 |
| 目标 ≤3.5s 未达标 | 如实展示（12-27 起字幕先行：冷均 8.9s、热 5.0s；语音就绪冷均 12.4s；旧同步口径冷均 12.5s）与原因（整段批处理 ASR 占字幕上屏 46–67% 冷 / 约 99.7% 热、无 GPU），并在界面/README 明示 | 12-27 已把朗读移出字幕关键路径；流式 ASR / 并行化列为后续工作 |

## 5. 隐私边界（数据流视角）

| 数据 | 去向 | 是否出设备 |
|---|---|---|
| 麦克风音频 | 浏览器 → 本机 `/api/utterance` → Whisper 转写；**不落盘、不记录** | 否（仅本机回环） |
| 上传图片 | 浏览器 → 本机 `/api/image/translate` → RapidOCR 行识别；不写磁盘 | 否（仅本机回环） |
| 待翻译文本 | 发往 AI 翻译服务：OpenDev（`api.openai-next.com`，HTTPS）；未配置 Key/失败时回退 MyMemory | **是**（界面/文档明示） |
| 待朗读文本 | 发往 Edge TTS（HTTPS） | **是**（界面/文档明示） |
| 字幕/译文记录 | 仅浏览器内存与本地导出文件 | 否 |
| 模型权重 | 首次启动从 HF 镜像/官方下载到 `~/.cache/huggingface`（约 460MB，small + base） | 下载源可见 |

## 6. 失败与降级矩阵

| 场景 | 表现 | 证据 |
|---|---|---|
| 模型加载中 | `/api/health` `asr.ready=false`；自动听写被拦截并提示；可先用示例/上传（图片 OCR 就绪更早） | `LOADING_UI_CHECK.md` 5/5；`app.py` 加载日志 |
| 麦克风被拒 | "麦克风权限被拒绝" + 示例/上传替代 | `DEGRADED_PROBES.md` F3；截图 12 |
| 后端离线（进程未启动/端口错） | "本地引擎未启动…" 横幅；点示例不发起请求；操作日志记录 | `DEGRADED_PROBES.md` F1；截图 10–11 |
| 翻译失败（上游错误/模拟离线） | HTTP 200；`translations[*].text=null` + `error`（如 `翻译失败（zh→en）：opendev: …；mymemory: MyMemory 网络错误：…`，逐提供方列出原因）；字幕仍显示原文。OpenDev 失败时先自动回退 MyMemory | `EVALUATION.md` 节 4.4、§12、错误 15/15 |
| 图片坏文件/超限 | 400 `invalid_image`（≈150ms）/ 413 语义 | `smoke_test.py` 错误项 |
| TTS 失败/被拦截 | 字幕照常显示；卡片无音色/显示未合成；`tts` 字段缺失或带错误 | `smoke_test.py`、E2E 无 5xx |
| 长音频/长文本 | 上传上限 25MB；ASR 长尾（48.3s 对 52s 音频）已实测；翻译分块 | `EVALUATION.md` 节 9.1 |
| 切语言/重选图 | 旧结果清空、重新分析；`stale_old=False` 断言 | E2E C2；`photo.js` |

## 7. 工程与验证

- **契约**：`docs/API.md` 定义端点、字段、错误码与时限；`web/js/api.js` 只通过这些端点通信；`data-testid` 约定见 `web/index.html` 与 `tools/ui_e2e.py`。
- **验证脚本**：`server/smoke_test.py`（48 项：health/static/ASR/翻译/TTS/端到端/图片/15 类错误）、`tools/ui_e2e.py`（25 项真实 Chrome E2E，假麦克风 + 真实模型）、`tools/a11y_audit.py`（6 视图）、`tools/state_probes.py`（F1/F3 真实拦截）、`tools/record_demo.py`（录屏 + 旁白 + 抽帧核验）、`tools/loading_ui_check.py`（5 项）、`tools/latency_breakdown.py`（12-27 固定 4 样本冷/热延迟基准，见 `EVALUATION.md §12.8`）、`tools/link_audit.py`（21 文件 116 链接 0 断链）。
- **单元测试**：`tests/test_core.py` 39 项（配置契约/音频缓存/翻译降级与缓存/OpenDev 提供方/错误文案/TTS 重试与退避）；`tests/test_web_utils.mjs` 9 项（`rateText`、语言名、时间/转义、`pickText`/`readPlan` 朗读文本选择）。CI 在每次 push 跑单测 + compileall + 前端自测 + 链接审计。
- **源码规模**：`server/` 约 2600 行 Python（另含 649 行冒烟脚本），`web/js/` 约 4000 行 JS 加 `index.html`/`styles.css`，`tools/` 约 2000 行；采样与评测脚本在 `_research/`（研究用，未入库）。

## 8. 扩展点（后续工作）

- **流式**：Whisper 增量解码 + WebSocket 推送，减少端到端等待；当前为"整段批处理 + VAD 分段"。
- **模型替换**：`ECHOWAY_ASR_MODEL`（small/base）、`ECHOWAY_ASR_DEVICE`、`ECHOWAY_TTS_VOICE`、`ECHOWAY_LOCAL_MT`、`ECHOWAY_TRANSLATE_PROVIDER`、`ECHOWAY_OPENDEV_API_KEY`、`ECHOWAY_OPENDEV_MODEL`、`ECHOWAY_OPENDEV_BASE_URL`、`ECHOWAY_HF_ENDPOINT`、`PORT`（见 README 环境变量表与 `.env.example`；Key 只放本机 env/.env，不入库、不进前端）。
- **翻译/朗读提供方**：`translate.py` 按 provider 顺序聚合（`opendev`、`mymemory`、`local`），新增提供方实现同接口即可；失败信息保留可读原因。
- **持久化/多用户**：当前无数据库、单会话；如需课堂多端同步可加 SSE/WebSocket 广播与房间概念。
- **更多语种/场景**：`translate.py` 语言表、`config.py` 音色表、`ocr.py` 行语言判定为扩展点；当前仅覆盖粤/普/英。

## 9. 文档交叉索引

- 数据与限制：[`EVALUATION.md`](EVALUATION.md)、[`FEASIBILITY.md`](FEASIBILITY.md)
- 接口契约：[`API.md`](API.md)、[`PRODUCT.md`](PRODUCT.md)
- 验收与证据：[`ACCEPTANCE.md`](ACCEPTANCE.md)、[`E2E_REPORT.md`](E2E_REPORT.md)、[`A11Y_REPORT.md`](A11Y_REPORT.md)、[`DEGRADED_PROBES.md`](DEGRADED_PROBES.md)、[`LOADING_UI_CHECK.md`](LOADING_UI_CHECK.md)
- 演示与提交：[`DEMO_SCRIPT.md`](DEMO_SCRIPT.md)、[`CP3_SUBMISSION.md`](CP3_SUBMISSION.md)、[`TEAM.md`](TEAM.md)
