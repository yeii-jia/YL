# -*- coding: utf-8 -*-
"""内存音频缓存：保存 TTS 合成结果供 GET /api/audio/{id} 读取。

- 只存内存，不落盘；
- 至少保留 15 分钟（默认 20 分钟，ECHOWAY_AUDIO_TTL_SEC 可调）；
- 超过上限时淘汰最旧的条目；
- 每次读取/写入时顺带清理过期条目（无需后台线程）。
"""
from __future__ import annotations

import threading
import time
import uuid

from . import config


class AudioNotFound(Exception):
    """音频不存在或已过期。"""


class AudioStore:
    def __init__(self, ttl_sec: float, max_items: int):
        self._ttl = float(ttl_sec)
        self._max = max(1, int(max_items))
        self._items: dict[str, tuple[float, bytes]] = {}
        self._lock = threading.Lock()

    def _prune_locked(self, now: float) -> None:
        expired = [k for k, (ts, _) in self._items.items() if now - ts > self._ttl]
        for k in expired:
            self._items.pop(k, None)
        # 超出容量时淘汰最旧（dict 保持插入顺序）
        while len(self._items) > self._max:
            oldest = next(iter(self._items))
            self._items.pop(oldest, None)

    def put(self, audio: bytes, prefix: str = "u_") -> str:
        """写入音频并返回新 id（形如 u_7f3a2c / i_91be20）。"""
        if not audio:
            raise ValueError("audio 不能为空")
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            while True:
                item_id = f"{prefix}{uuid.uuid4().hex[:6]}"
                if item_id not in self._items:
                    break
            self._items[item_id] = (now, bytes(audio))
            self._prune_locked(now)
            return item_id

    def get(self, item_id: str) -> bytes:
        """读取音频；不存在或过期抛 AudioNotFound。"""
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            entry = self._items.get(item_id)
            if entry is None:
                raise AudioNotFound(item_id)
            ts, audio = entry
            if now - ts > self._ttl:
                self._items.pop(item_id, None)
                raise AudioNotFound(item_id)
            return audio

    def stats(self) -> dict:
        with self._lock:
            now = time.time()
            self._prune_locked(now)
            return {
                "items": len(self._items),
                "ttl_sec": int(self._ttl),
                "max_items": self._max,
            }


# 全局单例（进程内）
store = AudioStore(config.AUDIO_TTL_SEC, config.AUDIO_CACHE_MAX)
