/* EchoWay · 同源 API 客户端（/api/...），统一错误模型与离线识别 */

const TOKEN_KEY = 'echoway.access_token.v1';
let memoryToken = '';

/** 访问令牌只存 sessionStorage（关闭标签页即失效），不写 localStorage。 */
export function getAccessToken() {
  try {
    return sessionStorage.getItem(TOKEN_KEY) || memoryToken || '';
  } catch {
    return memoryToken;
  }
}

export function setAccessToken(token) {
  memoryToken = String(token || '').trim();
  try {
    if (memoryToken) sessionStorage.setItem(TOKEN_KEY, memoryToken);
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch { /* 隐私模式：退回内存保存 */ }
  return memoryToken;
}

function withAuth(headers) {
  const token = getAccessToken();
  if (!token) return headers;
  if (typeof Headers !== 'undefined' && headers instanceof Headers) {
    const merged = new Headers(headers);
    merged.set('X-EchoWay-Token', token);
    return merged;
  }
  return { ...(headers || {}), 'X-EchoWay-Token': token };
}

export class ApiError extends Error {
  constructor(message, { status = 0, code = '', offline = false, body = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.offline = offline;
    this.body = body;
  }
}

function networkError() {
  return new ApiError('无法连接本地引擎。请在项目目录运行 python app.py，然后点击「重新检测」。', {
    status: 0,
    code: 'network',
    offline: true,
  });
}

async function parseJsonSafe(res) {
  const ct = res.headers.get('content-type') || '';
  if (!ct.includes('json')) return null;
  try { return await res.json(); } catch { return null; }
}

function errorFromResponse(res, data) {
  const err = data && typeof data === 'object' ? data.error : null;
  const message = (err && typeof err.message === 'string' && err.message.trim())
    ? err.message.trim()
    : `请求失败（HTTP ${res.status}）`;
  const code = (err && err.code) || 'http_error';
  const offline = res.status === 503 && code === 'engine_offline';
  return new ApiError(message, { status: res.status, code, offline, body: data });
}

async function requestJson(path, { method = 'GET', body, signal, headers } = {}) {
  let res;
  try {
    res = await fetch(path, { method, body, signal, headers: withAuth(headers) });
  } catch (err) {
    if (err && err.name === 'AbortError') throw err;
    throw networkError();
  }
  const data = await parseJsonSafe(res);
  if (!res.ok) throw errorFromResponse(res, data);
  return data;
}

export async function fetchHealth({ signal, timeout = 7000 } = {}) {
  const ctrl = new AbortController();
  let timedOut = false;
  const timer = window.setTimeout(() => { timedOut = true; ctrl.abort(); }, timeout);
  const onAbort = () => { try { ctrl.abort(); } catch { /* noop */ } };
  if (signal) {
    if (signal.aborted) { window.clearTimeout(timer); ctrl.abort(); }
    else signal.addEventListener('abort', onAbort, { once: true });
  }
  try {
    return await requestJson('/api/health', { signal: ctrl.signal });
  } catch (err) {
    if (err && err.name === 'AbortError') {
      if (timedOut) {
        throw new ApiError('本地引擎响应超时，可能仍在预热模型。请稍后点击「重新检测」。', { code: 'timeout', offline: true });
      }
      throw err;
    }
    throw err;
  } finally {
    window.clearTimeout(timer);
    if (signal) signal.removeEventListener('abort', onAbort);
  }
}

/** POST /api/utterance（multipart：audio, source, my_lang, voice?, rate?, targets?） */
export async function postUtterance(formData, { signal } = {}) {
  return requestJson('/api/utterance', { method: 'POST', body: formData, signal });
}

/** POST /api/image/translate（multipart：image, my_lang?, targets?） */
export async function postImageTranslate(formData, { signal } = {}) {
  return requestJson('/api/image/translate', { method: 'POST', body: formData, signal });
}

/** POST /api/translate（JSON：text, source, targets） */
export async function postTranslate(payload, { signal } = {}) {
  return requestJson('/api/translate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
}

/** POST /api/tts（JSON：text, lang, voice?, rate?）→ { blob, ms, cached, voice } */
export async function postTts(payload, { signal } = {}) {
  let res;
  try {
    res = await fetch('/api/tts', {
      method: 'POST',
      headers: withAuth({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
      signal,
    });
  } catch (err) {
    if (err && err.name === 'AbortError') throw err;
    throw networkError();
  }
  if (!res.ok) {
    let data = null;
    try { data = await res.json(); } catch { /* 可能不是 JSON */ }
    throw errorFromResponse(res, data);
  }
  const blob = await res.blob();
  if (!blob || blob.size < 32) {
    throw new ApiError('语音合成返回了空音频，请稍后重试。', { status: 502, code: 'tts_empty' });
  }
  const ms = Number(res.headers.get('X-TTS-Ms')) || 0;
  return {
    blob,
    ms,
    cached: res.headers.get('X-TTS-Cached') === '1',
    voice: res.headers.get('X-TTS-Voice') || '',
  };
}

/** 读取需要访问令牌的缓存音频（/api/audio/{id}），返回 Blob；音频 URL 不能自带请求头。 */
export async function fetchAudioBlob(path, { signal } = {}) {
  let res;
  try {
    res = await fetch(path, { signal, headers: withAuth() });
  } catch (err) {
    if (err && err.name === 'AbortError') throw err;
    throw networkError();
  }
  if (!res.ok) {
    let data = null;
    try { data = await res.json(); } catch { /* 可能不是 JSON */ }
    throw errorFromResponse(res, data);
  }
  const blob = await res.blob();
  if (!blob || blob.size < 32) {
    throw new ApiError('朗读音频为空，请稍后重试。', { status: 502, code: 'tts_empty' });
  }
  return blob;
}

/** 判断错误是否属于「本机引擎不可用」 */
export function isOfflineError(err) {
  return !!(err && (err.offline === true || err.code === 'network' || (err.status === 503 && err.code === 'engine_offline')));
}

/** 把任意错误转成可展示的中文提示 */
export function errorMessage(err, fallback = '操作失败，请稍后重试。') {
  if (!err) return fallback;
  if (err instanceof ApiError) return err.message || fallback;
  if (err.name === 'AbortError') return '请求已取消';
  return err.message || fallback;
}
