// This worker never fetches the cookie path. Only the fictional test's
// fixed cookie name and eight-digit test number are accepted.
self.addEventListener('message', event => {
  const port = event.ports[0];
  const id = event.data;
  if (!port || !event.source?.url?.startsWith(self.registration.scope) || typeof id !== 'string' || !/^[a-f0-9]{8}$/.test(id)) return;
  event.waitUntil((async () => {
    try {
      const url = new URL('cookie-worker.js/probe/' + id + '/', self.registration.scope);
      const cookie = await self.cookieStore.get({name:'__Secure-bp_probe',url:url.href});
      port.postMessage({value:cookie?.value});
    } catch { port.postMessage({error:'Cookie Store unavailable'}); }
  })());
});
