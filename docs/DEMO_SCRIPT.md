# 演示视频脚本 · 一路同声 EchoWay

> **历史脚本（旧版 UI）**：仓库中两版视频与本文脚本录制于 2026-12-16 至 12-27，对应 v0.2 合并前的 UI；v0.2 合并后未重录。`tools/record_demo.py` 仍依赖旧版选择器，不能保证在当前 `web/index.html` 上直接运行。提交材料若展示 v0.2，应重录或明确标注视频为历史版本。

> 由 `tools/record_demo.py` 从**真实服务**自动录制：Playwright 驱动真实 Chrome 打开 `python app.py` 起的本地服务；Chrome 假麦克风注入 `samples/wav/lecture_yue.wav` 模拟老师讲课；旁白由 edge-tts 神经语音合成（`zh-CN-XiaoxiaoNeural`），叠加 ASS 字幕烧录进画面，再用 ffmpeg 合成 MP4，并附 `.srt` 字幕文件。
>
> 所有识别、翻译、朗读、OCR 都是真实模型调用，没有写死结果；画面里的耗时都是本次请求的真实测量值（随机器负载浮动，见 [`EVALUATION.md`](EVALUATION.md) §7）。

> **2026-12-20 注**：两版视频录制于 2026-12-17，当时翻译主链为 MyMemory；12-20 起默认改为赛事官方 OpenDev 大模型翻译
> （无 Key/失败时自动回退 MyMemory），界面、流程与旁白口径不变，个别句子的译文措辞可能略有差异。
> 新链路的实测数据见 [`EVALUATION.md`](EVALUATION.md) 节 12；视频本身未重录。

## A. 2–3 分钟完整流程（CP3 · `docs/demo/echoway-walkthrough.mp4`，**2:53**，9.8MB）

场景时间轴与旁白（旁白文本即烧录字幕原文）：

| # | 时间轴 | 画面 / 操作 | 旁白（烧录字幕原文） |
|---|---|---|---|
| 1 | 0:00–0:13 | 标题卡 `slides/title.html` | 在香港的课堂里，粤语、普通话和英语，常常挤在同一句话里。我们做了「一路同声 EchoWay」，一个能听、能看、也能说的三语同传助手。 |
| 2 | 0:13–0:31 | 问题卡 `slides/problem.html` | 内地来的同学听不懂粤语授课，国际交换生跟不上中英夹杂，听障同学更是没有实时字幕。现有工具要么复制粘贴，要么把整段录音上传云端，中英混说常常识别不稳，也很少面向无障碍。 |
| 3 | 0:31–1:03 | 主控制台 · 自动聆听：假麦克风播粤语课堂 → 3 条双语字幕卡（识别语言 / 来源 / 三阶段真实耗时） | 打开网页，切到自动聆听。老师用粤语讲课，EchoWay 在本机做静音断句并实时识别，十几秒内，中英文双语字幕出现在屏幕上。每一句都标注了识别语言、来源，以及识别、翻译、朗读三个阶段的真实耗时。语音识别完全在本地完成，音频不会离开这台电脑；翻译和朗读才需要联网。每句话都可以点一下重听，换一种收听语言，朗读也就跟着换了。 |
| 4 | 1:03–1:11 | 切换「我的收听语言」：普通话 → 重听当前句 → English → 重听当前句（音色 晓晓 → Aria 同步切换） | 我的收听语言选普通话，耳机里就会用普通话朗读；换成 English，就听到英文。 |
| 5 | 1:11–1:27 | 点示例 English lecture：英文原文 + 中文译文，音色 `English · Aria(US 女声)` | 再点一段英文演讲。英文原句和中文译文同样实时出现，当前收听语言是 English，就用英文朗读；每一句的识别、翻译、朗读耗时，也都是本次请求的真实测量值。 |
| 6 | 1:27–1:39 | 点示例 中英混说：术语完整识别（large language model / real-time translation） | 遇到中英混说的课堂，像 large language model 和 real-time translation 这样的术语，也能完整识别并翻译，不会因为夹了英文就断掉。 |
| 7 | 1:39–1:46 | 点「课堂大屏」：overlay 显示最新一句大字号字幕，**旁白期间持续展示**，Esc 退出 | 点一下课堂大屏，字幕变成投屏模式，教室最后一排也看得清。 |
| 8 | 1:46–1:58 | 无障碍：字号 + 两次、开启高对比、导出笔记（下载 `echoway-captions.txt`） | 听障和低视力同学可以放大字号、开启高对比，字幕区域支持读屏软件自动播报。下课前，一键导出双语课堂笔记。 |
| 9 | 1:58–2:13 | 拍照翻译 · 茶餐厅菜单：本机 OCR 13 行 + 逐行英文译文；朗读语言切到 English（点 EN 后自动重分析），点「停止朗读」 | 还有菜单和告示。切到拍照翻译，选一张茶餐厅菜单：本机 OCR 框出每一行文字，逐行翻译成英文；点「全部朗读」，还能一次听完整份菜单。 |
| 10 | 2:13–2:25 | 英文告示：6 行 → 中文；朗读语言切到 普通话（点 普 后自动重分析），点「停止朗读」 | 英文告示也能反过来翻成中文，还可以选择中文、粤语或英文朗读。语音、图像和文字，共用同一条翻译与朗读管线。 |
| 11 | 2:25–2:44 | 架构卡 `slides/system.html` | 技术上，EchoWay 用本机 Whisper 做粤、普、英识别，本机 PP-OCR 认字，在线机器翻译负责中英互译，Edge 神经语音负责朗读。全链路真实调用，不需要任何 API Key，按 README 一条命令就能跑起来。 |
| 12 | 2:44–2:53 | 结尾卡 `slides/outro.html` | 一路同声 EchoWay，让每一种语言，都被听见，也被看见。队伍一路，香港见。 |

## B. 1 分钟核心功能（CP2 · `docs/demo/echoway-demo-60s.mp4`，**1:01**，3.5MB）

| # | 时间轴 | 画面 / 操作 | 旁白（烧录字幕原文） |
|---|---|---|---|
| 1 | 0:00–0:06 | 标题卡 | 在香港的课堂里，粤语、普通话和英语常常混在一句话里。 |
| 2 | 0:06–0:25 | 自动聆听（示例：粤语课堂；双语字幕卡 + 真实耗时） | 这是一路同声 EchoWay。选一段粤语课堂示例，本机实时识别，十几秒内，中英双语字幕出现在屏幕上；每一句都显示真实的识别、翻译和朗读耗时。语音识别完全在本机完成，音频不出这台电脑。 |
| 3 | 0:25–0:36 | 示例 English lecture：英文原文 + 中文译文，`朗读 · 普通话` | 再点一段英文演讲。英文原句和中文译文同样实时出现，朗读用普通话播报；耗时都来自真实请求。 |
| 4 | 0:36–0:43 | 课堂大屏：overlay **保持到旁白播完**再 Esc 退出 | 一键投屏成大字号课堂字幕，听障和低视力同学也能用。 |
| 5 | 0:43–0:54 | 拍照翻译 · 茶餐厅菜单：13 行 中→英，`朗读 · English` | 还有拍照翻译。选一张茶餐厅菜单：本机 OCR 框出每一行，逐行翻译成英文，还能用语音读出来。 |
| 6 | 0:54–1:01 | 结尾卡 | 一路同声 EchoWay，让每一种语言都被听见、被看见。 |

## C. 成片核验（抽帧 + RapidOCR，脚本 `_research/verify_new.py`）

- **短版**：t=2 标题「中文↔English 在线翻译」；t=15 字幕卡「各位同学早晨，欢迎来到今天的 AI 课堂…」+ 音色「普通话·晓晓（女声）」；t=24 双语字幕 + 真实耗时；**t=37 / t=40 大屏 overlay**（「退出大屏 / 课堂大屏·LIVE CAPTIONS / English·English lecture·14:55:04 / ·正在朗读」），t=43 已退出大屏并进入拍照页；t=49「13 行·中文→English·合计 1.7s / 朗读·English / 菠萝油 $12」；t=58 结尾卡。`.srt` 含「十几秒内」。
- **长版**：t=68 收听语言切换（「普通话·麦克风」字幕卡 + 音色「English·Aria(US 女声)」）；t=80 英文示例（音色 Aria + 旁白字幕「当前收听语言是 English，就用英文朗读」）；t=92 混说示例（「正在识别与翻译·中英混说」）；**t=100 / t=103 大屏 overlay 保持**（t=106 已退出并进入无障碍设置，字号 126%）；t=137 告示「6 行·English→中文·合计 1.7s」「Hackathon Workshop → 黑客马拉松工作坊」，t=140 / t=143「朗读·普通话」+「停止朗读」；t=146–160 架构卡；t=168 结尾卡。
- 抽帧时刻与字幕卡实际出现时刻相关：自动聆听会做静音断句，负载高时单段 ASR 约 5–13s（见 EVALUATION §7.2），所以「等待出现」的帧会看到识别中状态，这是真实行为的记录，不是摆拍。
- 两版视频的旁白文本、场景顺序与画面行为均由 `tools/record_demo.py` 的 `walkthrough_scenes()` / `short_scenes()` 定义，可复现。

## D. 真实使用测试（D2 计划，尚未进行）

- **状态（12-16）**：真人用户测试尚未进行；D2（12-17）计划邀请 3 位同学（含至少 1 位粤语母语者）用真实课堂 / 茶餐厅素材试用，记录将写入 `docs/USER_TEST.md`。
- 当前可用的替代证据（均为真实执行产物）：
  - 自动化端到端验收：`docs/E2E_REPORT.md`（`python tools/ui_e2e.py`，真实浏览器 + 假麦克风 + 真实模型，25/25 通过）；
  - 无障碍审计：`docs/A11Y_REPORT.md`（`python tools/a11y_audit.py`，6 视图 0 问题）；
  - 降级探针：`docs/DEGRADED_PROBES.md`（离线 / 无麦克风权限，真实浏览器拦截模拟）；
  - 端到端延迟与识别质量实测：`docs/EVALUATION.md`（含长尾与并发数据）。
- 不把自测写成真人测试；本文件与 README 不会出现未发生的用户测试数据。

## E. 录制方法

```powershell
# 前置：先启动服务（另开终端），确认 http://127.0.0.1:8000 可访问
python app.py

# 录制 1 分钟核心功能
python tools/record_demo.py --profile short --out H:\jianqiao\docs\demo\echoway-demo-60s.mp4 `
  --fake-mic H:\jianqiao\samples\wav\lecture_yue.wav --shots-dir H:\jianqiao\docs\screenshots\demo

# 录制 2–3 分钟完整流程
python tools/record_demo.py --profile walkthrough --out H:\jianqiao\docs\demo\echoway-walkthrough.mp4 `
  --fake-mic H:\jianqiao\samples\wav\lecture_yue.wav --shots-dir H:\jianqiao\docs\screenshots\demo
```

注意：
- `--out`、`--shots-dir`、`--fake-mic` 都传**绝对路径**。录制时 ffmpeg 在临时目录里工作，相对路径会导致找不到输出/假麦克风文件（假麦克风相对路径会静默变无声）。
- 录制对时序敏感：其他重型任务同时跑时，ASR 会明显变慢、字幕卡延后。正式录制前先跑 `python tools/record_demo.py --selftest` 自检，录制期间不要并行跑 E2E / 冒烟。
- 其他开关：`--selftest`（只合成不录）、`--keep-tmp`（保留临时目录）、`--headed`（有头 Chrome）、`--no-shots`。

## F. 文件与截图

- `docs/demo/echoway-walkthrough.mp4`（2:53，9.8MB）+ `.srt` + `.narration.json`
- `docs/demo/echoway-demo-60s.mp4`（1:01，3.5MB）+ `.srt` + `.narration.json`
- 录屏截图 `docs/screenshots/demo/`：`short-01-live.png`、`short-02-bigscreen.png`、`short-03-photo.png`；`walk-01-live.png`、`walk-02-en.png`、`walk-03-mixed.png`、`walk-04-bigscreen.png`、`walk-05-a11y.png`、`walk-06-menu.png`、`walk-07-notice.png`
- E2E 实拍截图：`docs/screenshots/01–09`；降级探针：`10–12`（见 [`DEGRADED_PROBES.md`](DEGRADED_PROBES.md)）
