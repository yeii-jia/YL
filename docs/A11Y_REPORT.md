# 无障碍审计报告（自动）

> **历史报告（旧版 UI）**：2026-12-27 及以前生成，只覆盖旧版 3 视图；v0.2 新增笔记 / 常用句 / 设置页后需重跑，不能当作 v0.2 无障碍验收。当前执行脚本 `tools/a11y_audit.py` 仍只切换旧三视图。

> 由 `tools/a11y_audit.py` 生成 · http://127.0.0.1:8000 · 1440×900 桌面 + 390×844 移动端

## 汇总
- 桌面 `live`：问题项 0 · aria-live 区域 3 个 · 标题 [2, 2, 2, 2, 2, 2, 1]
- 桌面 `photo`：问题项 0 · aria-live 区域 2 个 · 标题 [1, 2, 3]
- 桌面 `about`：问题项 0 · aria-live 区域 2 个 · 标题 [1, 2, 2, 2, 2, 2, 2, 2]

## 桌面视图
### `live`（一路同声 EchoWay · 粤 · 普 · 英 实时同传与无障碍字幕）
- 未发现问题 ✓
- aria-live / role=log/status/alert：[('BUTTON', 'polite', None, 'engine-status'), ('SPAN', 'off', None, ''), ('DIV', 'polite', None, '')]
- 标题结构：[(2, '听到的语言'), (2, '我的收听语言'), (2, '说话'), (2, '示例课堂'), (2, '延迟仪表'), (2, '同传字幕'), (1, '让每一句话，都被听懂。')]

### `photo`（一路同声 EchoWay · 粤 · 普 · 英 实时同传与无障碍字幕）
- 未发现问题 ✓
- aria-live / role=log/status/alert：[('BUTTON', 'polite', None, 'engine-status'), ('DIV', 'polite', None, '')]
- 标题结构：[(1, '拍照翻译'), (2, '识别与译文'), (3, '选一张图片，逐行看懂它')]

### `about`（一路同声 EchoWay · 粤 · 普 · 英 实时同传与无障碍字幕）
- 未发现问题 ✓
- aria-live / role=log/status/alert：[('BUTTON', 'polite', None, 'engine-status'), ('DIV', 'polite', None, '')]
- 标题结构：[(1, '让每一种语言，\n都被听见，也被看见。'), (2, '为谁解决什么问题'), (2, '三种模态，共用一条管线'), (2, '真实模型与数据'), (2, '隐私与本地处理'), (2, '键盘与快捷操作'), (2, '延迟与设计取舍'), (2, '队伍「一路」· 赛道四')]

## 键盘
- Tab 可达焦点（去重后前 25）：25 个
  - `BUTTON` font-minus 「缩小字幕字号（当前 112%）」 30×30
  - `BUTTON` font-plus 「放大字幕字号（当前 112%）」 30×30
  - `BUTTON` contrast-toggle 「高对比模式」 30×30
  - `BUTTON` engine-status 「本地引擎就绪，点击重新检测」 121×34
  - `BUTTON` bigscreen-btn 「课堂大屏」 106×36
  - `BUTTON`  「自动」 80×34
  - `BUTTON`  「粤语」 80×34
  - `BUTTON`  「普通话」 80×34
  - `BUTTON`  「English」 80×34
  - `BUTTON`  「粤语」 109×34
  - `BUTTON`  「普通话」 109×34
  - `BUTTON`  「English」 109×34
- 焦点样式：{'outlineStyle': 'solid', 'outlineWidth': '2px', 'outlineColor': 'rgb(255, 200, 87)'}

## 移动端 390×844
### `live`
- 未发现问题 ✓
- 横向溢出：scrollWidth 390 / innerW 390

### `photo`
- 未发现问题 ✓
- 横向溢出：scrollWidth 390 / innerW 390

### `about`
- 未发现问题 ✓
- 横向溢出：scrollWidth 390 / innerW 390

_说明：对比度按计算样式的文字颜色与祖先背景色估算。渐变文字（background-clip:text，color 为 transparent）已自动跳过并计为人工复核项：桌面 live/photo/about 分别跳过 1/0/1 处；文字落在渐变/图片背景上的元素跳过 60/23/120 处。以上两类实际对比度需人工目视复核（主按钮为深色字/金色渐变底、标题为金色渐变字，目视清晰可读）。_
