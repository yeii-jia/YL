/* EchoWay · 朗读：先用服务端朗读，失败自动改用浏览器自带朗读 */
import { postTts, errorMessage } from './api.js';
import { browserFallbackReady } from './audio.js';

export { browserFallbackReady };

/**
 * 朗读一句。服务端能用就用服务端（恢复后自动优先），
 * 服务端失败/不可用时自动用浏览器自带朗读兜底。
 * 返回 { via: 'server' | 'browser', finished, voiceName }；
 * 两边都读不了时抛错，message 可直接给用户看。
 */
export async function speakWithFallback(speaker, { text, lang, voice, rate, id = null } = {}) {
  let serverErr = null;
  try {
    const { blob } = await postTts({ text, lang, voice: voice || undefined, rate });
    const finished = await speaker.playBlob(blob, { id });
    return { via: 'server', finished, voiceName: '' };
  } catch (err) {
    serverErr = err;
  }
  try {
    const r = await speaker.speakBrowser(text, { lang, rate, id });
    return { via: 'browser', finished: r.finished, voiceName: r.voiceName || '' };
  } catch (browserErr) {
    // 设备没有对应语音包时，把这句实话告诉用户；其余情况报朗读暂不可用
    if (browserErr && browserErr.code === 'no_browser_voice') throw browserErr;
    const err = new Error(errorMessage(serverErr, '朗读暂不可用，请稍后重试。'));
    err.cause = serverErr;
    throw err;
  }
}
