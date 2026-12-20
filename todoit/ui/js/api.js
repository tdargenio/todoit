// One door to the Python core: QWebChannel in the Windows app, Apple's WKWebView bridge in the
// Mac app (mac/ToDoIt), fetch('/api') in the dev server.
(function () {
  const listeners = [];
  let channelApi = null;
  const inQt = typeof qt !== 'undefined' && qt.webChannelTransport;
  const mac = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.todoit;

  const ready = new Promise(resolve => {
    if (inQt) {
      new QWebChannel(qt.webChannelTransport, ch => {
        channelApi = ch.objects.api;
        channelApi.event.connect(raw => { try { const e = JSON.parse(raw); listeners.forEach(f => f(e)); } catch (err) { console.error(err); } });
        resolve();
      });
    } else resolve();
  });

  async function call(method, payload = {}) {
    await ready;
    let raw;
    if (mac) {
      raw = await mac.postMessage({ method, payload: JSON.stringify(payload) });
    } else if (channelApi) {
      raw = await new Promise(res => channelApi.call(method, JSON.stringify(payload), res));
    } else {
      const r = await fetch('/api', { method: 'POST', body: JSON.stringify({ method, payload }) });
      raw = await r.text();
      if (method.startsWith('m365.') || method.startsWith('phone.')) setTimeout(() => window.__devTick?.(), 50); // preview: deliver its events now
    }
    const out = JSON.parse(raw);
    if (!out.ok) throw new Error(out.error || 'Something went wrong');
    return out.data;
  }

  async function start() {
    await ready;
    if (mac) mac.postMessage({ method: '__ready', payload: '{}' });
    else if (channelApi) channelApi.ready();
    else {
      const tick = async () => { try { const evs = await call('__tick'); evs.forEach(e => listeners.forEach(f => f(e))); if (evs.length) listeners.forEach(f => f({ type: 'changed' })); } catch (e) { } };
      window.__devTick = tick; tick(); setInterval(tick, 60000);
    }
  }

  // inQt means "inside the desktop app" (Windows or Mac); mac picks Mac wording and the App Store
  window.API = { call, ready, start, on: f => listeners.push(f), inQt: !!(inQt || mac), mac: !!mac, _emit: e => listeners.forEach(f => f(e)) };
})();
