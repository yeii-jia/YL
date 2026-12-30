/* EchoWay · 可选示例包清单加载：示例数据与程序逻辑分离。
   正式版默认关闭（服务端 ECHOWAY_EXAMPLES 未开启时清单为空），界面不展示示例入口。 */
import { getAccessToken } from './api.js';

let cache = null;

export function invalidateExamples() {
  cache = null;
}

export async function loadExamples() {
  if (cache) return cache;
  try {
    const headers = { Accept: 'application/json' };
    const token = getAccessToken();
    if (token) headers['X-EchoWay-Token'] = token;
    const res = await fetch('/api/examples', { headers });
    if (!res.ok) throw new Error(String(res.status));
    const data = await res.json();
    const safe = (items) => (Array.isArray(items) ? items : []).filter(
      (a) => a && typeof a.url === 'string' && a.url.startsWith('/samples/')
        && !a.url.includes('..') && typeof a.key === 'string' && /^[a-z0-9_-]+$/i.test(a.key));
    cache = {
      enabled: Boolean(data && data.enabled),
      audio: safe(data && data.audio),
      photo: safe(data && data.photo),
    };
  } catch {
    // 未认证 / 暂不可达时不缓存失败状态，令牌填写或服务恢复后下一次可重新加载。
    return { enabled: false, audio: [], photo: [] };
  }
  return cache;
}
