# 12-27 官方 CP3 体检反馈与整改回复

> 来源：2026-12-27 选手平台收到的官方 CP3 体检反馈（用户截图转述，原文要点见下表）。本文件记录**逐条回应、证据位置、可直接粘贴的平台说明、队友认领清单与在线展示页不可达的替代方式**。所有数字来自 `docs/EVALUATION.md §12.8` 与 `docs/benchmark/` 的原始 JSON；未发生的（真实用户测试、队友本人提交）保持「未进行」，不虚构。

## 1. 反馈原文要点与逐条回应

| 官方反馈（要点） | 我们做了什么（12-27） | 在哪看 / 怎么复现 |
|---|---|---|
| ① **问题陈述像产品说明书**，没有交代「谁、在什么场景、具体损失」 | 重写 `PRODUCT.md §1`：三类真实用户 + 混说场景 + 具体损失（漏考点/作业要求、整节课读唇猜、点错菜/挂错号、菜名直译翻错）+ 本机实测等待时间（旧链路字幕 9.0–16.0s，其中 2.4–4.2s 在等 TTS）+ 诚实声明（场景推演+实测，真实用户测试待做） | `docs/PRODUCT.md §1`；平台粘贴稿见本文 §2 |
| ② **延迟只列了分段**，没告诉评审哪一段是团队的核心贡献 | 做固定 4 样本、冷/热双口径基准（脚本 + 原始 JSON 入库）；12-27 把朗读移出字幕关键路径（前端 `my_lang=off` 先拿字幕 → 再单独 `POST /api/tts` 朗读）：字幕上屏冷均 **12.5s → 8.9s**，固定省一个 TTS 段（后置 2.4–4.2s）；**核心贡献 = 把「看到字」与「听到声」拆开，ASR 仍是绝对瓶颈（冷占 46–67%、热约 99.7%）** | `tools/latency_breakdown.py`；`docs/EVALUATION.md §12.8`；`docs/benchmark/latency_inline_1227.json`、`latency_deferred_1227.json`、`two_phase_probe_1227.json` |
| ③ **看不到真实用户测试与队友分工**（建议写清"预期谁做什么"并请真实队友认领一块） | `TEAM.md` 新增「12-27 待认领」：A1 真实用户测试（最小 15 分钟）、A2 UX 走查、A3 真实素材、A4 无障碍复核、A5 平台更新（队长）、A6 任一队友真实提交；**认领前保持"未进行"**；`USER_TEST.md` 顶部状态改为"12-27 重启招募、仍未进行" | `docs/TEAM.md`「12-27 待认领」；`docs/USER_TEST.md` |
| ④ **功能很全但缺少"能跑起来"的实证**；请提交一次**可复现的 E2E 延迟基准（固定 4 样本）**并指出耗时段 | 新增 `tools/latency_breakdown.py`（固定 4 个仓库示例，`inline` / `deferred` 两模式，真实 HTTP 往返计时，输出 Markdown 表 + JSON）；12-27 同一服务复跑：E2E **25/25**、冒烟 **48/48**、Python **39/39**、Node **9/9**、无障碍 **6 视图 0 问题** | 复现命令见本文 §3；报告 `docs/E2E_REPORT.md`、`docs/A11Y_REPORT.md`、`docs/EVALUATION.md §12.8` |

**其余已知事项（如实）**：**在线展示页（GitHub Pages）在国内网络下不稳定**（12-25 用户反馈"网页进不去"；实测主页面 `200` 但图片/视频偶发 `ERR_CONNECTION_RESET`），替代入口见 §5；**CP3 的「近 7 天 ≥5 次提交且跨 ≥3 天 / 多人提交」仍以平台当前同步为准**——12-27 只做真实整改（含 1 次真实功能提交），**不补空提交、不代队友提交**。

## 2. 平台项目说明 · 12-27 更新版（可直接粘贴）

> 与 `docs/CP3_SUBMISSION.md`「项目说明」同文；字数约 900，满足"至少 100 字"。

**问题（谁 / 什么场景 / 具体损失）：** 在香港课堂、诊所和茶餐厅，粤语、普通话与英语常在同一句里切换，而现场没有实时字幕。内地来港学生与国际交换生容易漏听考点或作业要求，只能课后借笔记靠猜；听障与重听同学没有可投屏的大字字幕，整节课靠读唇和猜；来港旅客面对茶餐厅菜单与诊所告示看得见字却读不懂，容易点错菜、挂错号。现有翻译 App 要「录音→等转写→复制→再翻」，等字幕的十几秒正好是老师讲完一个知识点的时间。

**方案（一句话 + 三步闭环）：** 一路同声 EchoWay 把「听、看、说」做成闭环：① **听**——本机 faster-whisper small（int8 CPU、VAD 断句）识别粤/普/英混说，赛事官方 OpenDev 大模型 `deepseek-v4-flash` 翻译（未配置 Key 或失败时回退 MyMemory），**字幕在识别+翻译完成时立即上屏**；随后 edge-tts 按「我的收听语言」（粤/普/英）后置合成语音并朗读，**朗读不阻塞字幕**；② **看**——课堂大屏全屏投屏、字号/高对比、`aria-live` 读屏播报；③ **拍**——RapidOCR 本机逐行识别菜单/告示，整图批量翻译并朗读。FastAPI + 原生 JS，单机 `python app.py` 可复跑。

**验证与边界（实测数字）：** 后端冒烟 48/48、Playwright E2E 25/25、单测 39/39 + 前端 9/9、无障碍 6 视图 0 问题、离线/权限探针 PASS、两版真实流程录屏、GitHub Release 与 Pages 展示页。**延迟（12-27 固定 4 样本、冷/热双口径；脚本 `tools/latency_breakdown.py`，原始 JSON 在 `docs/benchmark/`）：字幕上屏冷均 8.9s（7.3–11.0s，首请求启动排队剔除后 8.3s）、热缓存 5.0s；语音就绪冷均 12.4s（11.4–14.6s）、热缓存 5.0s；同一服务下旧同步链路字幕要 12.5s（9.0–16.0s）。** 12-27 的核心改动是把朗读移出字幕关键路径（同轮固定省一个 TTS 段 2.4–4.2s）；**ASR 仍是最大耗时段**（占字幕上屏冷 46–67%、热约 99.7%），所以「≤3.5s」在纯 CPU 批处理 ASR 下未达成，我们如实记录并把流式 ASR / GPU 列为下一步。完整录屏（2 分 53 秒）：https://yeii-jia.github.io/YL/demo/echoway-walkthrough.mp4；在线展示页：https://yeii-jia.github.io/YL/（若 Pages 访问不稳定，可 `python -m http.server 8080 -d docs` 本地预览，或直接运行本应用）。翻译与 TTS 需联网；粤语不能强制 `yue` 语言标签；真实用户测试原定 12-17 未进行，12-27 重启招募（`TEAM.md` 待认领），不虚构数据。实现与全部原始数据见 `EVALUATION.md`、`E2E_REPORT.md` 与 `TEAM.md`。工程由 Agent Teams 分模块完成并由队长集成；真人队员的已记录职责和未核实边界见 `TEAM.md`，不把代理代码提交归为真人个人提交。

## 3. 可复现的 E2E 延迟基准（固定 4 样本）

**固定样本**（仓库内置 `samples/`，不随机挑）：

| 用例 | 音频（时长） | 源语言设置 | 收听 / 朗读语言 |
|---|---|---|---|
| 粤语课堂 → 英文 | `samples/lecture_yue.mp3`（12.2s） | yue | en |
| 普通话课堂 → 英文 | `samples/lecture_zh.mp3`（10.1s） | zh | en |
| 英文课堂 → 中文 | `samples/lecture_en.mp3`（10.8s） | en | zh |
| 中英混说 → 英文 | `samples/lecture_mixed.mp3`（11.7s） | auto | en |

**复现（约 3 分钟；先启动服务 `python app.py` 并等 `/api/health` 的 `asr.ready=true`）**：

```powershell
# 旧口径（12-25 及以前：服务端同步 ASR+翻译+TTS，一次返回）
python tools\latency_breakdown.py --mode inline   --out latency_inline.json
# 新口径（12-27：前端 my_lang=off 先拿字幕，再单独 POST /api/tts 后置朗读）
python tools\latency_breakdown.py --mode deferred --out latency_deferred.json
```

> 冷 = 新起服务、空缓存后的第一次；热 = 同进程第二次（翻译/TTS 命中缓存，ASR 每次真实推理）。每轮模式前建议重启服务获得冷缓存。计时为真实 HTTP 往返，不含自动聆听静音断句窗口（约 1.2–1.5s）与浏览器渲染。浏览器侧两阶段行为由 `_research/two_phase_probe.py`（Playwright，真实 Chrome）验证，结果入库 `docs/benchmark/two_phase_probe_1227.json`。

**12-27 结果摘要（单位 s；原始 JSON 见 `docs/benchmark/`；完整逐例表见 `EVALUATION.md §12.8`）**

| 口径 | 字幕上屏（冷均） | 语音就绪（冷均） | 字幕上屏（热均） | 语音就绪（热均） | 说明 |
|---|---|---|---|---|---|
| 旧 `inline`（12-27 复测） | **12.51**（9.05–15.96） | 同左（= 12.51） | 5.00 | 5.00 | 字幕与语音同一刻到达；ASR 均 5.29 / 翻译均 4.39 / TTS 均 2.81 |
| 新 `deferred`（12-27） | **8.90**（7.27–11.01；剔除首请求启动排队 8.29） | **12.41**（11.44–14.56） | 5.01 | 5.02 | 字幕 = ASR+翻译（ASR 均 5.08 / 翻译均 3.20）；后置 TTS 均 3.50 |

**耗时段与核心贡献（回应反馈 ②）**：

- 我们做的不是「把 ASR 变快」（整段批处理 Whisper 在无 GPU 下 3.2–6.9s/句，流式 ASR 是 roadmap），而是**把「用户何时看到字」从「用户何时听到声」里拆出来**：字幕关键路径从 `ASR+翻译+TTS` 变为 `ASR+翻译`，**同一轮固定省一个 TTS 段（后置 2.4–4.2s，占新口径语音就绪的 20–27%）**；语音就绪本身不变（12.51 → 12.41s，在波动内）。
- **ASR 仍是绝对瓶颈**：冷占字幕上屏 46–67%（3.37–6.00s）、热约占 99.7%（4.75–6.56s）。所以「≤3.5s」在现有 CPU 批处理 ASR 下不可能达成；下一步是流式/增量 ASR、GPU、并行翻译。
- **对照与波动**：单次测量，OpenDev 单句在 2.8–7.9s 间波动；因此旧→新总量差（12.51→8.90，−3.61s）混合了翻译网络波动，**结构性结论以「同轮字幕上屏 vs 语音就绪之差 = TTS 段」为准**。改造前 12-20/12-25 的旧口径记录（`EVALUATION.md §12.3`、`§12.7`）保留原值。

## 4. 真实用户测试与队友认领（回应反馈 ③）

`docs/TEAM.md` 已列出 A1–A6（详见该文件「12-27 待认领」）：A1 真实用户测试（15 分钟最小版，可只测 T1）→ 填 `USER_TEST.md §4`；A2 UX 走查 3 条；A3 真实素材；A4 无障碍复核；A5 队长平台更新；A6 任一队友真实提交。**在认领并完成前，`USER_TEST.md`、README、平台材料保持「未进行」表述，不虚构数据、不把职责表写成参与证明。**

## 5. 在线展示页（GitHub Pages）不可达的替代入口

12-25 用户反馈「网页进不去」；12-25 在本机用真实 Chrome 与命令行排查：`https://yeii-jia.github.io/YL/` 的 HTML 可 200，但**图片/视频资源与页面访问间歇被重置（`ERR_CONNECTION_RESET` / "接收时发生错误"）**，属国内网络到 GitHub Pages 的链路不稳，非页面或仓库损坏（Pages 部署成功、仓库公开、`has_pages=true`）。替代方式（三选一）：

1. **本地预览同一展示页**（推荐；静态、无需模型）：仓库根目录执行 `python -m http.server 8080 -d docs` → 打开 `http://127.0.0.1:8080/`（两版视频、截图与实测摘要同页；12-25 已在本机真实 Chrome 验证：3 图加载、2 视频可播）。
2. **直接运行应用**：`python app.py` → `http://127.0.0.1:8000`（真实功能，见 README「快速开始」）。
3. **视频直链**：`https://raw.githubusercontent.com/yeii-jia/YL/main/docs/demo/echoway-walkthrough.mp4`（或仓库内 `docs/demo/*.mp4` 下载后本地播放；Release v1.0.0 也挂了两个视频）。

## 6. 相关文档

[`PRODUCT.md`](PRODUCT.md) · [`EVALUATION.md`](EVALUATION.md) §12.8 · [`TEAM.md`](TEAM.md) · [`USER_TEST.md`](USER_TEST.md) · [`CP3_SUBMISSION.md`](CP3_SUBMISSION.md) · [`E2E_REPORT.md`](E2E_REPORT.md) · [`A11Y_REPORT.md`](A11Y_REPORT.md) · [`benchmark/`](benchmark/)
