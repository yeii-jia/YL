/* EchoWay · 可选示例包清单加载：示例数据与程序逻辑分离。
   正式版默认关闭（服务端 ECHOWAY_EXAMPLES 未开启时清单为空），界面不展示示例入口。 */
let cache = null;

export async function loadExamples() {
  if (cache) return cache;
  try {
    const res = await fetch('/api/examples', { headers: { Accept: 'application/json' } });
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
    cache = { enabled: false, audio: [], photo: [] };
  }
  return cache;
}
