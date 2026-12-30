# 2026-12-28 改进记录：读仓库与选手平台后的整改

> 状态：**已于 2026-12-29 推送到 GitHub `main`（功能提交 `c892a71`，GitHub Actions CI 通过）**。本文区分「已实测」「公开信息」「仍待队长在平台核对」，不把未做的事情写成完成。
>
> 后续：2026-12-30 已把 PR #2 课堂版整合进 `main`，限流默认值、缓存 TTL、示例开关与前端页面结构已有调整，最新状态见 [`IMPROVEMENT_LOG_20261230.md`](IMPROVEMENT_LOG_20261230.md)。

## 1. 这次读了什么

| 对象 | 读到的范围 |
|---|---|
| 第一个项目 [`yeii-jia/YL`](https://github.com/yeii-jia/YL) | `main` 分支（抓取时 HEAD `b4152700`）；README、`docs/PLATFORM_UPDATE_1227.md`、`docs/CP3_SUBMISSION.md`、`docs/E2E_REPORT.md`、`docs/API.md`、`.github/workflows/ci.yml`、`server/app.py`、`server/config.py`、`server/tts.py`、`tests/test_core.py` 以及前端 `api.js / engine.js / live.js / photo.js` 等 |
| 选手平台 [`app.nexushk.tech/#/project`](https://app.nexushk.tech/#/project) | 公开页面壳、`app.js` 中项目页/检查点/正式提交/每周体检逻辑、`/api/options`、`/api/news`、`/api/me`（未登录） |
| 公开协作信息 | GitHub 仓库最新 Actions 运行记录、公开 issue #1「更改」的审查摘要、最近提交记录 |

**边界说明**：选手平台的项目页需要队伍登录，我没有用任何账号登录，也没有读取队伍私有的提交/体检状态。下面有关平台的结论来自公开前端代码与公开接口；队伍真实状态需队长登录平台复核。公开 issue #1 作为「审查意见线索」阅读，不把它当作已核实的结论；其中提到的本地提交并未出现在远端 `main`，本次改动是在当前主分支上独立实现的。

## 2. 读到的问题与改进优先级

### P0：主分支 CI 是红的（已修）

- GitHub Actions 最近两次运行（12-25、12-27）均为 `failure`。本地复现报错是 `tests/test_core.py` 收集阶段 `ModuleNotFoundError: No module named 'edge_tts'`：CI 只装轻量 `requests`，而 `server/tts.py` 在顶层硬导入了 `edge_tts`。
- 这不只是 CI 装饰问题：`tts.ready` 在 `/api/health` 里固定返回 `true`，用户看不出朗读依赖缺失；单测也无法在轻量环境里验证重试逻辑。
- 改法：模块导入时把 `edge_tts` 视为可选依赖；缺依赖时单测/仅 ASR+翻译路径不受影响，合成入口给出 `503 tts_unavailable` 与安装命令，不进行三次无意义重试。

### P0：API 访问边界不足（已补）

- 主分支仍是 `CORSMiddleware(allow_origins=["*"])`，没有 Origin 拦截、限流或访问令牌。任意网页都可以在用户浏览器里尝试调用本机 `127.0.0.1:8000` 的耗算力接口；CORS 只阻止读取响应，不能阻止简单的跨站表单 POST 被执行。
- 公开审查 issue #1 也把「CORS 收紧、可选令牌、限流、依赖锁定」列为待办；这些修复未进入远端 `main`。
- 改法：默认同源、显式来源白名单、恶意 Origin 业务处理前 `403`、每客户端令牌桶 `429`、可选 `ECHOWAY_ACCESS_TOKEN`（带页面输入框，只存 `sessionStorage`）。

### P1：材料口径与平台规则需要队长核对（文档已提示，平台侧未改）

- 平台检查点 3 的「完整可体验」可提交 2–3 分钟完整录屏或在线 Demo；通过后还要在项目页点「正式提交」，之后作品锁定、撤回次数有限。当前仓库的页面是**静态展示页，不是真实应用在线 Demo**，这一点项目文档已多次如实说明。
- 平台「作品信息 → 上传文件」的 `accept` 只允许 `image/jpeg, image/png, image/webp, application/pdf`（最多 6 个、单个 10MB），**不接受 mp4**。而本仓库 `CP3_SUBMISSION.md` 原来写着可上传 `echoway-walkthrough.mp4`，容易导致提交时才发现格式不符；本次已改为指导使用 `video_url` 链接，并提醒先用未登录浏览器验证可播放。
- 平台 `/api/news` 当前公开公告主要涉及「按赛道做即可」和 AI 影像新赛道；`/api/me` 显示未登录无法读取团队状态。**没有发现平台新增了会改变本项目路线的公开规则。**
- 公开审查指出「官网项目介绍写 React Native + Monorepo，仓库实际 Python FastAPI + 原生 JS」。合理的技术栈口径应统一为：
  `Python 3.12 / FastAPI / 原生 HTML + CSS + ES Modules / faster-whisper / RapidOCR / OpenDev 大模型 / edge-tts`；
  **不是 React Native，也不是 Monorepo**。平台项目说明需队长登录后核对修改，这份仓库改动无法代改平台。

### P1：延迟与真实用户验证仍是硬短板（本轮不冒险硬改）

- 12-27 已把朗读移出字幕关键路径，冷字幕上屏均 8.9s、目标 ≤3.5s，瓶颈仍是纯 CPU 批处理 ASR。真正的流式/增量 ASR 涉及模型管线与前端状态机大改，本轮不声称完成。
- 真实用户测试仍无数据；需要用真实课堂/听障用户验证，不能用更多单元测试替代。

### P2：后续可做

- 用真实用户完成至少一次受控试用并记录；补充可公网访问的轻量在线 Demo（或明确只在材料中提交录屏）；流式 ASR、GPU 基准、依赖锁文件与可复现的 Python 3.12 环境。以上未在本次改动中实施。

## 3. 本次具体改动

### 3.1 TTS 缺依赖可读降级

- [`server/tts.py`](../server/tts.py)：`edge_tts` 改为可选导入；新增 `dependency_available()`；`_synth_once` 缺依赖抛 `TTSError(code="tts_unavailable", status=503)`；`synthesize` 遇此错误不重试并保留状态码。
- [`server/app.py`](../server/app.py)：`/api/health` 的 `tts.ready` 使用 `dependency_available()`。
- [`tests/test_core.py`](../tests/test_core.py)：新增缺少依赖时不退避、错误可读的回归测试。

### 3.2 同源、访问令牌、限流

- 新增 [`server/security.py`](../server/security.py)：
  - 只拦截 `/api/*`，静态页面不受影响；
  - 没有 `Origin` 的脚本调用允许；
  - `Origin` 等于 `scheme://Host` 或命中 `ECHOWAY_ALLOWED_ORIGINS` 才允许；否则 `403 origin_not_allowed`；
  - 合法来源的 CORS 预检返回 `204`，实际响应带 `Access-Control-Allow-Origin` 与 `Vary: Origin`，并暴露 TTS 自定义响应头；
  - 令牌优先 `X-EchoWay-Token`，也支持 `Authorization: Bearer …`；`/api/health` 保持公开以便页面显示输入框，其余 API 缺失/错误分别返回 `401 auth_required` / `invalid_token`；
  - `RateLimiter` 为线程安全的每客户端令牌桶，默认 240/min、突发 60；超限 `429 rate_limited` + `Retry-After`；`0` 可关闭。
- [`server/config.py`](../server/config.py) + [`server/app.py`](../server/app.py)：新增环境变量并替换原全开 CORS 中间件；`/api/health` 增加 `auth.required/ok`。
- 前端：
  - [`web/js/api.js`](../web/js/api.js)：从 `sessionStorage` 读取令牌并给 JSON / multipart / TTS 请求加头；新增带令牌读取音频 Blob 的 `fetchAudioBlob`；
  - [`web/js/engine.js`](../web/js/engine.js)：根据 health 的 `auth` 显示/隐藏令牌条，提交后重新验证；
  - [`web/index.html`](../web/index.html) + [`web/styles.css`](../web/styles.css)：页面顶部增加令牌表单，移动端换行适配；
  - [`web/js/photo.js`](../web/js/photo.js)：「朗读全部」不再直接用不能带头的 `<audio src>` 访问 `/api/audio/{id}`，改为带令牌 `fetch` 后播放 Blob。
- 新增 [`tests/test_security.py`](../tests/test_security.py)：12 项，覆盖同源、非法来源、预检、合法白名单、脚本无 Origin、令牌缺失/错误/两种正确头、429 + Retry-After、静态资源旁路、限流补充与客户端隔离。

### 3.3 工程与文档

- [`.github/workflows/ci.yml`](../.github/workflows/ci.yml)：更新单测数量标注；新增所有 `web/js/*.js` 的 ES Module 语法检查。
- [`README.md`](../README.md)：补环境变量、安全说明、当前测试数字与文档索引。
- [`.env.example`](../.env.example)、[`docs/API.md`](../docs/API.md)：补访问边界说明与 health/auth 字段。
- [`docs/CP3_SUBMISSION.md`](CP3_SUBMISSION.md)：补 12-28 状态与提交前核对清单；纠正「mp4 可作为平台上传文件」的旧说明（平台只收 JPG/PNG/WebP/PDF），并提醒技术栈口径与远端 CI 数字。
- [`CHANGELOG.md`](../CHANGELOG.md) 与本文：保存本次改动记录。

## 4. 验证结果（本地）

| 检查 | 结果 | 执行方式 / 备注 |
|---|---|---|
| Python 单元测试（轻量系统环境，无 `edge_tts`、有 `requests`） | **52/52 通过** | `python -m unittest discover -s tests -p "test_*.py"`；证明修复了原来的收集阶段失败，并覆盖新安全逻辑 |
| Python 单元测试（项目 `.venv`，有 FastAPI/edge-tts 等） | **52/52 通过** | 同一命令；测试数 40 + 12 |
| 前端工具函数 | **9/9 通过** | `node tests/test_web_utils.mjs` |
| Python 语法 | 通过 | `python -m compileall -q app.py server tools tests` |
| 前端 ES Module 语法 | 通过 | Node 20 对修改过的模块逐一 `--input-type=module --check` |
| 文档站内链接 | 0 断链 | `python tools/link_audit.py`（本地 PowerShell 需 `PYTHONIOENCODING=utf-8` 才能打印勾号） |
| HTTP 层访问边界烟测 | **9/9 通过** | 临时 FastAPI 服务加载真实 `SecurityMiddleware` 与真实 `web/`；实测 health 公开、无/错令牌 401、X 头与 Bearer 均 200、恶意 Origin POST/预检 403、同源预检 204 + ACAO、静态页 200 |
| 令牌输入界面烟测（Edge headless） | **9/9 通过** | Playwright 驱动真实 Edge 打开真实前端资产 + 上述临时服务：无令牌显示横幅、错误令牌提示、正确令牌隐藏、令牌只进 `sessionStorage`、带令牌 POST 成功、无未捕获异常、390px 无横向溢出（`scrollWidth=390`） |
| 真实 FastAPI 路由集成 | **9/9 通过** | 在 Python 3.13 下用最小模型依赖桩导入真实 `server/app.py`，实测 health/auth、无/错/对令牌、恶意 Origin 与静态页；缺 `edge-tts` 时 health 如实 `ready=false` |
| 远端 CI | **通过**（功能提交 `c892a71`，run 52516579424） | 2026-12-29 推送后 GitHub Actions 成功；随后仅更新本文档状态的提交也会触发 CI，以 Actions 最新运行结果为准 |
| 全量 E2E / 冒烟 / 模型延迟 | 本轮未重跑 | 本机只有 Python 3.13，`rapidocr-onnxruntime` 当前 wheel 要求 <3.13，无法装齐原项目 OCR 依赖；本轮改动不触碰 ASR/翻译/OCR 主链路，完整复跑仍应在 README 要求的 Python 3.12 环境执行 |

## 5. 还没做 / 仍需注意

1. **已推送**：2026-12-29 已以功能提交 `c892a71` 推送到 `main`，GitHub Actions CI 通过；随后更新的记录提交仍会触发 CI。不要用空提交刷协作指标。
2. **平台私有状态未核对**：当前团队检查点 3 是否通过、是否已经点「正式提交」、官网项目说明的技术栈与测试数字是否已更正，均需队长登录平台确认。
3. **真实用户测试仍为零**：这是 CP3 体检反馈中的核心缺口，不能用本轮工程修复代替。
4. **流式 ASR 未实现**：字幕冷均 8.9s 的瓶颈与已如实披露的限制不变。
5. **依赖锁定未新增**：审查提到的 `requirements.lock.txt` 未在本轮加入；若要加，应在目标 Python 3.12 的干净环境生成并复跑安装。
6. **公网暴露**：默认只监听 `127.0.0.1`；如为了在线 Demo 暴露到公网，除了设置强随机 `ECHOWAY_ACCESS_TOKEN`，还应使用 HTTPS 反向代理并限制上传大小/网络访问，当前改动不是完整的公网加固方案。

## 6. 建议队长在平台侧立即做的三件事

1. 修改官网/平台项目介绍中的技术栈与测试数字，写清「静态展示页 ≠ 在线真实 Demo」，与 README 完全一致。
2. 登录平台核对检查点 3 与正式提交状态；如仍待审核则按平台要求补材料，不要宣称已通过/已提交。
3. 找 1–2 位真实用户完成最小测试并记录；同时安排至少一位真人队友做一件可核验的真实提交（代码、文档、UX 走查或用户测试记录均可）。
