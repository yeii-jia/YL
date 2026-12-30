/* EchoWay · 浏览器音频：朗读播放（服务端音频 + 浏览器自带朗读兜底）+ 麦克风采集 */
import { normalizeLang, langName, pickBrowserVoice, browserVoiceLangTag, clamp } from './util.js';

/** 这台设备能不能用浏览器自带朗读 */
export function browserSpeechSupported() {
  return typeof window !== 'undefined'
    && 'speechSynthesis' in window
    && typeof window.SpeechSynthesisUtterance === 'function';
}

/** 等语音包清单就绪（部分浏览器要等一拍才有）；没有就返回空清单 */
export function loadBrowserVoices(timeoutMs = 1000) {
  if (!browserSpeechSupported()) return Promise.resolve([]);
  const synth = window.speechSynthesis;
  const now = synth.getVoices() || [];
  if (now.length) return Promise.resolve(now);
  return new Promise((resolve) => {
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      try { synth.removeEventListener('voiceschanged', finish); } catch { /* noop */ }
      resolve(synth.getVoices() || []);
    };
    try { synth.addEventListener('voiceschanged', finish); } catch { /* noop */ }
    window.setTimeout(finish, timeoutMs);
  });
}

/** 浏览器朗读对这门语言是否可用；不可用时 message 是给用户看的功能说明 */
export async function browserFallbackReady(lang) {
  const l = normalizeLang(lang) || 'zh';
  if (!browserSpeechSupported()) {
    return { ok: false, voice: null, message: '这台设备不支持朗读，请换个浏览器试试。' };
  }
  const voice = pickBrowserVoice(await loadBrowserVoices(), l);
  if (!voice) {
    return { ok: false, voice: null, message: `这台设备没有${langName(l)}朗读语音包，暂时读不了这一句。` };
  }
  return { ok: true, voice, message: '' };
}

function rateMultiplier(rate) {
  let pct = 0;
  if (typeof rate === 'string') pct = Number(rate.replace('%', '')) || 0;
  else if (Number.isFinite(Number(rate))) pct = Number(rate);
  return clamp(1 + clamp(pct, -20, 20) / 100, 0.5, 1.5);
}

function chunkForSpeech(text) {
  const clean = String(text || '').trim();
  if (clean.length <= 180) return clean ? [clean] : [];
  const parts = clean.match(/[^。！？!?；;.\n]+[。！？!?；;.]?/g) || [clean];
  const chunks = [];
  let cur = '';
  for (const part of parts) {
    if (cur && (cur + part).length > 180) { chunks.push(cur); cur = part; }
    else cur += part;
    while (cur.length > 180) { chunks.push(cur.slice(0, 180)); cur = cur.slice(180); }
  }
  if (cur.trim()) chunks.push(cur);
  return chunks;
}

/** 选择当前浏览器支持的录音 MIME（优先 webm/opus；Safari 回退 mp4） */
export function pickRecorderMime() {
  if (typeof MediaRecorder === 'undefined') return '';
  const candidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus', 'audio/ogg'];
  for (const mime of candidates) {
    try {
      if (MediaRecorder.isTypeSupported(mime)) return mime;
    } catch { /* 某些环境会抛错，继续尝试 */ }
  }
  return '';
}

export function extForMime(mime) {
  const m = String(mime || '').toLowerCase();
  if (m.includes('mp4')) return 'm4a';
  if (m.includes('ogg')) return 'ogg';
  if (m.includes('wav')) return 'wav';
  return 'webm';
}

/* ==========================================================================
   Speaker：同一时刻只有一段朗读；新句可打断旧句；blob / URL 均可播放
   ========================================================================== */
export class Speaker {
  constructor() {
    this.audio = new Audio();
    this.audio.preload = 'auto';
    this.currentId = null;
    this.objectUrl = null;
    this.token = 0;
    this.mode = null; // 'audio' 服务端音频 | 'browser' 浏览器自带朗读
    this.browserPaused = false;
    this._listeners = new Set();
    this._bind();
  }

  subscribe(fn) {
    if (typeof fn === 'function') this._listeners.add(fn);
    return () => this._listeners.delete(fn);
  }

  _emit(playing, paused = false) {
    const info = { playing: !!playing, paused: !!paused, id: this.currentId };
    for (const fn of this._listeners) {
      try { fn(info); } catch { /* 单个监听器出错不影响播放 */ }
    }
  }

  _bind() {
    this.audio.addEventListener('ended', () => {
      if (!this.currentId || this.mode !== 'audio') return;
      this.currentId = null;
      this.mode = null;
      this._revoke();
      this._emit(false, false);
    });
    this.audio.addEventListener('error', () => {
      if (!this.currentId || this.mode !== 'audio') return;
      this.currentId = null;
      this.mode = null;
      this._revoke();
      this._emit(false, false);
    });
    this.audio.addEventListener('pause', () => {
      if (!this.currentId || this.mode !== 'audio') return;
      if (!this.audio.ended && !this.audio.paused) return;
      if (this.audio.paused && !this.audio.ended) this._emit(true, true);
    });
    this.audio.addEventListener('play', () => {
      if (this.currentId && this.mode === 'audio') this._emit(true, false);
    });
  }

  _cancelBrowser() {
    if (browserSpeechSupported()) {
      try { window.speechSynthesis.cancel(); } catch { /* noop */ }
    }
    this.browserPaused = false;
  }

  _revoke() {
    if (this.objectUrl) {
      try { URL.revokeObjectURL(this.objectUrl); } catch { /* noop */ }
      this.objectUrl = null;
    }
  }

  _clearSrc() {
    try {
      this.audio.pause();
      this.audio.removeAttribute('src');
      this.audio.load();
    } catch { /* noop */ }
  }

  isPlaying() {
    if (!this.currentId) return false;
    if (this.mode === 'browser') return !this.browserPaused;
    return !this.audio.paused && !this.audio.ended;
  }

  isPaused() {
    if (!this.currentId) return false;
    if (this.mode === 'browser') return this.browserPaused;
    return this.audio.paused && !this.audio.ended && this.audio.currentTime > 0;
  }

  /** 播放 URL（/api/audio/{id} 或 /api/tts 生成的 blob URL） */
  async playUrl(url, { id = null } = {}) {
    if (!url) throw new Error('empty_audio_url');
    const tk = ++this.token;
    this._cancelBrowser();
    this.mode = 'audio';
    this.currentId = id != null ? String(id) : null;
    try {
      this.audio.pause();
      this._revoke();
      this.audio.src = url;
      await this.audio.play();
    } catch (err) {
      if (tk !== this.token) return false; // 已被新句打断
      this.currentId = null;
      this.mode = null;
      this._revoke();
      this._emit(false, false);
      throw err;
    }
    if (tk !== this.token) return false;
    this._emit(true, false);
    return true;
  }

  /** 播放内存中的音频 Blob */
  async playBlob(blob, { id = null } = {}) {
    const url = URL.createObjectURL(blob);
    this._pendingUrl = url;
    const tk = this.token;
    try {
      const ok = await this.playUrl(url, { id });
      if (!ok && this.token !== tk + 1) { /* 被抢占，URL 已由 _revoke 处理 */ }
      if (!ok && this._pendingUrl === url) {
        try { URL.revokeObjectURL(url); } catch { /* noop */ }
      }
      if (ok) {
        if (this._pendingUrl === url) {
          this.objectUrl = url;
          this._pendingUrl = null;
        }
      } else if (this._pendingUrl === url) {
        this._pendingUrl = null;
      }
      return ok;
    } catch (err) {
      if (this._pendingUrl === url) this._pendingUrl = null;
      try { URL.revokeObjectURL(url); } catch { /* noop */ }
      throw err;
    }
  }

  /**
   * 浏览器自带朗读兜底：按语言挑语音包读出来。
   * 返回 { finished, voiceName, voiceLang }；被新句/停止打断时 finished=false；
   * 设备没有对应语音包时抛错，message 可直接给用户看。
   */
  async speakBrowser(text, { lang = 'zh', rate = 0, id = null } = {}) {
    const l = normalizeLang(lang) || 'zh';
    const ready = await browserFallbackReady(l);
    if (!ready.ok) {
      const err = new Error(ready.message);
      err.code = 'no_browser_voice';
      throw err;
    }
    const chunks = chunkForSpeech(text);
    if (!chunks.length) {
      const err = new Error('没有可朗读的文本。');
      err.code = 'empty_text';
      throw err;
    }
    const tk = ++this.token;
    this._cancelBrowser();
    this._clearSrc();
    this._revoke();
    this.mode = 'browser';
    this.browserPaused = false;
    this.currentId = id != null ? String(id) : null;
    const synth = window.speechSynthesis;
    const voice = ready.voice;
    this._emit(true, false);
    try {
      for (const chunk of chunks) {
        if (tk !== this.token) return { finished: false, voiceName: voice.name || '', voiceLang: voice.lang || '' };
        await new Promise((resolve, reject) => {
          const utter = new window.SpeechSynthesisUtterance(chunk);
          utter.voice = voice;
          utter.lang = voice.lang || browserVoiceLangTag(l);
          utter.rate = rateMultiplier(rate);
          utter.onend = () => resolve(true);
          utter.onerror = (event) => {
            const kind = (event && event.error) || '';
            if (kind === 'canceled' || kind === 'interrupted' || tk !== this.token) resolve(false);
            else reject(new Error('朗读失败，请稍后重试。'));
          };
          synth.speak(utter);
        }).then((ok) => {
          if (!ok) throw Object.assign(new Error('interrupted'), { code: 'interrupted' });
        });
      }
    } catch (err) {
      if (err && err.code === 'interrupted') {
        return { finished: false, voiceName: voice.name || '', voiceLang: voice.lang || '' };
      }
      if (tk === this.token) {
        this.currentId = null;
        this.mode = null;
        this._emit(false, false);
      }
      throw err;
    }
    if (tk !== this.token) return { finished: false, voiceName: voice.name || '', voiceLang: voice.lang || '' };
    this.currentId = null;
    this.mode = null;
    this.browserPaused = false;
    this._emit(false, false);
    return { finished: true, voiceName: voice.name || '', voiceLang: voice.lang || '' };
  }

  stop() {
    this.token += 1;
    this.currentId = null;
    this.mode = null;
    this._cancelBrowser();
    this._revoke();
    this._clearSrc();
    this._emit(false, false);
  }

  pause() {
    if (!this.currentId) return;
    if (this.mode === 'browser') {
      try { window.speechSynthesis.pause(); } catch { /* noop */ }
      this.browserPaused = true;
    } else {
      try { this.audio.pause(); } catch { /* noop */ }
    }
    this._emit(true, true);
  }

  resume() {
    if (!this.currentId) return;
    if (this.mode === 'browser') {
      try { window.speechSynthesis.resume(); } catch { /* noop */ }
      this.browserPaused = false;
      this._emit(true, false);
      return;
    }
    this.audio.play().catch(() => { /* 用户手势限制等：静默 */ });
  }

  togglePause() {
    if (!this.currentId) return false;
    if (this.isPaused()) { this.resume(); return true; }
    this.pause();
    return false;
  }
}

/* ==========================================================================
   MicEngine：连续聆听（能量 VAD）＋ 按住说话
   - 静音约 0.9s 或最长 7s 自动断句；最短语音 0.3s
   - PTT 按住最长 12s；松开即发送
   ========================================================================== */
const VAD_SILENCE_MS = 900;
const VAD_MAX_MS = 7000;
const VAD_MIN_SPEECH_MS = 300;
const PTT_MAX_MS = 12000;
const PTT_MIN_MS = 300;

export class MicEngine {
  constructor({ onSegment, onLevel, onStatus, onError } = {}) {
    this.onSegment = onSegment || (() => {});
    this.onLevel = onLevel || (() => {});
    this.onStatus = onStatus || (() => {});
    this.onError = onError || (() => {});

    this.stream = null;
    this.ctx = null;
    this.analyser = null;
    this.buf = null;
    this.mime = pickRecorderMime();

    this.autoActive = false;
    this.pttActive = false; // 按住中（含等待权限）
    this.recording = false;
    this.segmentMode = null; // 'auto' | 'ptt'
    this.rec = null;
    this.chunks = [];
    this.segStart = 0;
    this.silenceSince = 0;
    this.speechFrames = 0;
    this.noiseFloor = 0.006;
    this.timer = null;
    this.pttToken = 0;
    this.pttReleased = false;
    this._stopInfo = null;
    this._releaseTimer = null;
    this.destroyed = false;
  }

  _notice(code, message) {
    this.onError({ code, message, notice: true });
  }

  _emitStatus(state) {
    this.onStatus(state);
  }

  async ensureStream() {
    if (this.stream && this.stream.active) return;
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function') {
      const err = new Error('麦克风不可用');
      err.code = 'mic_unsupported';
      throw err;
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
        video: false,
      });
    } catch (cause) {
      const name = (cause && cause.name) || '';
      let code = 'mic_error';
      if (name === 'NotAllowedError' || name === 'SecurityError' || name === 'PermissionDeniedError') code = 'mic_denied';
      else if (name === 'NotFoundError' || name === 'DevicesNotFoundError' || name === 'OverconstrainedError') code = 'mic_missing';
      else if (name === 'NotReadableError' || name === 'TrackStartError') code = 'mic_busy';
      else if (name === 'AbortError') code = 'mic_error';
      const err = new Error('无法获取麦克风');
      err.code = code;
      err.cause = cause;
      throw err;
    }
    this.stream = stream;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) {
      const err = new Error('当前浏览器不支持音频分析');
      err.code = 'mic_unsupported';
      throw err;
    }
    this.ctx = new AC();
    try { if (this.ctx.state === 'suspended') await this.ctx.resume(); } catch { /* 需用户手势时稍后自动恢复 */ }
    const source = this.ctx.createMediaStreamSource(stream);
    this.analyser = this.ctx.createAnalyser();
    this.analyser.fftSize = 1024;
    this.analyser.smoothingTimeConstant = 0.35;
    source.connect(this.analyser);
    this.buf = new Float32Array(this.analyser.fftSize);
    this.noiseFloor = 0.006;
  }

  _measure() {
    if (!this.analyser || !this.buf) return 0;
    this.analyser.getFloatTimeDomainData(this.buf);
    let sum = 0;
    for (let i = 0; i < this.buf.length; i += 1) {
      const v = this.buf[i];
      sum += v * v;
    }
    return Math.sqrt(sum / this.buf.length);
  }

  /* ---------------- 连续聆听 ---------------- */

  async startAuto() {
    if (this.autoActive) return;
    this._clearReleaseTimer();
    await this.ensureStream();
    if (this.destroyed) return;
    this.autoActive = true;
    this.noiseFloor = 0.006;
    this.speechFrames = 0;
    this.silenceSince = 0;
    this._ensureLoop();
    this._emitStatus('listening');
  }

  stopAuto() {
    if (!this.autoActive && !(this.recording && this.segmentMode === 'auto')) return;
    this.autoActive = false;
    this.speechFrames = 0;
    this.silenceSince = 0;
    if (this.recording && this.segmentMode === 'auto') {
      // 用户主动停止：把正在说的这段发出去
      this._stopSegment('end', performance.now());
    }
    this._emitStatus('idle');
    this._scheduleRelease();
  }

  _ensureLoop() {
    if (this.timer || this.destroyed) return;
    if (!this.autoActive && !this.recording && !this.pttActive) return;
    this.timer = window.setTimeout(() => this._tick(), 45);
  }

  _tick() {
    this.timer = null;
    if (this.destroyed) return;
    const now = performance.now();
    const rms = this._measure();
    const level = Math.min(1, rms * 5.5);
    if (level > 0 || this.autoActive || this.recording) this.onLevel(level);

    if (this.recording && this.segmentMode === 'ptt') {
      if (now - this.segStart >= PTT_MAX_MS) {
        this._stopSegment('max', now);
        if (this.pttActive) this._notice('ptt_max', '已达 12 秒上限，本段已自动发送。');
      }
      this._ensureLoop();
      return;
    }

    if (this.autoActive) {
      const thr = Math.max(0.013, this.noiseFloor * 2.4 + 0.007);
      if (!this.recording) {
        if (rms < thr) this.noiseFloor = this.noiseFloor * 0.96 + rms * 0.04;
        if (rms >= thr) {
          this.speechFrames += 1;
          if (this.speechFrames >= 2) {
            this.speechFrames = 0;
            this._startSegment('auto', now);
          }
        } else {
          this.speechFrames = 0;
        }
      } else {
        const dur = now - this.segStart;
        if (rms < thr * 0.62) {
          if (!this.silenceSince) this.silenceSince = now;
        } else {
          this.silenceSince = 0;
        }
        const silentFor = this.silenceSince ? now - this.silenceSince : 0;
        if (silentFor >= VAD_SILENCE_MS) {
          this._stopSegment('silence', now);
        } else if (dur >= VAD_MAX_MS) {
          this._stopSegment('max', now);
        }
      }
    }
    this._ensureLoop();
  }

  /* ---------------- 按住说话 ---------------- */

  async startPtt() {
    if (this.pttActive || this.recording) return;
    this.pttActive = true;
    this.pttReleased = false;
    const token = ++this.pttToken;
    this._clearReleaseTimer();
    this._emitStatus('requesting');
    try {
      await this.ensureStream();
    } catch (err) {
      if (token === this.pttToken) {
        this.pttActive = false;
        this._emitStatus('idle');
        this.onError(err);
      }
      return;
    }
    if (token !== this.pttToken || this.pttReleased || this.destroyed) {
      this.pttActive = false;
      this._emitStatus(this.autoActive ? 'listening' : 'idle');
      this._scheduleRelease();
      return;
    }
    if (this.autoActive && this.recording) {
      // 自动聆听正在收音：先结束当前段再切到 PTT
      this._stopSegment('end', performance.now());
      window.setTimeout(() => {
        if (this.pttActive && !this.recording && !this.destroyed) {
          this._startSegment('ptt', performance.now());
          this._ensureLoop();
          this._emitStatus('recording');
        }
      }, 80);
      return;
    }
    this._startSegment('ptt', performance.now());
    this._ensureLoop();
    this._emitStatus('recording');
  }

  stopPtt() {
    if (!this.pttActive && this.segmentMode !== 'ptt') return;
    this.pttActive = false;
    this.pttReleased = true;
    this.pttToken += 1;
    this.pttReleased = true;
    if (this.recording && this.segmentMode === 'ptt') {
      this._stopSegment('ptt', performance.now());
    } else {
      this._emitStatus(this.autoActive ? 'listening' : 'idle');
      this._scheduleRelease();
    }
  }

  /* ---------------- 分段录制 ---------------- */

  _startSegment(mode, now) {
    if (this.recording || !this.stream) return;
    if (typeof MediaRecorder === 'undefined') {
      this.onError(Object.assign(new Error('当前浏览器不支持录音'), { code: 'rec_unsupported' }));
      return;
    }
    let rec;
    try {
      rec = this.mime ? new MediaRecorder(this.stream, { mimeType: this.mime }) : new MediaRecorder(this.stream);
    } catch {
      try { rec = new MediaRecorder(this.stream); } catch (err) {
        this.onError(Object.assign(new Error('录音初始化失败'), { code: 'rec_error', cause: err }));
        return;
      }
    }
    this.segStart = now;
    this.silenceSince = 0;
    this.recording = true;
    this.segmentMode = mode;
    this.chunks = [];
    this._stopInfo = null;
    rec.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) this.chunks.push(ev.data);
    };
    rec.onerror = (ev) => {
      this.onError(Object.assign(new Error('录音出错'), { code: 'rec_error', cause: ev && ev.error }));
    };
    rec.onstop = () => this._handleStop(rec);
    this.rec = rec;
    try {
      rec.start();
    } catch (err) {
      this.recording = false;
      this.segmentMode = null;
      this.rec = null;
      this.chunks = [];
      this.onError(Object.assign(new Error('录音启动失败'), { code: 'rec_error', cause: err }));
    }
  }

  _stopSegment(reason, now = performance.now()) {
    if (!this.rec || !this.recording) return;
    this.recording = false;
    this._stopInfo = { reason, endedAt: now, speechEndAt: this.silenceSince || now };
    const rec = this.rec;
    try {
      if (rec.state !== 'inactive') rec.stop();
    } catch { /* 已在停止 */ }
    this.silenceSince = 0;
    this.speechFrames = 0;
    this._ensureLoop();
  }

  _handleStop(rec) {
    if (rec !== this.rec) return;
    this.rec = null;
    const info = this._stopInfo || { reason: 'end', endedAt: performance.now(), speechEndAt: performance.now() };
    this._stopInfo = null;
    const mode = this.segmentMode;
    this.segmentMode = null;
    const chunks = this.chunks;
    this.chunks = [];
    const mime = rec.mimeType || this.mime || 'audio/webm';
    const blob = new Blob(chunks, { type: mime });
    const dur = Math.max(0, info.endedAt - this.segStart);
    const speechDur = Math.max(0, (info.speechEndAt || info.endedAt) - this.segStart);
    const minDur = mode === 'ptt' ? PTT_MIN_MS : VAD_MIN_SPEECH_MS;

    // 状态：自动聆听仍在 → 回到 listening；否则 idle
    if (this.autoActive && !this.pttActive) this._emitStatus('listening');
    else if (!this.pttActive) this._emitStatus('idle');

    const short = dur < minDur || (mode === 'auto' && info.reason === 'silence' && speechDur < minDur);
    if (short || blob.size < 350) {
      if (mode === 'ptt') this._notice('too_short', '说话时间有点短（至少 0.3 秒），请再说一次。');
      this._scheduleRelease();
      return;
    }
    try {
      this.onSegment({
        blob,
        mime,
        ext: extForMime(mime),
        durationMs: Math.round(dur),
        mode,
      });
    } catch { /* 回调异常不影响下一段 */ }
    this._scheduleRelease();
  }

  _clearReleaseTimer() {
    if (this._releaseTimer) {
      window.clearTimeout(this._releaseTimer);
      this._releaseTimer = null;
    }
  }

  _scheduleRelease(delay = 0) {
    this._clearReleaseTimer();
    if (this.autoActive || this.recording || this.pttActive) return;
    if (delay <= 0) {
      this.releaseStream();
      return;
    }
    this._releaseTimer = window.setTimeout(() => {
      this._releaseTimer = null;
      if (!this.autoActive && !this.recording && !this.pttActive) this.releaseStream();
    }, delay);
  }

  releaseStream() {
    this._clearReleaseTimer();
    if (this.timer) {
      window.clearTimeout(this.timer);
      this.timer = null;
    }
    if (this.rec && this.rec.state !== 'inactive') {
      try { this.rec.onstop = null; this.rec.stop(); } catch { /* noop */ }
    }
    this.rec = null;
    this.recording = false;
    this.segmentMode = null;
    this.chunks = [];
    if (this.stream) {
      try { this.stream.getTracks().forEach((t) => t.stop()); } catch { /* noop */ }
      this.stream = null;
    }
    if (this.ctx) {
      try { this.ctx.close(); } catch { /* noop */ }
      this.ctx = null;
    }
    this.analyser = null;
    this.buf = null;
  }

  destroy() {
    this.destroyed = true;
    this.autoActive = false;
    this.pttActive = false;
    this.releaseStream();
  }
}
