# -*- coding: utf-8 -*-
"""EchoWay 单元测试（纯逻辑，无网络 / 无模型 / 无浏览器，秒级可跑）。

覆盖：
- server/config.py：音色表契约、语速规范化、上限与环境变量解析
- server/audio_store.py：内存音频缓存（往返 / 容量淘汰 / TTL 过期 / 并发写读）
- server/translate.py：语言归一、语言粗判、切块、缓存命中、离线失败的可读报错、
  批量翻译部分失败不拖垮整体、提供方顺序与本地回退状态
- server/tts.py：重试次数与指数退避（mock 掉网络，验证前两次失败、第三次成功及全失败抛错）

运行：python -m unittest discover -s tests -p "test_*.py" -v
（GitHub Actions CI 与本地均可直接跑；不安装 heavy 依赖，只需 requests。）
"""
from __future__ import annotations

import os
import sys
import threading
import time
import unittest
import asyncio
from pathlib import Path
from unittest import mock

# 导入前设置：跳过 Hugging Face 探测（不访问网络）、默认不启用本地回退
os.environ.setdefault("ECHOWAY_SKIP_NET_PROBE", "1")
os.environ["ECHOWAY_LOCAL_MT"] = ""

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server import audio_store, config, translate, tts  # noqa: E402


class ConfigTest(unittest.TestCase):
    def test_voice_contract(self):
        self.assertEqual(len(config.VOICES), 7)
        ids = [v["id"] for v in config.VOICES]
        self.assertEqual(len(ids), len(set(ids)), "音色 id 不应重复")
        self.assertEqual(set(config.LANG_LABEL), {"yue", "zh", "en"})
        self.assertEqual(set(config.DEFAULT_VOICE), {"yue", "zh", "en"})
        for lang, voice_id in config.DEFAULT_VOICE.items():
            self.assertIn(voice_id, ids, f"{lang} 默认音色必须在音色表中")
            self.assertEqual(config.VOICE_MAP[voice_id]["lang"], lang)
        for v in config.VOICES:
            self.assertTrue(v["label"].strip())
            self.assertIn(v["lang"], config.LANG_LABEL)

    def test_default_voice_fallback(self):
        self.assertEqual(config.default_voice("yue"), "zh-HK-HiuGaaiNeural")
        self.assertEqual(config.default_voice("zh"), "zh-CN-XiaoxiaoNeural")
        self.assertEqual(config.default_voice("en"), "en-US-AriaNeural")
        self.assertEqual(config.default_voice("ja"), config.DEFAULT_VOICE["en"])

    def test_normalize_rate(self):
        cases = {
            None: "+0%",
            "": "+0%",
            "abc": "+0%",
            "0%": "+0%",
            "+10%": "+10%",
            "-5%": "-5%",
            "7%": "+7%",
            " 7 %": "+7%",
            "30%": "+20%",
            "-99%": "-20%",
            "999999999999999999999%": "+20%",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(config.normalize_rate(raw), expected)

    def test_limits_contract(self):
        self.assertEqual(config.MAX_AUDIO_MB, 25)
        self.assertEqual(config.MAX_IMAGE_MB, 12)
        self.assertEqual(config.MAX_TEXT_CHARS, 1000)
        self.assertEqual(config.MAX_AUDIO_BYTES, 25 * 1024 * 1024)
        self.assertEqual(config.MAX_IMAGE_BYTES, 12 * 1024 * 1024)
        self.assertLessEqual(config.AUDIO_TTL_SEC, 900, "v0.2 隐私收口：TTS 音频内存缓存默认不超过 15 分钟")
        self.assertNotIn("*", config.CORS_ORIGINS, "CORS 禁止通配")
        self.assertFalse(config.EXAMPLES_ENABLED, "正式版默认不带示例")
        self.assertGreaterEqual(config.AUDIO_CACHE_MAX, 1)

    def test_env_parsers(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ECHOWAY_TEST_INT_X", None)
            self.assertEqual(config._env_int("ECHOWAY_TEST_INT_X", 7), 7)
        with mock.patch.dict(os.environ, {"ECHOWAY_TEST_INT_X": "12"}):
            self.assertEqual(config._env_int("ECHOWAY_TEST_INT_X", 7), 12)
        with mock.patch.dict(os.environ, {"ECHOWAY_TEST_INT_X": "not-an-int"}):
            self.assertEqual(config._env_int("ECHOWAY_TEST_INT_X", 7), 7)
        for raw, expected in [("0", False), ("false", False), ("off", False), ("no", False),
                              ("1", True), ("true", True), ("on", True), ("yes", True)]:
            with self.subTest(raw=raw):
                with mock.patch.dict(os.environ, {"ECHOWAY_TEST_BOOL_X": raw}):
                    self.assertEqual(config._env_bool("ECHOWAY_TEST_BOOL_X", None), expected)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ECHOWAY_TEST_BOOL_X", None)
            self.assertTrue(config._env_bool("ECHOWAY_TEST_BOOL_X", True))
            self.assertFalse(config._env_bool("ECHOWAY_TEST_BOOL_X", False))


class AudioStoreTest(unittest.TestCase):
    def test_roundtrip_and_prefix(self):
        store = audio_store.AudioStore(60, 10)
        item_id = store.put(b"RIFF-fake-audio")
        self.assertTrue(item_id.startswith("u_"))
        self.assertEqual(store.get(item_id), b"RIFF-fake-audio")
        item_id2 = store.put(b"img-audio", prefix="i_")
        self.assertTrue(item_id2.startswith("i_"))
        self.assertNotEqual(item_id, item_id2)

    def test_empty_rejected(self):
        store = audio_store.AudioStore(60, 10)
        with self.assertRaises(ValueError):
            store.put(b"")
        with self.assertRaises(ValueError):
            store.put(b"", prefix="i_")

    def test_missing_raises(self):
        store = audio_store.AudioStore(60, 10)
        with self.assertRaises(audio_store.AudioNotFound):
            store.get("u_000000")

    def test_capacity_eviction(self):
        store = audio_store.AudioStore(60, 3)
        ids = [store.put(f"a{i}".encode()) for i in range(4)]
        self.assertEqual(store.stats()["items"], 3)
        with self.assertRaises(audio_store.AudioNotFound):
            store.get(ids[0])
        for item_id in ids[1:]:
            self.assertEqual(store.get(item_id), f"a{ids.index(item_id)}".encode())

    def test_ttl_expiry(self):
        store = audio_store.AudioStore(0.05, 10)
        item_id = store.put(b"short-lived")
        self.assertEqual(store.get(item_id), b"short-lived")
        time.sleep(0.09)
        with self.assertRaises(audio_store.AudioNotFound):
            store.get(item_id)
        self.assertEqual(store.stats()["items"], 0)

    def test_stats_shape(self):
        store = audio_store.AudioStore(1200, 400)
        st = store.stats()
        self.assertEqual(set(st), {"items", "ttl_sec", "max_items"})
        self.assertEqual(st["ttl_sec"], 1200)
        self.assertEqual(st["max_items"], 400)
        self.assertEqual(st["items"], 0)
        self.assertGreaterEqual(audio_store.store.stats()["items"], 0)

    def test_concurrent_puts(self):
        store = audio_store.AudioStore(60, 200)
        ids: list[str] = []
        lock = threading.Lock()

        def worker(i: int) -> None:
            item_id = store.put(f"payload-{i}".encode())
            with lock:
                ids.append(item_id)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(40)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(ids), 40)
        self.assertEqual(len(set(ids)), 40)
        for i, item_id in enumerate(ids):
            self.assertTrue(store.get(item_id).startswith(b"payload-"))
        self.assertEqual(store.stats()["items"], 40)


class TranslateHelpersTest(unittest.TestCase):
    def setUp(self):
        self._patches = [
            mock.patch.object(config, "TRANSLATE_PROVIDER", "mymemory"),
            mock.patch.object(config, "LOCAL_TRANSLATE", "off"),
            mock.patch.object(config, "OPENDEV_API_KEY", ""),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()

    def test_canonical_lang(self):
        self.assertEqual(translate.canonical_lang("yue"), "zh")
        self.assertEqual(translate.canonical_lang("zh"), "zh")
        self.assertEqual(translate.canonical_lang("en"), "en")
        self.assertEqual(translate.canonical_lang("ja"), "ja")

    def test_detect_lang(self):
        self.assertEqual(translate.detect_lang("你好，今天讲大模型"), "zh")
        self.assertEqual(translate.detect_lang("Hello everyone, welcome"), "en")
        self.assertEqual(translate.detect_lang(""), "en")
        self.assertEqual(translate.detect_lang("12345"), "en")
        self.assertEqual(translate.detect_lang("我想吃饭"), "zh")

    def test_detect_line_lang(self):
        self.assertEqual(translate.detect_line_lang("菠萝油 $12"), "zh")
        self.assertEqual(translate.detect_line_lang("Pineapple Bun with Butter $12"), "en")
        self.assertEqual(translate.detect_line_lang("$12"), "neutral")
        self.assertEqual(translate.detect_line_lang("中文abc"), "zh")
        self.assertEqual(translate.detect_line_lang("Hello 你好"), "en")
        self.assertEqual(translate.detect_line_lang(""), "neutral")

    def test_split_chunks_empty_and_short(self):
        self.assertEqual(translate.split_chunks(""), [])
        self.assertEqual(translate.split_chunks("   "), [])
        self.assertEqual(translate.split_chunks("Hello world"), ["Hello world"])

    def test_split_chunks_respects_byte_limit(self):
        text = "第一句话比较长一些。第二句话也比较长一些。第三句话同样比较长一些。第四句。"
        chunks = translate.split_chunks(text, max_bytes=30)
        self.assertGreaterEqual(len(chunks), 2)
        for chunk in chunks:
            self.assertLessEqual(len(chunk.encode("utf-8")), 30, chunk)
        self.assertIn("第一句话比较长一些。", "".join(chunks))

    def test_hard_split_without_punctuation(self):
        text = "a" * 100
        chunks = translate.split_chunks(text, max_bytes=30)
        self.assertEqual([len(c) for c in chunks], [30, 30, 30, 10])
        self.assertEqual("".join(chunks), text)

    def test_passthrough_same_family(self):
        for src, tgt, text in [("yue", "zh", "你好"), ("zh", "zh", "你好"), ("en", "en", "hello")]:
            with self.subTest(src=src, tgt=tgt):
                r = translate.translate_text(text, src, tgt)
                self.assertEqual(r["provider"], "passthrough")
                self.assertEqual(r["text"], text)
                self.assertEqual(r["ms"], 0)
        self.assertEqual(translate.translate_text("  ", "en", "zh")["text"], "")

    def test_invalid_language(self):
        with self.assertRaises(translate.TranslateError) as cm:
            translate.translate_text("hello", "auto", "en")
        self.assertEqual(cm.exception.code, "invalid_language")
        self.assertEqual(cm.exception.status, 400)
        with self.assertRaises(translate.TranslateError) as cm2:
            translate.translate_text("hello", "en", "fr")
        self.assertEqual(cm2.exception.code, "invalid_language")
        self.assertEqual(cm2.exception.status, 400)

    def test_cache_hit_avoids_second_provider_call(self):
        with mock.patch.object(translate, "_translate_mymemory", return_value="你好世界") as mm:
            r1 = translate.translate_text("hello-cache-unit-1", "en", "zh")
            r2 = translate.translate_text("hello-cache-unit-1", "en", "zh")
        self.assertEqual(r1["provider"], "mymemory")
        self.assertEqual(r1["text"], "你好世界")
        self.assertEqual(r2["provider"], "cache")
        self.assertEqual(r2["ms"], 0)
        self.assertEqual(mm.call_count, 1)

    def test_offline_failure_message_is_readable(self):
        with mock.patch.object(
            translate, "_translate_mymemory",
            side_effect=translate.TranslateError("MyMemory 网络错误：ConnectionError: simulated offline"),
        ):
            with self.assertRaises(translate.TranslateError) as cm:
                translate.translate_text("hello-offline-unit-1", "en", "zh")
        self.assertEqual(
            cm.exception.message,
            "翻译失败（en→zh）：mymemory: MyMemory 网络错误：ConnectionError: simulated offline",
        )
        self.assertEqual(cm.exception.code, "translate_failed")
        self.assertEqual(cm.exception.status, 503)

    def test_unexpected_exception_is_wrapped(self):
        with mock.patch.object(translate, "_translate_mymemory", side_effect=RuntimeError("boom")):
            with self.assertRaises(translate.TranslateError) as cm:
                translate.translate_text("hello-boom-unit-1", "en", "zh")
        self.assertIn("mymemory: RuntimeError: boom", cm.exception.message)

    def test_translate_many_partial_failure_keeps_order(self):
        def fake_mm(text: str, src: str, tgt: str) -> str:
            if text == "BAD-UNIT-2":
                raise translate.TranslateError("模拟失败")
            return f"译:{text}"

        with mock.patch.object(translate, "_translate_mymemory", side_effect=fake_mm):
            results = translate.translate_many(["OK-UNIT-1", "BAD-UNIT-2", "OK-UNIT-3"], "en", "zh")
        self.assertEqual(len(results), 3)
        self.assertEqual(results[0]["text"], "译:OK-UNIT-1")
        self.assertEqual(results[0]["provider"], "mymemory")
        self.assertEqual(results[1]["text"], None)
        self.assertIn("模拟失败", results[1]["error"])
        self.assertEqual(results[2]["text"], "译:OK-UNIT-3")
        self.assertEqual(translate.translate_many([], "en", "zh"), [])

    def test_provider_order(self):
        def order(pref: str, local: str) -> list[str]:
            with mock.patch.object(config, "TRANSLATE_PROVIDER", pref), \
                 mock.patch.object(config, "LOCAL_TRANSLATE", local), \
                 mock.patch.object(config, "OPENDEV_API_KEY", ""):
                return translate.provider_order()

        self.assertEqual(order("mymemory", "off"), ["mymemory"])
        self.assertEqual(order("auto", "off"), ["mymemory"])
        self.assertEqual(order("auto", "auto"), ["mymemory", "local"])
        self.assertEqual(order("auto", "on"), ["mymemory", "local"])
        self.assertEqual(order("local", "off"), ["local", "mymemory"])
        self.assertEqual(order("local", "auto"), ["local", "mymemory"])

    def test_provider_order_with_opendev(self):
        def order(pref: str, local: str, key: str) -> list[str]:
            with mock.patch.object(config, "TRANSLATE_PROVIDER", pref), \
                 mock.patch.object(config, "LOCAL_TRANSLATE", local), \
                 mock.patch.object(config, "OPENDEV_API_KEY", key):
                return translate.provider_order()

        self.assertEqual(order("auto", "off", "k"), ["opendev", "mymemory"])
        self.assertEqual(order("auto", "auto", "k"), ["opendev", "mymemory", "local"])
        self.assertEqual(order("mymemory", "off", "k"), ["mymemory", "opendev"])
        self.assertEqual(order("mymemory", "off", ""), ["mymemory"])
        self.assertEqual(order("opendev", "off", "k"), ["opendev", "mymemory"])
        self.assertEqual(order("opendev", "off", ""), ["mymemory"])
        self.assertEqual(order("local", "off", "k"), ["local", "mymemory", "opendev"])

    def test_opendev_status_hides_key(self):
        with mock.patch.object(config, "OPENDEV_API_KEY", "secret-unit-key"), \
             mock.patch.object(config, "OPENDEV_MODEL", "deepseek-v4-flash"):
            st = translate.opendev_status()
        self.assertTrue(st["enabled"])
        self.assertEqual(st["model"], "deepseek-v4-flash")
        self.assertNotIn("secret-unit-key", repr(st))
        self.assertIn("api.openai-next.com", st["base_url"])

    def test_clean_llm_text(self):
        self.assertEqual(translate._clean_llm_text("  Hello  "), "Hello")
        self.assertEqual(translate._clean_llm_text("```\n你好\n```"), "你好")
        self.assertEqual(translate._clean_llm_text('"你好"'), "你好")
        self.assertEqual(translate._clean_llm_text("“Hello world”"), "Hello world")
        self.assertEqual(translate._clean_llm_text('"a" 和 "b"'), '"a" 和 "b"')

    def test_opendev_single_translate_and_cache(self):
        with mock.patch.object(config, "TRANSLATE_PROVIDER", "auto"), \
             mock.patch.object(config, "OPENDEV_API_KEY", "unit-key"), \
             mock.patch.object(translate, "_opendev_chat", return_value="Good morning, everyone.") as chat:
            r1 = translate.translate_text("早晨-unit-od-1", "yue", "en")
            r2 = translate.translate_text("早晨-unit-od-1", "yue", "en")
        self.assertEqual(r1["provider"], "opendev")
        self.assertEqual(r1["text"], "Good morning, everyone.")
        self.assertIsInstance(r1["ms"], int)
        self.assertEqual(r2["provider"], "cache")
        self.assertEqual(r2["ms"], 0)
        self.assertEqual(chat.call_count, 1)

    def test_opendev_falls_back_to_mymemory(self):
        with mock.patch.object(config, "TRANSLATE_PROVIDER", "auto"), \
             mock.patch.object(config, "OPENDEV_API_KEY", "unit-key"), \
             mock.patch.object(translate, "_opendev_chat", side_effect=translate.TranslateError("OpenDev 网络错误：x")), \
             mock.patch.object(translate, "_translate_mymemory", return_value="你好（回退）"):
            r = translate.translate_text("hello-od-fallback-1", "en", "zh")
        self.assertEqual(r["provider"], "mymemory")
        self.assertEqual(r["text"], "你好（回退）")

    def test_opendev_batch_translate_many(self):
        raw = '{"translations": ["Pineapple Bun $12", "Iced Lemon Tea $18"]}'
        with mock.patch.object(config, "TRANSLATE_PROVIDER", "auto"), \
             mock.patch.object(config, "OPENDEV_API_KEY", "unit-key"), \
             mock.patch.object(translate, "_opendev_chat", return_value=raw) as chat:
            res = translate.translate_many(["菠萝油 $12", "冻柠茶 $18"], "zh", "en")
        self.assertEqual([r["text"] for r in res], ["Pineapple Bun $12", "Iced Lemon Tea $18"])
        self.assertEqual({r["provider"] for r in res}, {"opendev"})
        self.assertEqual(chat.call_count, 1)

    def test_opendev_batch_failure_falls_back_per_item(self):
        with mock.patch.object(config, "TRANSLATE_PROVIDER", "auto"), \
             mock.patch.object(config, "OPENDEV_API_KEY", "unit-key"), \
             mock.patch.object(translate, "_opendev_chat", side_effect=translate.TranslateError("OpenDev 批量返回不是合法 JSON")) as chat, \
             mock.patch.object(translate, "_translate_mymemory", side_effect=lambda t, s, g: f"回退:{t}"):
            res = translate.translate_many(["甲-batch-fb-1", "乙-batch-fb-2"], "zh", "en")
        self.assertEqual([r["text"] for r in res], ["回退:甲-batch-fb-1", "回退:乙-batch-fb-2"])
        self.assertEqual({r["provider"] for r in res}, {"mymemory"})
        # 1 次批量失败 + 2 次逐条 OpenDev 失败
        self.assertEqual(chat.call_count, 3)

    def test_parse_batch_translations(self):
        self.assertEqual(translate._parse_batch_translations('{"translations": ["a", "b"]}', 2), ["a", "b"])
        self.assertEqual(translate._parse_batch_translations('```json\n{"translations": ["a"]}\n```', 1), ["a"])
        with self.assertRaises(translate.TranslateError):
            translate._parse_batch_translations('{"translations": ["a"]}', 2)
        with self.assertRaises(translate.TranslateError):
            translate._parse_batch_translations("nope", 1)

    def test_opendev_unavailable_skipped(self):
        with mock.patch.object(config, "TRANSLATE_PROVIDER", "opendev"), \
             mock.patch.object(config, "OPENDEV_API_KEY", ""), \
             mock.patch.object(translate, "_translate_mymemory", return_value="回退译文"):
            r = translate.translate_text("hello-no-key-1", "en", "zh")
            order = translate.provider_order()
        self.assertEqual(order, ["mymemory"])
        self.assertEqual(r["provider"], "mymemory")

    def test_local_status_disabled_by_default(self):
        with mock.patch.object(config, "TRANSLATE_PROVIDER", "auto"), \
             mock.patch.object(config, "LOCAL_TRANSLATE", "off"):
            st = translate.local_status()
        self.assertFalse(st["enabled"])
        self.assertEqual(st["mode"], "off")
        self.assertFalse(st["ready"])
        for key in ("loading", "pairs", "pair_errors", "zh_en_model", "en_zh_model", "error"):
            self.assertIn(key, st)

    def test_cache_stats_shape(self):
        st = translate.cache_stats()
        self.assertEqual(set(st), {"items", "max_items"})
        self.assertGreaterEqual(st["items"], 0)
        self.assertGreater(st["max_items"], 0)


class TTSRetryTest(unittest.TestCase):
    """TTS 重试（默认 3 次尝试 = 失败后重试 2 次，指数退避）；mock 掉网络，纯逻辑。"""

    def test_backoff_schedule(self):
        self.assertEqual([tts._backoff_seconds(a) for a in (1, 2, 3, 4)], [0.6, 1.2, 2.4, 3.0])

    def test_retry_twice_then_succeed(self):
        calls = {"n": 0, "sleeps": []}

        async def fake_synth(text, voice, rate):
            calls["n"] += 1
            if calls["n"] < 3:
                raise ConnectionError("flaky network")
            return b"x" * 1024

        async def fake_sleep(attempt):
            calls["sleeps"].append(attempt)

        with mock.patch.object(config, "TTS_RETRIES", 3), \
             mock.patch.object(tts, "_synth_once", side_effect=fake_synth), \
             mock.patch.object(tts, "_backoff_sleep", side_effect=fake_sleep), \
             mock.patch.object(tts, "_cache_get", return_value=None), \
             mock.patch.object(tts, "_cache_put", return_value=None):
            out = asyncio.run(tts.synthesize("TTS 重试单测文本-成功", lang="zh"))
        self.assertEqual(calls["n"], 3)
        self.assertEqual(calls["sleeps"], [1, 2], "前两次失败后各退避一次，第三次成功不再退避")
        self.assertEqual(out["voice"], config.DEFAULT_VOICE["zh"])
        self.assertFalse(out["cached"])
        self.assertEqual(len(out["data"]), 1024)

    def test_all_attempts_fail_raises_tts_error(self):
        calls = {"n": 0}

        async def fake_synth(text, voice, rate):
            calls["n"] += 1
            raise ConnectionError("flaky network")

        async def fake_sleep(_attempt):
            return None

        with mock.patch.object(config, "TTS_RETRIES", 3), \
             mock.patch.object(tts, "_synth_once", side_effect=fake_synth), \
             mock.patch.object(tts, "_backoff_sleep", side_effect=fake_sleep), \
             mock.patch.object(tts, "_cache_get", return_value=None):
            with self.assertRaises(tts.TTSError) as cm:
                asyncio.run(tts.synthesize("TTS 重试单测文本-全失败", lang="zh"))
        self.assertEqual(calls["n"], 3)
        self.assertEqual(cm.exception.status, 502)
        self.assertEqual(cm.exception.code, "tts_failed")
        self.assertIn("语音合成失败", cm.exception.message)
        self.assertIn("edge-tts", cm.exception.message)

    def test_missing_edge_tts_is_readable_and_not_retried(self):
        """未安装可选依赖时不应阻塞模块导入，也不该白等三次退避。"""
        async def fake_sleep(_attempt):
            raise AssertionError("缺少依赖时不应退避重试")

        with mock.patch.object(tts, "edge_tts", None), \
             mock.patch.object(tts, "_cache_get", return_value=None), \
             mock.patch.object(tts, "_backoff_sleep", side_effect=fake_sleep):
            self.assertFalse(tts.dependency_available())
            with self.assertRaises(tts.TTSError) as cm:
                asyncio.run(tts.synthesize("TTS 缺少依赖单测文本", lang="zh"))
        self.assertEqual(cm.exception.code, "tts_unavailable")
        self.assertEqual(cm.exception.status, 503)
        self.assertIn("pip install -r requirements.txt", cm.exception.message)


if __name__ == "__main__":
    unittest.main(verbosity=2)
