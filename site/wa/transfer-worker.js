// Registered only under /wa/transfer-worker.js/. No fetch handler. The cookie
// path is deliberately separate from all resources, including this script.
self.addEventListener('message', event => {
  const port = event.ports[0];
  const id = event.data;
  if (!port || typeof id !== 'string' || !/^[\w-]{43}$/.test(id)) return;
  if (!event.source?.url?.startsWith(self.location.origin + '/wa/')) return;
  event.waitUntil((async () => {
    try {
      const url = new URL(id + '/', self.registration.scope);
      const cookie = await self.cookieStore.get({name:'__Secure-bp_install',url:url.href});
      port.postMessage(cookie?.value || '');
    } catch { port.postMessage(null); }
  })());
});
