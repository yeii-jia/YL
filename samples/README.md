# 示例素材（samples/）

> 全部素材由 `samples/gen_samples.py` 真实生成：音频来自 **edge-tts 神经语音**（微软 Edge Neural TTS），图片由 **PIL** 绘制。重新生成：`python samples/gen_samples.py --force`（需联网调用 edge-tts）。

## 音频示例（MP3 + 16kHz/16-bit 单声道 WAV）

| 文件 | 音色 | 时长 | 用途 |
|---|---|---|---|
| `lecture_yue.mp3` / `wav/lecture_yue.wav` | 粤语 · 云龙（男声，zh-HK）（`zh-HK-WanLungNeural`） | 12.2s | 任务 A · 课堂同传（粤语讲师） / 任务 B · 粤→英 面对面 |
| `lecture_zh.mp3` / `wav/lecture_zh.wav` | 普通话 · 晓晓（女声，zh-CN）（`zh-CN-XiaoxiaoNeural`） | 10.1s | 任务 A · 课堂同传（普通话讲师） / 普通话→英文 |
| `lecture_en.mp3` / `wav/lecture_en.wav` | English · Aria（US 女声）（`en-US-AriaNeural`） | 11.9s | 任务 A · 课堂同传（英文讲师） / English→中文 |
| `lecture_mixed.mp3` / `wav/lecture_mixed.wav` | 粤语 · 云龙（男声，zh-HK）夹英文术语（`zh-HK-WanLungNeural`） | 11.3s | 任务 A · 混说同传（验证中英混说识别与术语保留） |

### 文字稿

**粤语课堂片段** — `lecture_yue.mp3`（zh-HK-WanLungNeural）

> 各位同学早晨，欢迎嚟到今日嘅 AI 课堂。今日我哋会一齐研究，点样用语音同图像，帮大家跨越语言嘅障碍。

- 预期语言：yue（Whisper 通常检测为 zh）

**普通话课堂片段** — `lecture_zh.mp3`（zh-CN-XiaoxiaoNeural）

> 大家好，欢迎来到今天的课堂。接下来我们会一起学习，如何用人工智能帮助同学们跨越语言的障碍。

- 预期语言：zh

**English lecture clip** — `lecture_en.mp3`（en-US-AriaNeural）

> Good morning everyone, and welcome to today's workshop. In this session, we will explore how voice and vision models can help students follow a multilingual class.

- 预期语言：en

**粤语 + 英文术语混说片段** — `lecture_mixed.mp3`（zh-HK-WanLungNeural）

> 今日我哋会讲下 large language model 嘅应用，同埋点样做 real-time translation，帮同学更轻松咁跟上课堂。希望大家会钟意。

- 预期语言：mixed（粤语为主，夹英文术语）

`wav/` 下是与 MP3 等长的 **16-bit PCM · 16kHz · 单声道** WAV，用于浏览器「假麦克风」/上传测试（`--use-fake-device-for-media-stream --use-file-for-fake-audio-capture=...wav` 或直接上传）。

## 图片示例

| 文件 | 说明 | 预期 OCR 文本（8 行菜名/价格或 4 行告示） |
|---|---|---|
| `menu_zh.png` | 港式茶餐厅中文菜单「茶餐厅 · 是日精选」，暖色纸张质感，8 个菜名 + 港币价格 | 菠萝油 $12 / 丝袜奶茶 $18 / 干炒牛河 $48 / 鲜虾云吞面 $42 / 冻柠茶 $20 / 西多士 $28 / 叉烧饭 $45 / 是日例汤 $15 |
| `notice_en.png` | 英文活动告示 / 幻灯片「Hackathon Workshop — Building Multilingual Voice Agents」 | Hackathon Workshop / Building Multilingual Voice Agents / Friday 3:00 PM · Room 301, Academic Building / Open to all students. Bring your laptop and your curiosity. |

图片用于拍照翻译（`POST /api/image/translate`）：本机 RapidOCR 检测 + 识别，再逐行翻译并 TTS 朗读。

## 重新生成

```powershell
python samples/gen_samples.py            # 音频已存在则跳过，图片始终重绘
python samples/gen_samples.py --force    # 全部重新合成（调用 edge-tts，需联网）
python samples/gen_samples.py --only image
```

依赖：`edge-tts`、`imageio-ffmpeg`（自带 ffmpeg）、`pillow`、`numpy`。
