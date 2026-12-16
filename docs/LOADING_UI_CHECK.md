# 首次启动「模型加载期」UI 行为检查

> 来源：2026-12-16 全新 venv 复现（见 `docs/EVALUATION.md §9.2`）时发现：`/api/health` 在 Whisper 模型仍下载/加载时就返回 `status=ok`、`asr.ready=false`，旧前端会误报「本地引擎 · 就绪」；此时点示例/麦克风会被服务端挂起等待（最多 240 秒）后报错。已修复并在本文件留证。

## 修复内容

- `web/js/engine.js`：按 `health.asr.ready / loading / error` 区分 `loading / ready / error` 三态；加载期右上角显示 **「本地引擎 · 模型加载中…」**（`data-state="loading"`）并弹一次「首次启动会先下载约 460MB」提示；就绪后自动变「本地引擎 · 就绪」并提示；加载失败显示「模型异常」与错误摘要。
- `web/js/live.js`：加载期拦截示例按钮、上传音频、自动/按住说话，提示稍候再试（不发必等待的 `/api/utterance`）；`web/js/photo.js` 的拍照翻译不依赖 Whisper，无需拦截。
- `server/asr.py`：启动日志明确提示「若本机无缓存会先从镜像下载约 460MB，首次可能需数分钟到十几分钟」。
- `README.md`、`docs/EVALUATION.md`：同步说明。

## 验证方式

`python tools/loading_ui_check.py --base-url http://127.0.0.1:8000`：用 Playwright 拦截 `/api/health` 模拟 `loading → ready → error` 三态（不等待真实下载），断言状态文案、提示与拦截行为。

## 实测输出（2026-12-16 16:21，本机）

```text
[PASS] 加载期状态显示「模型加载中…」且 data-state=loading — {'state': 'loading', 'text': '本地引擎 · 模型加载中…'}
[PASS] 加载期弹出提示（含首次下载约 460MB 说明） — 模型加载中 · 正在加载语音模型：首次启动会先下载约 460MB（可能数分钟到十几分钟）。就绪后可开始同传；期间「拍照翻译」与朗读可正常使用。
[PASS] 加载期示例被拦截：提示「模型加载中」且不发 ASR 请求 — utterance 请求 0->0, 卡片 0
[PASS] 就绪后自动恢复「本地引擎 · 就绪」并提示模型就绪 — {'state': 'ready', 'text': '本地引擎 · 就绪'}
[PASS] 模型加载失败显示「模型异常」并提示（不误报就绪） — {'state': 'offline', 'text': '本地引擎 · 模型异常'}

== 5/5 passed
```

同日 16:22 复跑完整 E2E：**25/25 通过**（`docs/E2E_REPORT.md`），加载期改动不影响既有流程。
