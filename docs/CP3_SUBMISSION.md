# CP3 提交材料与路演要点

> 用途：记录已填写的 CP3 材料、完整录屏链接、路演提纲与评委问答，便于复核和后续更新。
>
> 原则：所有数字来自 `docs/EVALUATION.md`、`docs/ACCEPTANCE.md`、`docs/E2E_REPORT.md`、`docs/DEMO_SCRIPT.md` 与平台提交记录，**不虚构**；真实用户测试暂缓，不写成已完成。
>
> 状态（2026-12-24）：CP1、CP2 已通过；CP3 材料已提交，当前等待工作人员审核。平台最近同步显示近 7 天 15 次提交、仅 2 天有提交、1 位提交者，因此当前 CP3 扫描对协作证据仍有建议；本地 Git 近期记录也集中在 12-17 与 12-20。不得将历史的 12-20「27 次/跨 3 天」数字当作当前状态，也不通过空提交或代队友提交补足节奏。若有队员真实完成并提交工作，再更新团队证据与平台状态。

## 1. 表单可直接粘贴的内容

### 项目名称
一路同声 EchoWay — 粤/普/英实时同传与无障碍字幕助手

### 一句话介绍（80 字以内）
本地 Whisper 与 OCR 加赛事官方 OpenDev 大模型翻译与 TTS，把粤语、普通话、英语的讲解实时变成双语字幕；支持拍照翻译、课堂大屏与无障碍阅读。

### 平台扫描后更新记录（2026-12-24）
- 项目说明已按「用户场景 → 三步闭环 → 实测数据」重写；项目资料与 CP3 补充说明已在平台保存，完整录屏直链已列出。
- 10:20 自动扫描认可了场景说明与录屏证据，同时建议补充分项延迟、真实用户测试和队员本人提交。延迟分项与瓶颈/缓解已补进下方项目说明，并有 `EVALUATION.md` 的分阶段原始测量支持。
- 真实用户测试目前仍未进行；团队平台统计仍只有 1 位提交者。两项需真实发生后才能更新，不把职责表当作测试或多人提交证明。
- 扫描是自动建议，不等于工作人员 CP3 审核通过。

### 项目说明（至少 100 字；问题—方案—验证）
**问题：** 在香港课堂、诊所和日常服务场景，粤语、普通话与英语经常混合出现。来港学生和旅客可能漏听关键信息，听障或弱听学生也缺少可读、可投屏的实时字幕。

**方案：** EchoWay 把语音字幕与拍照阅读放进同一条辅助沟通流程：本机 faster-whisper small（int8 CPU、VAD）识别语音，赛事官方 OpenDev `deepseek-v4-flash` 翻译（未配置 Key 或失败时回退 MyMemory），edge-tts 提供粤语、普通话和英语朗读；RapidOCR 在本机识别菜单与告示。FastAPI + 原生 JavaScript 页面提供双语字幕、课堂大屏、逐行图片译文、笔记导出，以及字号、高对比、键盘操作和 `aria-live` 读屏支持。

**验证与边界：** 后端 HTTP 冒烟 48/48、Playwright E2E 25/25、单测 39/39；无障碍审计、离线/权限降级探针、两版真实流程录屏、GitHub Release 与 Pages 展示页均已完成。完整录屏（2 分 53 秒）：https://yeii-jia.github.io/YL/demo/echoway-walkthrough.mp4；在线展示页：https://yeii-jia.github.io/YL/（若 Pages 访问不稳定，可 `python -m http.server 8080 -d docs` 本地预览，或直接运行本应用）。冷启动单句端到端约 10–15 秒：Whisper ASR 通常约 4.5–8.8 秒（并发时实测 11.4 秒），OpenDev 翻译约 2.5–4.0 秒，edge-tts 通常约 1.2–2.7 秒；自动聆听还包含约 1.2–1.5 秒断句窗口。ASR 是主要耗时项，其后是在线翻译和 TTS 网络尾延迟。我们选用 small 而非更快但粤语/混说质量明显较差的 base；已采用缓存、整图批量翻译和字幕先显示后播放来缓解，仍未达到最初 ≤3.5 秒目标。翻译和 TTS 需要网络。实现细节和测试证据见 [`EVALUATION.md`](EVALUATION.md)、[`E2E_REPORT.md`](E2E_REPORT.md) 与 [`TEAM.md`](TEAM.md)。工程由 Agent Teams 分模块完成并由队长集成；真人队员的已记录职责和未核实边界见 `TEAM.md`，不把代理代码提交归为真人个人提交。

### 作品材料
| 材料 | 链接 |
|---|---|
| GitHub 仓库（公开，MIT） | https://github.com/yeii-jia/YL |
| 在线展示页（静态，两版视频内嵌） | https://yeii-jia.github.io/YL/ |
| 1 分钟演示（CP2 用） | https://yeii-jia.github.io/YL/demo/echoway-demo-60s.mp4 |
| 2–3 分钟完整流程（CP3 用） | https://yeii-jia.github.io/YL/demo/echoway-walkthrough.mp4 |
| Release v1.0.0（两版视频资产） | https://github.com/yeii-jia/YL/releases/tag/v1.0.0 |
| 演示脚本/抽帧核验 | https://github.com/yeii-jia/YL/blob/main/docs/DEMO_SCRIPT.md |
| 幻灯片（HTML，本地打开） | `docs/slides/title.html`、`problem.html`、`system.html`、`outro.html` |

上传文件（可选，≤6 个、单个 ≤10MB）：`docs/demo/echoway-walkthrough.mp4`（9.8MB）或 `docs/screenshots/` 中的 2–3 张截图。

## 2. 三分钟路演提纲

| 时间 | 内容 | 要点 |
|---|---|---|
| 0:00–0:25 | 痛点 | 跨境课堂/听障同学/来港游客；粤/普/英混说没有字幕；翻译软件遇混说易错；听不清、记不全 |
| 0:25–1:35 | 现场演示（本机 `python app.py`） | 点「粤语课堂」示例 → 约 7–12s 出字幕（原文简体+英文，标注来源与耗时）→ 切 English 再听（Aria 读英文原文）→ 按住说话 → 课堂大屏 → 高对比/键盘 → 拍照菜单 13 行 → 告示 6 行 → 导出笔记 |
| 1:35–2:20 | 技术 | 本地 Whisper small int8 CPU + VAD；RapidOCR 本地识别；官方 OpenDev 大模型翻译（整图批量；回退 MyMemory，缓存/降级）；edge-tts；浏览器状态机 + 延迟仪表 + 无障碍；模型/数据/日志全部实测 |
| 2:20–2:45 | 边界与诚实 | 冷 10–15s/句（热 4.5–7.1s）、非流式；纯 CPU；粤语无强制语言代码；翻译/TTS 需联网；真实用户测试暂缓；无公网在线 Demo（本地单机） |
| 2:45–3:00 | 下一步 | 流式/句内增量 ASR、本地翻译与 TTS 全离线、课堂与听障用户实测、噪声鲁棒性 |

## 3. 评委问答准备

**Q1：为什么端到端 10–19 秒，不是「实时」？**
纯 CPU 上 `small` int8 模型每句 ASR 4–9s，官方 OpenDev 大模型翻译 2.5–4s（失败回退 MyMemory），TTS 1–3s；12-20 接入官方模型后 E2E B1 7.1s（ASR 6.8s + 缓存命中）；我们如实标注未达 ≤3.5s 目标（`EVALUATION.md` §7.3 写了 5 条原因与缓解）。缓解：结果缓存（重复句 0ms）、VAD 尽早断句、可选 `base` 模型换速度；下一步做流式/增量识别。

**Q2：粤语识别准不准？**
不报虚构的 WER。4 段示例实测（全新 venv 复跑冒烟）：yue 6612ms、zh 5286ms、en 3895ms、mixed 6816ms，原文与译文逐句核对通过（`EVALUATION.md` §3、§9.2）。Whisper 对粤语有支持，但强口音/嘈杂环境会下降——未做系统 WER 评测，如实列为限制。

**Q3：隐私与数据怎么处理？**
语音与图片只在本机识别，不落盘、不上传、不写临时文件；只有待翻译/朗读的文本发往 AI 翻译服务（默认官方 OpenDev `api.openai-next.com`；未配置 Key/失败时回退 MyMemory）与 edge-tts；OpenDev Key 仅在本机 env/.env，不入库、不进前端；服务端仅内存缓存（约 15–20 分钟），无账号、无数据库。说明写在界面与 README「隐私与数据流」。

**Q4：断网还能用吗？**
离线探针实测：后端不可达时页面显示「本地引擎 · 未连接」并提示，点示例给「无法连接本地引擎」+ 重试，不白屏（`DEGRADED_PROBES.md`，F1 PASS）；翻译/TTS 失败按契约保留原文并标注，不阻塞（F2）。真正的全离线同传（离线 MT/TTS）未做：本地 MT 是可选回退（仅 zh→en，需另装模型，默认关闭）。

**Q5：为什么 ASR/TTS 仍用本地/edge-tts，而翻译用官方大模型？**
赛道要真实模型、可本机复跑；现场无 GPU、纯 CPU 约束；本地识别带来隐私与离线 OCR 优势。12-20 起翻译改用赛事官方 OpenDev 大模型为主（质量与批量一致性）；实测官方 ASR/TTS 接口（whisper-1、gpt-4o-transcribe、tts-1、qwen3-tts-flash）存在上游过载/粤语无优势/延迟与 edge-tts 相当，故未采用（`EVALUATION.md` §12.5）。`FEASIBILITY.md` §3 有 `base` vs `small`、VAD 开关的实测对比与选型理由。

**Q6：和商业同传/字幕软件比，差异是什么？**
差异：本地识别、混说场景标注、拍照翻译、课堂大屏、无障碍细节、完全开源可复跑；短板：非流式、延迟高、语种仅粤普英、无端侧翻译。

**Q7：无障碍体现在哪？**
字号 90–140%（大屏 86–128%）、高对比模式、`aria-live`/`role=log` 字幕流与读屏播报、键盘（空格说话、Tab 焦点可见、Esc 关大屏）、全部语音/提示配文字、无麦克风时示例与上传替代；静态审计 6 视图 0 问题（对比度/可访问名/标题层级/触控尺寸/滚动，`A11Y_REPORT.md`）。尚未做真实听障用户测试（`USER_TEST.md` 为暂缓的方案与记录表）。

**Q8：数据与验证是否真实？**
全部实测并可复核：冒烟 48/48、错误路径 15/15、E2E 25/25、无障碍 6 视图 0 问题、离线/权限探针 PASS、录屏抽帧 OCR、Release 资产 SHA-256 与本地一致、Pages 移动端播放验证（`EVALUATION.md` §9.3）。原始日志在 `_research/`（已 gitignore，不入库），报告在 `docs/`。

**Q9：团队与真实提交节奏？**
队伍「一路」5 人（叶佳宇队长，杨志翔、陈家泰、郭弘翔、慕容志羚），深圳信息职业技术大学；线上用 Agent Teams（lead / pipeline / frontend / qa）+ 人类成员验收。提交历史：12-16 的 13 次、12-17 的 8 次、12-20 的官方模型接入提交（无倒签、无刷提交）；12-18 当晚未提交，近 7 天在 12-16/12-17/12-20 覆盖 3 天。

**Q10：下一步计划？**
流式/句内增量识别、本地 MT/TTS 全离线模式、真实课堂与听障用户试用、噪声与口音鲁棒性评测、更多语种。

## 4. 提交前检查清单

- [x] CP2 已通过（平台通知 12-22 确认）
- [ ] 近 7 天 ≥5 次真实提交且跨 ≥3 天（12-24 平台刷新为 15 次、跨 2 天、1 位提交者；须以平台当前同步为准）
- [x] 项目名称 / 一句话介绍 / 项目说明（已于 12-24 保存；平台显示三项齐全）
- [ ] 作品材料链接可访问（Pages、两版视频、Release、仓库均已核验）
- [ ] 每周进度已记录（D1、D2、D3 已发布在平台项目页）
- [ ] 若上传文件：≤6 个、单个 ≤10MB，文件名自解释
- [ ] 真实用户测试若已进行：更新 `docs/USER_TEST.md` 并提交；否则保持「暂缓」表述

## 5. 相关文档

[`README.md`](../README.md) · [`ARCHITECTURE.md`](ARCHITECTURE.md) · [`ACCEPTANCE.md`](ACCEPTANCE.md) · [`EVALUATION.md`](EVALUATION.md) · [`FEASIBILITY.md`](FEASIBILITY.md) · [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) · [`TEAM.md`](TEAM.md) · [`USER_TEST.md`](USER_TEST.md) · [`A11Y_REPORT.md`](A11Y_REPORT.md) · [`DEGRADED_PROBES.md`](DEGRADED_PROBES.md)
