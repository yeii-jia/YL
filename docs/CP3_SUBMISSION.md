# CP3 提交材料与路演要点

> 用途：平台「项目提交」入口要等**线上初赛开始**才开放（当前页面上是「还没开始」）。本文先把可直接粘贴到表单的内容、三分钟路演提纲和评委问答备好，提交时复制即可。
>
> 原则：所有数字来自 `docs/EVALUATION.md`、`docs/ACCEPTANCE.md`、`docs/E2E_REPORT.md`、`docs/DEMO_SCRIPT.md` 与平台提交记录，**不虚构**；真实用户测试暂缓，不写成已完成。
>
> 状态：草稿（2026-12-17 晚准备；2026-12-20 更新为官方 OpenDev 大模型翻译接入后的数据；平台 12-20 刷新：近 7 天 27 次提交、跨 3 天，CP2 自动项满足、等待审核）。提交仍受 **CP2 通过** 与 **近 7 天 ≥5 次提交且跨 ≥3 天** 两个前置约束。

## 1. 表单可直接粘贴的内容

### 项目名称
一路同声 EchoWay — 粤/普/英实时同传与无障碍字幕助手

### 一句话介绍（80 字以内）
本地 Whisper 与 OCR 加赛事官方 OpenDev 大模型翻译与 TTS，把粤语、普通话、英语的讲解实时变成双语字幕；支持拍照翻译、课堂大屏与无障碍阅读。

### 项目说明（至少 100 字；按「问题—做法—技术—进度」写）
EchoWay「一路同声」面向跨境课堂、听障/弱听学生与来港游客：粤/普/英混说的讲解常常没有字幕，翻译软件一遇到混说就翻错，听不清也来不及记笔记。我们用本地 Whisper 小模型（faster-whisper small，int8 CPU，VAD 自动断句）做语音识别，配合赛事官方 OpenDev 大模型翻译（`deepseek-v4-flash`，无 Key/失败时回退 MyMemory，带缓存与失败降级）、edge-tts 7 种音色朗读与 RapidOCR 拍照翻译，做成一个 FastAPI + 原生 JS 的单机 Web 应用：实时同传控制台（自动/按住说话、示例与上传、收听语言/语速/音色、真实延迟仪表与缓存标记）、课堂大屏（高对比大字，Esc 退出）、拍照翻译（逐行框选、译成中文/英文、按我的收听语言朗读全部）、导出双语笔记与本地会话历史；并有字号、高对比、键盘操作、`aria-live` 等无障碍支持。12-16 完成可运行原型与全链路验证（后端冒烟 48/48、Playwright E2E 25/25、无障碍 6 视图 0 问题、离线与麦克风被拒探针通过、两版真实录屏 1:01 与 2:53 并抽帧 OCR 核验）；12-17 完成工程化（一键启动脚本、单测 36+8、CI、0 断链、全新克隆自动建 venv 复跑冒烟 48/48）；12-20 接入赛事官方 OpenDev 大模型翻译（CP1 额度），冒烟 48/48 与 E2E 25/25 复跑通过，整图批量翻译使拍照翻译冷启动从 12.0/10.4 秒降到 9.2/8.4 秒。实测单句端到端冷 10–15 秒（热缓存 4.5–7.1 秒），未达 ≤3.5 秒目标：纯 CPU 本地 ASR 约 4–9 秒 + 在线翻译约 2.5–4 秒（回退 MyMemory 0.7–5.7 秒）+ TTS 约 1–3 秒，原因与缓解写在 `EVALUATION.md`；本机可按 README 5 分钟复跑，无公网在线 Demo。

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

- [ ] CP2 已通过（平台审核）
- [x] 近 7 天 ≥5 次真实提交且跨 ≥3 天（平台 12-20 刷新：27 次、跨 3 天；CP2 自动项 auto_ok=true，等审核）
- [ ] 项目名称 / 一句话介绍 / 项目说明（粘贴 §1；说明可按报名天数与最新数据微调）
- [ ] 作品材料链接可访问（Pages、两版视频、Release、仓库均已核验）
- [ ] 每周进度已记录（D1、D2、D3 已发布在平台项目页）
- [ ] 若上传文件：≤6 个、单个 ≤10MB，文件名自解释
- [ ] 真实用户测试若已进行：更新 `docs/USER_TEST.md` 并提交；否则保持「暂缓」表述

## 5. 相关文档

[`README.md`](../README.md) · [`ARCHITECTURE.md`](ARCHITECTURE.md) · [`ACCEPTANCE.md`](ACCEPTANCE.md) · [`EVALUATION.md`](EVALUATION.md) · [`FEASIBILITY.md`](FEASIBILITY.md) · [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) · [`TEAM.md`](TEAM.md) · [`USER_TEST.md`](USER_TEST.md) · [`A11Y_REPORT.md`](A11Y_REPORT.md) · [`DEGRADED_PROBES.md`](DEGRADED_PROBES.md)
