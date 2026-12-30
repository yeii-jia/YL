# 改动记录 · Changelog

本文件按日期记录对 EchoWay 的实质改动。更完整的「读到了什么 → 为什么改 → 怎么验证 → 还没做什么」见 [`docs/IMPROVEMENT_LOG_20261228.md`](docs/IMPROVEMENT_LOG_20261228.md)。

## 2026-12-30

### 整合
- 将开放 PR #2（`yiyuezhixia-oss/YL:echoway-v07`，头 `320ab58`）与 12-29 的 `main` 做三方整合：接入课堂版 v0.2 的后台 / 笔记 / 常用句 / 设置页、浏览器朗读兜底、可选示例包、AI TTS 回退、状态 `verified`、`requirements.lock.txt`、`tests/testset` 与 `docs/COMMERCIAL.md`。
- 保留 12-28 的 `SecurityMiddleware` 访问边界、令牌输入与 CI 修复；解决 4 个冲突文件，补充令牌保护的示例加载、侧栏布局下的令牌条定位、README/API/环境变量口径。
- 默认值取舍：限流 180/min、缓存 600s、示例关闭；AI 缺省模型保留 `deepseek-v4-flash`，ASR 默认 `beam=5` 保留已验证配置。
- 本地验证：Python 52/52、前端 10/10、FastAPI 集成 12/12、Edge UI 烟测 17/17、链接 0 断链。完整 E2E / 冒烟 / testset 未在本机复跑。

### 复核修正
- 纠正 README 的证据口径：25 项 E2E / a11y / 降级探针 / 截图 / 录屏均标为 pre-v0.2 历史证据；旧 `tools/` 脚本明确标注未迁移到新 UI，新测试集单列为 v0.2 验收入口；更新当前链接审计为 25 文件 154 链接。
- 将 Python 支持范围修正为 **3.10–3.12**（`rapidocr-onnxruntime` 无 3.13 兼容 wheel）；`start.ps1` / `start.sh` 拒绝 3.13+ 并提示原因。
- 在历史 E2E / a11y / 探针 / 演示 / 验收 / 评测报告顶部加「旧版 UI / 历史」提示；`docs/COMMERCIAL.md` 说明仓库仍含演示资产、正式发布包需裁剪。
- 新增 [`docs/REVIEW_20261230.md`](docs/REVIEW_20261230.md) 记录仍未完成的旧脚本迁移、testset 复跑、重录与平台项目说明更新。

## 2026-12-29

### 发布
- 将 12-28 的修复与改进推送到 GitHub `main`，功能提交为 [`c892a71`](https://github.com/yeii-jia/YL/commit/c892a71e1fde7fcd1b2495191975dc55c369dcb4)（18 个文件），GitHub Actions CI 已通过。

## 2026-12-28

### 修复
- **修复主分支 CI 回归**：`server/tts.py` 不再在模块顶层硬导入 `edge_tts`；缺少该可选依赖时，模块可正常导入、`/api/health` 如实返回 `tts.ready=false`，真正合成返回可读的 `503 tts_unavailable`，且不做无意义的三次退避重试。新增回归测试。
- **修正 TTS 健康口径**：`/api/health` 的 `tts.ready` 从固定 `true` 改为反映 `edge-tts` 是否可用。

### 新增
- **API 访问边界**：移除 `allow_origins=["*"]`；默认只允许同源（局域网用 IP 打开也算同源），支持 `ECHOWAY_ALLOWED_ORIGINS` 显式白名单；带非法 `Origin` 的 POST 直接 `403`，并保留合法跨站预检与响应头。
- **每客户端令牌桶限流**：默认 `240/min`、突发 `60`，支持环境变量调整；超限返回 `429` 与 `Retry-After`。
- **可选访问令牌**：`ECHOWAY_ACCESS_TOKEN` 启用后，除 `/api/health` 外的 API 需带令牌；页面顶部出现令牌输入框，令牌只存 `sessionStorage`；拍照翻译读取缓存音频也改为带令牌 `fetch` 后播放。
- **测试与 CI**：新增 `tests/test_security.py`（12 项）与 1 项 TTS 缺依赖测试；CI 增加前端 ES Module 语法检查，更新过时的测试项数量标注。

### 文档
- 新增 [`docs/IMPROVEMENT_LOG_20261228.md`](docs/IMPROVEMENT_LOG_20261228.md)，记录仓库与选手平台的阅读结论、优先级、实施细节、验证结果和队长需在平台侧核对的口径。
- 更新 README 的环境变量、验证数字与安全说明，补全 `.env.example`、`docs/API.md`。
- 更新 `docs/CP3_SUBMISSION.md` 的提交前核对清单：纠正平台上传只收 JPG/PNG/WebP/PDF（不能直传 mp4），并补齐技术栈、视频链接可访问性与测试数字口径。
