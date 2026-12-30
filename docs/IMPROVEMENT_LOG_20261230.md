# 2026-12-30 第二轮改进记录：整合 PR #2 课堂版（v0.2–v0.7）

> 本文记录第二轮「再试一次」时发现的开放 PR、三方合并过程、冲突取舍与验证结果。对应的整合提交以 `main` 历史为准（父提交：`88a33c8` 与 PR 头 `320ab58`）。平台私有状态仍待队长登录核对。

## 1. 发现了什么

- GitHub 上出现开放 PR [#2](https://github.com/yeii-jia/YL/pull/2)，来自分支 `yiyuezhixia-oss/YL:echoway-v07`，头提交 `320ab5875c996c4652f62f884596390fb21c3899`。标题为「EchoWay 全盘改造 v0.2-v0.7（12提交快照 b415270..eeef424，关联 yeii-jia/YL#1）」。
- 该 PR 基于旧主线 `b415270`（我们的 12-28/12-29 提交 `c892a71`、`88a33c8` 之前），27 个文件、约 +2012/−521。它的 CI 停在 `action_required`（fork 首次提交需审批），没有跑出可用结论。
- PR 的内容包括：课堂场景收口、首屏重构、课堂笔记 / 常用句 / 设置页、浏览器语音兜底、可选示例包、AI TTS 多模型回退、状态 verified 字段、`requirements.lock.txt`、34 例 API + 27 例 UI 的测试集、`docs/COMMERCIAL.md`。
- 直接合并会覆盖上一轮的 `edge-tts` 可选导入修复（PR 把 `import edge_tts` 放回顶层）、改写安全实现，且部分默认值未经本轮验证。因此没有直接采用 PR 分支文件，而是基于 `b415270`、`88a33c8`、`320ab58` 做本地三方合并，在我的 12-28 安全版之上整合产品改动。

## 2. 合并冲突与取舍

三方合并自动完成大部分文件，冲突集中在 4 个文件：

| 文件 | 取舍 |
|---|---|
| `server/app.py` | 保留我们的 `SecurityMiddleware`（同源 + Origin 拦截 + 可选令牌 + 令牌桶限流），不采用 PR 的 `CORSMiddleware + @app.middleware(_guard)`；保留 PR 的 `translate.status()`、TTS `status()`、`/api/examples`、示例开关、health 字段 |
| `server/tts.py` | 采用 PR 的 AI TTS 多模型链 + edge-tts 回退；恢复 `edge_tts` 可选导入、`tts_unavailable` 可读 503、缺依赖不重试；`status()` 同时给 `configured/ready/dependency_available/verified` |
| `web/js/photo.js` | 采用 PR 的逐行 `speakWithFallback` 浏览器兜底；整段缓存音频仍用 `fetchAudioBlob` 带令牌取回后播放 |
| `.env.example` | 两边配置合并为一份：访问边界、示例开关、OpenDev/AI 新旧变量、缓存、ASR、TTS |

其它必要的集成修正：

- **安全实现**：保留 12-28 的令牌页、`sessionStorage` 存储与 `X-EchoWay-Token`；PR 的示例接口也纳入令牌保护，`web/js/examples.js` 主动带令牌，令牌验证成功后刷新页面以重新加载示例。
- **布局**：PR 把 `.app` 改成侧边栏 + 主区的横向 flex；原在 `<header>` 与 `<main>` 之间的令牌条会变成侧栏/主区之外的第三列，因此移到 `<main>` 内、首屏提示之前。桌面和 390px 移动端实测均无横向溢出。
- **默认值取舍**：
  - 限流默认取 PR 的 `180/min`（突发仍 `60`）；缓存 TTL 采用 PR 的隐私收口，`AUDIO_TTL_SEC` 与 `TTS_CACHE_TTL_SEC` 默认 `600s`；
  - **AI 模型默认仍为已验证的 `deepseek-v4-flash`**，不采用 PR 的 `gpt-6.3-astra` 默认值；`ECHOWAY_AI_*` 可作为新名字，旧 `ECHOWAY_OPENDEV_*` 继续兼容；
  - **ASR 默认 `beam=5` 保持不变**，不采用 PR 未经本轮复测的贪心默认值；`ECHOWAY_ASR_BEAM_SIZE` 可自行调；
  - 示例发布版默认关闭（`ECHOWAY_EXAMPLES=0`），演示/验收设 `1`；README 的运行与 E2E 前置已同步；
  - PR 兼容的 `ECHOWAY_CORS_ORIGINS` 作为 `ECHOWAY_ALLOWED_ORIGINS` 的别名一起解析。
- **docs/README** 保留上一轮的安全、API 与记录文档，并补充 v0.2 定位、测试数（Python 52、前端 10）、示例开关、缓存与模型口径；新增 `docs/COMMERCIAL.md` 与 `tests/testset/README.md` 索引。

## 3. 验证结果（本地）

| 检查 | 结果 | 说明 |
|---|---|---|
| Python 单元测试（无 `edge_tts` 的轻量环境） | **52/52 通过** | 证明可选依赖修复保留；PR 修改的 CORS/示例/TTS 断言与我们的安全测试同时通过 |
| Python 单元测试（安装 FastAPI / edge-tts 的 venv） | **52/52 通过** | 同一命令 |
| 前端工具函数（Node 20） | **10/10 通过** | PR 新增浏览器语音包选择 1 项 |
| Python / JS 语法 | 通过 | `compileall`；Node `--input-type=module --check` 全部 `web/js/*.js` |
| 文档站内链接 | **0 断链** | 23 个文件、140 个链接 |
| 真实 FastAPI 路由集成烟测 | **12/12 通过** | Python 3.13 下用最小重型依赖桩导入真实 `server/app.py`；验证 health v0.2、`/api/examples` 令牌保护与示例挂载、401/403、static 新 UI |
| Edge headless UI 烟测 | **17/17 通过** | 真实新前端：6 个导航页切换、令牌填写/错误/成功、刷新后示例加载、无未捕获异常、桌面/390px 无横向溢出 |
| 完整 E2E / 冒烟 / `tests/testset` / AI TTS 实际调用 | **本轮未跑** | 本机 Python 3.13 缺 `rapidocr-onnxruntime`（要求 <3.13）、没有 ASR small 模型与 AI Key；不能把这些未执行项写成通过 |

## 4. 仍未解决 / 待办

1. **发布版 UI 已换新，但旧截图、录屏、`docs/E2E_REPORT.md`、`docs/A11Y_REPORT.md` 仍是旧 UI 的结果**：需要完整模型环境重新录制与复跑，才能作为新版本证据；旧报告不应被当作 v0.2 UI 的最新证据。
2. **真实用户测试仍为零**：不能因为 UI 与安全改善就写已完成。
3. **AI TTS 未用真实 Key 验证**：仅在默认关闭/回退路径下做了代码与状态验证。
4. **PR 头分支 CI 是 `action_required`**：本整合提交由 `main` 推送触发 CI，以 Actions 最新结果为准；fork 分支本身未改动。
5. **平台私有状态未代查**：技术栈、项目说明、检查点 3 / 正式提交状态仍需队长登录核对。

## 5. 相关记录

[12-28 改进记录](IMPROVEMENT_LOG_20261228.md) · [COMMERCIAL.md](COMMERCIAL.md) · [README](../README.md) · [CHANGELOG](../CHANGELOG.md)
