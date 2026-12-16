# EchoWay E2E 验收报告

- 时间：2026-12-16 16:22:48
- 目标：http://127.0.0.1:8000
- 结果：**25/25 通过**（全部通过）

| 编号 | 检查项 | 结果 | 证据 |
|---|---|---|---|
| A3 | engine-status 变为 ready | ✅ PASS | 本地引擎 · 就绪 |
| A1 | 三视图 tab 存在 | ✅ PASS | tab-live/tab-photo/tab-about |
| B0 | 粤语示例按钮存在 | ✅ PASS |  |
| B1 | 粤语示例 → 中文原文 + 英文译文字幕 | ✅ PASS | 14.7s; count=1 text="yone. Welcome to today's AI class. Today, we will explore together how to use speech and images to help everyone overcome language barriers.\nASR 9.3s\n·\nMT 缓存\n·\nTTS 5.0s\n·\n端到端 14.3s" |
| B7 | localStorage 写入会话历史 | ✅ PASS | localStorage bytes=1311 |
| B2 | English 示例 → 英文原文 + 中文译文 | ✅ PASS | count=2 text='xplore how voice and vision models can help students follow a multilingual class.\n\n中文\n大家好，早上好！欢迎参加今天的研讨会。在本节课中，我们将探讨语音和视觉模型如何帮助学生跟上多语种课堂的进度。\nASR 7.0s\n·\nMT 缓存\n·\nTTS 4.4s\n·\n端到端 11.4s' |
| B4 | 自动/按住说话模式可切换 | ✅ PASS | ptt pressed=true |
| B3 | 音色与语速控件存在 | ✅ PASS |  |
| B6 | 延迟仪表显示耗时 | ✅ PASS |  |
| D1 | 大屏模式展示字幕 | ✅ PASS | visible=True text='一路同声 EchoWay\n课堂大屏 · LIVE CAPTIONS\nLIVE\n最新一句\nEsc\n退出大屏\n粤\n各位同学早晨,欢迎来到今天的 AI 课堂。今天我们' |
| D1b | Esc/关闭按钮可退出大屏 | ✅ PASS | still_open=False |
| D2a | 字号 + 增大字幕字号 | ✅ PASS | 17.92px -> 20.16px |
| D2b | 高对比模式切换生效 | ✅ PASS | '\|\|default' -> 'high-contrast\|high-contrast\|high-contrast' |
| D3 | 字幕区 aria-live/role | ✅ PASS | aria-live=polite role=log |
| C0 | 拍照翻译示例按钮存在 | ✅ PASS |  |
| C1 | 中文菜单示例：OCR ≥4 行 + 英文译文 | ✅ PASS | 17.6s; lines=13 text='N\nSoup of the Day $15\n12\n\n热饮·冻饮·外卖自取\n\nEN\nHot Drinks • Cold Drinks • Takeout Pick-up\n13\n\n货币单位：港币HKD\n\nEN\nCurrency Unit: Hong Kong Dollar (HKD)' |
| C2 | 英文告示示例：旧结果清空 + 中文译文 | ✅ PASS | lines=6 text=' curiosity.\n\n中文\n面向所有学生。请携带笔记本电脑，并带着好奇心前来。\n06\n\nEchoWay · Voice & Multimodal Track · Light refreshments provided\n\n中文\nEchoWay · 语音与多模态赛道 · 提供茶点'; stale_old=False |
| C3 | 「朗读全部」按钮存在 | ✅ PASS |  |
| C4 | 上传图片入口存在 | ✅ PASS |  |
| E1 | 导出笔记触发下载且内容非空 | ✅ PASS | name=echoway-captions.txt bytes=847 head='# 一路同声 EchoWay · 同传笔记\n\n- 导出时间：2026-12-16 16:22:43\n- 记录句数：2 句\n- 我的收听语言：普通话（普通话 · ' |
| E2 | 清空按钮清空字幕 | ✅ PASS | cards 2->0; text_len 577->0 |
| G1 | 关于页含项目说明/模型/隐私/GitHub | ✅ PASS | len=2703 |
| D5 | 移动端 390×844 无横向溢出 | ✅ PASS | scrollWidth=390 innerWidth=390 |
| F4 | 无未捕获页面异常 | ✅ PASS | none |
| F4b | E2E 期间无 5xx 响应 | ✅ PASS | none |

## 备注

- latency_caption=14.72s

## 截图

- `docs\screenshots\01-home-live.png`
- `docs\screenshots\02-live-yue-en.png`
- `docs\screenshots\03-live-en-zh.png`
- `docs\screenshots\04-bigscreen.png`
- `docs\screenshots\05-high-contrast.png`
- `docs\screenshots\06-photo-menu.png`
- `docs\screenshots\07-photo-notice.png`
- `docs\screenshots\08-about.png`
- `docs\screenshots\09-mobile.png`
- `docs\screenshots\10-offline-state.png`
- `docs\screenshots\11-offline-sample-error.png`
- `docs\screenshots\12-mic-denied.png`
