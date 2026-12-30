# EchoWay 验收清单（Acceptance）

> **历史清单（旧版 UI）**：勾选依据来自 2026-12-27 及以前的旧版 UI 的 E2E / a11y / 探针 / 截图与 39+9 项单测；2026-12-30 合入 v0.2 后，新增页面、示例默认关闭、AI TTS 回退、安全层与 52+10 项测试尚未逐项回填。请把本表当作 v0.1 基线，而不是 v0.2 当前验收结论。

> 适用于线上初赛原型：`python app.py` 后访问 `http://127.0.0.1:8000`。  
> 勾选依据只来自**实际执行过的验证**：`tools/ui_e2e.py`（Playwright 端到端，报告 [`E2E_REPORT.md`](E2E_REPORT.md)）、`tools/a11y_audit.py`（[`A11Y_REPORT.md`](A11Y_REPORT.md)）、`tools/state_probes.py`（离线/无麦克风权限探针，[`DEGRADED_PROBES.md`](DEGRADED_PROBES.md)）、`server/smoke_test.py`（48 项，摘要见 [`EVALUATION.md`](EVALUATION.md) §2）、`tools/record_demo.py`（视频 + 抽帧 OCR 核对，见 [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md)）、`tools/latency_breakdown.py`（12-27 固定 4 样本冷/热延迟基准，[`EVALUATION.md`](EVALUATION.md) §12.8）、`tests/`（单元测试 39+9 项）与 `tools/link_audit.py`（见 [`EVALUATION.md`](EVALUATION.md) §9.3），以及人工验证（逐项标注）。  
> 状态：✅ 已验证 · ⚠️ 部分验证/仅代码路径 · ⬜ 未验证（不写成已完成）。

## A. 可运行性
- [x] **A1** 单命令启动：`python app.py`（或 `python -m server`）在 8000 端口提供 API + 静态页；README 写明依赖安装与首次启动耗时。  
  *证据*：`GET /` 200；`GET /api/health` 22ms；`health.asr.load_ms` 约 4–8s（见 EVALUATION §7/冒烟日志）；README「快速开始」与排障。**全新克隆 + 全新 venv 按 README 复现 48/48 通过**（`docs/EVALUATION.md §9.2`，2026-12-16：pip 约 10 分钟、首次模型下载约 17 分钟；发现并修复 `av 19` 与 faster-whisper 1.2.1 不兼容 → `requirements.txt` 固定 `av>=14,<17`）。12-17 新增一键启动 `start.ps1/.bat/.sh`（自动建 venv/装依赖/起服务/开浏览器），`start.ps1` 已实机验证（`EVALUATION.md §9.3`）。12-20 接入官方 OpenDev 大模型后冒烟 48/48 与 E2E 25/25 复跑通过（`EVALUATION.md §12.4`）。12-27 整改后冒烟 48/48、E2E 25/25 再次复跑通过（`EVALUATION.md §12.8`）。
- [x] **A2** 示例素材内置：`samples/` 含粤/普/英/混说 4 段音频（mp3+wav）+ 中文菜单图 + 英文告示图；`samples/gen_samples.py` 可再生成。  
  *证据*：`samples/` 目录（4 mp3、4 wav、`menu_zh.png`、`notice_en.png`、`README.md`、`gen_samples.py`）。
- [x] **A3** `GET /api/health` 秒回，`status=ok`，`asr/translate/tts/ocr` 各引擎状态与 `voices`（7 个）；前端 `engine-status[data-state]` 由 loading → ready。  
  *证据*：E2E A3（`本地引擎 · 就绪`）；EVALUATION §2。

## B. 实时同传（主流程）
- [x] **B1** 点「粤语课堂示例」→ 十几秒内出现字幕卡：原文为中文（`各位同学早晨…`），译文英文（`Good morning…`），带语言与真实耗时字段。  
  *证据*：**12-27 复跑 B1 字幕上屏 12.1s**（该次探测 B1 抽到 `ASR 7.4s · MT 4.4s · 字幕 11.8s`，TTS 后置 2.5s 后 `端到端 14.3s`；固定 4 样本基准冷均字幕 8.9s，见 `EVALUATION.md §12.8`）；12-20 复跑 B1 7.1s（`ASR 6.8s · MT 缓存 · TTS 缓存 · 端到端 6.8s`，OpenDev 接入）；12-16 原链路 B1 11.9s（`ASR 9.3s · MT 缓存 · TTS 2.2s · 端到端 11.6s`）；`docs/screenshots/02-live-yue-en.png`（12-27 版显示字幕卡片与「TTS 合成中」）；录屏 `echoway-walkthrough.mp4` t≈48–60s 抽帧（字幕卡 + `普通话·晓晓` + 三阶段耗时）；短版 `echoway-demo-60s.mp4` t≈15–24s。
- [x] **B2** 点「English 示例」、我的语言=普通话 → 英文原文 + 中文译文。  
  *证据*：12-27 复跑 B2 字幕上屏 **8.9s**（`ASR 5.3s · MT 3.6s · 字幕 8.9s`，TTS 后置）；12-20 复跑 B2 4.5s（`ASR 4.5s · 缓存`、`中文 大家好…`）；12-16 原链路 B2 7.7s（`ASR 7.7s · MT 缓存 · TTS 缓存 · 端到端 7.7s`）；`docs/screenshots/03-live-en-zh.png`；短版录屏 t≈30s。
- [x] **B3** 切换「我的收听语言」后朗读与音色同步切换（重听/下一条生效）；播放不阻塞字幕展示。  
  *证据*：EVALUATION §5（粤→en `en-US-GuyNeural`；英→zh `zh-CN-XiaoxiaoNeural`；粤→yue `zh-HK-HiuGaaiNeural` 读原文）；walkthrough 录屏 t≈68s 抽帧音色 `English · Aria(US 女声)`、t≈60s 为 `普通话 · 晓晓（女声）`；`tools/ui_e2e.py` B3 检查控件存在、B6 检查延迟仪表；**12-27 起字幕先出、朗读后置**（切换收听语言后下一句 TTS 用新音色；见 `EVALUATION.md §12.8`）。
- [x] **B4** 自动模式与按住说话模式可切换（`mode-auto` / `mode-ptt`）；松开按键后产生一条字幕。  
  *证据*：E2E B4（`ptt pressed=true`）；按住说话实际出字幕由前端自测（`ptt_diag`，按住约 7.6s → 松开后 10.7s 出卡）验证；未纳入 `ui_e2e.py` 自动项。
- [x] **B5** 历史字幕卡可展开详情（时间戳、原文、译文、语言对、当前朗读配置、朗读/复制）；`card-replay` 可重放朗读。  
  *证据*：实现见 `web/js/live.js` `detailHtml` / `capHtml`；录屏 t≈68s 重播后音色切换；E2E 点击 `card-replay` 流程（B3）；键盘操作由 a11y 审计（Tab 可达）。
- [x] **B6** 延迟仪表显示 字幕上屏 / ASR / 翻译 / TTS / 端到端耗时（取自 API 返回，不造假；缓存命中显示"缓存"）。  
  *证据*：E2E B6（12-27 复跑通过）；`EVALUATION.md §7`、`§12.8`；`web/js/live.js` `footHtml`（12-27 起卡片脚注为 `ASR · MT · 字幕上屏`，TTS 后置完成后追加 `TTS · 端到端`；仪表第 3 格改为「字幕上屏」）。
- [x] **B7** 会话历史写入 `localStorage`，刷新后仍可回看（不上传服务器）。  
  *证据*：E2E B7（12-27 `localStorage bytes=1090`；12-16 版 1311B、12-20 版 1300B，随卡片结构变化）；`web/js/store.js`（只存字幕元数据，不存 blob URL/audio_url）。

## C. 拍照翻译
- [x] **C1** 选「中文菜单示例」→ 12s 内 `ocr-line` ≥ 4 行，含「菠萝油」「$12」等原文与英文译文，图片上有坐标框。  
  *证据*：12-27 复跑 C1 13 行 14.9s（含 `菠萝油 $12`、`EN Hot Drinks…`，受 TTS 网络抖动影响；12-25 为 9.8s）；12-20 复跑 C1 4.9s（13 行）；12-16 原链路 3.0s；`docs/screenshots/06-photo-menu.png`；walkthrough 录屏 t≈132s 抽帧（13 行、中文→English、合计 2.3s、`朗读·English`）；短版 t≈49s（13 行、合计 1.7s）。
- [x] **C2** 切「英文告示示例」→ 旧结果被清空，新行含 `Hackathon / Workshop / Room 301` 原文与中文译文。  
  *证据*：E2E C2（6 行，`stale_old=False`；`Hackathon Workshop`→`黑客马拉松工作坊`；12-20 复跑同）；`docs/screenshots/07-photo-notice.png`；walkthrough 录屏 t≈137s 抽帧（6 行、English→中文、合计 1.7s、`朗读·普通话`）。
- [x] **C3** 「朗读全部」按「我的收听语言」选音色并朗读（中文族读原文；英文读英文译文；切换语言后自动重分析）；`ocr-line` 数量与 API `lines` 一致。  
  *证据*：EVALUATION §6（菜单 `my_lang=en`→`en-US-AriaNeural` 读英文译文；`my_lang=zh`→`zh-CN-XiaoxiaoNeural` 读中文原文；`my_lang=yue`→`zh-HK-WanLungNeural` 读中文原文；告示 `my_lang=zh`→`zh-CN-XiaoxiaoNeural` 读中文译文）；walkthrough 录屏 t≈132s「朗读·English」、t≈140/143s「朗读·普通话」「停止朗读」，行数 13/6 与 API 一致；short t≈49s「朗读·English」；E2E C3 检查按钮。
- [x] **C4** 上传本地图片（≤12MB）走同一链路；超过上限或非图片返回可读错误提示。  
  *证据*：非图片 400 `invalid_image`、超限 413 `image_too_large`（EVALUATION §8、§11）；前端上传/拖拽入口与提示（E2E C4 检查入口存在；`web/js/photo.js`）。端到端"选本地文件→出结果"未纳入自动 E2E（示例走真实同一 API 链路）。

## D. 无障碍
- [x] **D1** 大屏模式（`bigscreen`）显示最新字幕，Esc 或按钮关闭；投影可读（对比度/字号达大字标准）。  
  *证据*：E2E D1（visible，含最新一句）与 D1b（Esc 后 `still_open=False`）；`docs/screenshots/04-bigscreen.png`；walkthrough 录屏 t≈100–104s 抽帧（overlay 持续展示约 5.5s）、t≈106s 已退出；短版 t≈37–41s。
- [x] **D2** 字号 +/− 改变字幕字号（不破坏布局）；高对比模式切换生效并持久化到 `localStorage`。  
  *证据*：E2E D2a（17.92px→20.16px，即 100%→112%）；D2b（`high-contrast` class 生效）；`docs/screenshots/05-high-contrast.png`；walkthrough 录屏 t≈106–118s 抽帧（`字幕字号已调整为 126%`、高对比生效）。
- [x] **D3** 字幕区 `aria-live="polite"`、`role="log"`；按钮有可访问名；图片有 alt；Tab 焦点可见。  
  *证据*：E2E D3；A11Y_REPORT（桌面 3 视图 `unnamed=0`、`imgsNoAlt=0`、焦点 outline 2px 实线、aria-live 区域 3/2/2 个）。
- [x] **D4** 所有音频输出同时有文字；空格键可触发按住说话（焦点不在输入框时）。  
  *证据*：所有语音均对应字幕/行文本（E2E/录屏）；空格快捷键实现见 `web/js/app.js` 与前端自测（kbd 13/13，含 Space）；未纳入 `ui_e2e.py` 自动项。
- [x] **D5** 移动端 390×844 无横向滚动；触控目标 ≥ 24px；文字对比度 ≥ 4.5:1（大字 ≥ 3:1）。  
  *证据*：A11Y_REPORT（桌面 + 移动端 6 视图 0 问题；`scrollWidth=390/innerWidth=390`；此前 `pl-chip 26×22` 已修复为 ≥28px；对比度经审计通过，渐变/图片背景元素已列明人工复核）。

## E. 导出与隐私
- [x] **E1** 「导出笔记」下载 `echoway-captions.txt`（Markdown 文本，含时间戳）；内容与屏幕字幕一致。  
  *证据*：E2E E1（12-27 版 `echoway-captions.txt` 872B，含「字幕上屏」耗时；12-20 版 840B、12-16 版 846B；含导出时间/句数/收听语言/时间戳）；walkthrough 录制日志 `[download] 导出成功: echoway-captions.txt`（a11y 场景 t≈109s）；导出样例 `docs/screenshots/echoway-captions-export.txt`。
- [x] **E2** 「清空」清空字幕、照片结果与本地历史，回到初始态。  
  *证据*：E2E E2（cards 2→0，text_len 570→0）；`web/js/live.js` clear 流程（含 `echoway:cleared` 事件让拍照页复位）。
- [x] **E3** 页面说明数据处理方式：语音/图片在本机识别；仅待翻译/朗读文本发往 AI 翻译服务（默认官方 OpenDev，未配置 Key/失败时回退 MyMemory）与 edge-tts；音频不落盘、内存缓存 15–20 分钟。  
  *证据*：首页与拍照页隐私说明（`web/index.html`）；关于页"隐私与本地处理"；README「隐私与数据流」；EVALUATION §9/§11。

## F. 可靠性与降级
- [x] **F1** 后端离线时页面不白屏：`engine-status=offline`，给出中文提示与重试；示例入口给出说明。  
  *证据*：离线探针 `tools/state_probes.py`（真实浏览器拦截 `/api/*` 后加载页面：`engine-status=offline`、文案「本地引擎未启动…请确认已运行 python app.py」、点示例提示「无法连接本地引擎」并带重试；见 [`DEGRADED_PROBES.md`](DEGRADED_PROBES.md)、`docs/screenshots/10-offline-state.png`、`11-offline-sample-error.png`）；实现见 `web/js/engine.js`、`web/js/api.js` `isOfflineError`。
- [x] **F2** 翻译失败时仍显示原文，并标注翻译失败/可重试；TTS 失败不阻塞字幕。  
  *证据*：API 契约与单测模拟（EVALUATION §4.4、§8：`translate_failed` 503 / utterance 200 降级 `{text:null,error}`；`tts:null+tts_error`）；前端 `transErrRowHtml`（「翻译暂不可用 + 重试」）与 `ttsError` 提示（`web/js/live.js`）。真实断网演练未做。
- [x] **F3** 无权限麦克风时给出可读提示与上传/示例替代路径。  
  *证据*：权限探针 `tools/state_probes.py`（`permissions=[]` 启动真实浏览器：点自动聆听后提示「麦克风权限被拒绝」并给出示例/上传替代入口；见 [`DEGRADED_PROBES.md`](DEGRADED_PROBES.md)、`docs/screenshots/12-mic-denied.png`）。
- [x] **F4** 浏览器控制台无未捕获异常；E2E 期间无 5xx 响应。  
  *证据*：E2E F4/F4b（`none`）。

## G. 复现与材料
- [x] **G1** README：问题、架构图、安装/启动/测试命令、模型清单与体积、隐私说明、已知限制。  
  *证据*：`README.md`（含"实测性能与取舍""隐私与数据流""已知限制"三节；并写明首次下载耗时、PyAV 与一键启动排障）；`docs/EVALUATION.md §9.2` 记录了按 README 在全新环境复现的过程与修正；12-17 增加一键启动与单测/CI/链接审计说明（`§9.3`）。
- [x] **G2** 录制：`docs/demo/echoway-demo-60s.mp4`（≈1 分钟）与 `docs/demo/echoway-walkthrough.mp4`（2–3 分钟），含旁白与中文字幕。  
  *证据*：61.1s / 2:53（9.8MB）；`.srt` 与旁白 json；抽帧 OCR 核验见 [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) §C。Release `v1.0.0` 两个资产重新下载后大小与 SHA-256 与本地成片一致（`EVALUATION.md §9.3`）；GitHub Pages 展示页在移动视口下两版视频可加载播放（同上）。
- [x] **G3** 评测记录：`docs/EVALUATION.md`（ASR 样本/耗时/语言识别、翻译延迟、TTS/OCR 实测、错误路径、已知限制）。  
  *证据*：`docs/EVALUATION.md`（约 33KB；含 §12 官方模型接入实测）。
- [x] **G4** 仓库有真实提交历史，README/演示/代码一致；无密钥、无大模型权重入库。  
  *证据*：`git log`（12-16 的 13 次、12-17 的 8 次、12-20 的官方 OpenDev 模型接入提交、12-25 的 `.env` 自动读取、12-27 的「字幕先行/朗读后置 + 延迟基准 + 体检整改文档」——均为 yeii-jia 本人提交；12-18 当晚未提交；平台 12-20 刷新显示 27 次、跨 3 天；12-27 提交后仍为单人提交，**队友本人提交待认领 A6**）；`.gitignore` 排除 `_research/`、`.cache/`、`.env`；仓库不含权重/密钥（模型在 `~/.cache/huggingface` 首次下载）。
- [x] **G5**（12-17 工程化）一键启动、单元测试、前端自测、文档链接审计、GitHub Actions CI。  
  *证据*：`start.ps1` 实机验证 + 全新克隆自动建 venv（`EVALUATION.md §9.3`）；`tests/test_core.py` 39/39、`tests/test_web_utils.mjs` 9/9、`tools/link_audit.py` 0 断链（21 文件 116 链接）；`.github/workflows/ci.yml` 每次 push 自动运行（结果见 Actions 页）。
- [x] **G6**（12-20 官方模型接入）赛事官方 OpenDev 额度用于翻译主链，无 Key 自动回退 MyMemory；Key 仅在本机 env/.env，不入库、不进前端。  
  *证据*：`EVALUATION.md §12`（选型、实测、复验、合规）；`.env.example`；单测 39/39 含 OpenDev 提供方与 TTS 重试用例；冒烟 48/48、E2E 25/25 复跑；12-25 以真实 Key 复验（`§12.7`），12-27 复跑（`§12.8`）。
- [x] **G7**（12-27 官方 CP3 体检整改）问题陈述重写；可复现的固定 4 样本冷/热延迟基准并指出耗时段与核心贡献；真实用户测试/队友认领如实列出；字幕先行、朗读后置生效。  
  *证据*：`docs/PLATFORM_UPDATE_1227.md`、`docs/PRODUCT.md §1`、`docs/TEAM.md`「12-27 待认领」、`docs/EVALUATION.md §12.8`、`docs/benchmark/*.json`、`tools/latency_breakdown.py`；E2E 25/25、冒烟 48/48、单测 39/39、前端 9/9、无障碍 0 问题复跑。

## 未完成 / 待办（如实列出）

- ⬜ **真实用户测试**（D2 12-17 计划：3 位同学试用并写 `docs/USER_TEST.md`）——**原定 12-17 未进行；12-27 官方体检后重启招募（`TEAM.md` A1 待认领），当前仍未进行**，本清单与 README 不虚构；方案与记录表在 `docs/USER_TEST.md`。
- ⬜ **真实断网演练**（翻译/TTS 降级已做单测模拟 + 代码路径审查；页面离线态与麦克风拒绝已由真实浏览器探针验证；未拔网线实测）。
- ⬜ **真机移动端 / Safari / iOS / Android** 实机验证（已做 390×844 视口审计）。
- ⬜ **按住说话 / 空格键说话** 纳入 `ui_e2e.py` 自动项（当前由前端自测覆盖）。
- ⬜ **上传本地图片 → 出结果** 的端到端自动用例（当前示例走同一真实链路；上传入口与错误路径已验证）。
- ⬜ **并发/多用户压测**、`medium/large` 模型、GPU 部署、流式 ASR（见 EVALUATION §9）。
- ⬜ **D3（12-18）**：当晚未提交（无倒签/补签）；12-20 接入官方模型后近 7 天覆盖 12-16/12-17/12-20 三天，平台 12-20 刷新确认 27 次/跨 3 天，CP2 自动项 auto_ok=true、状态 review（等审核）→ CP2 通过 → CP3 提交与路演材料（12-19 公告：项目按赛道做即可，具体赛题仅 06/07）；12-27 官方 CP3 体检后按反馈整改并做 1 次真实提交（未补空提交）；真实用户测试待认领。
