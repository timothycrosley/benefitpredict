// Registered only for the county the user downloaded. Never cache incidental
// requests, personalized URLs, search terms or third-party API responses.
const scope = self.registration.scope;
const indexPage = new URL('index.html', scope).pathname;
self.addEventListener('install', event => event.waitUntil(self.skipWaiting()));
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));

async function respond(request, url, clientId) {
  const index = await caches.open('bp-wa-downloads');
  const entry = await index.match(scope);
  if (!entry) return fetch(request);
  const {cache,updater} = await entry.json();
  const files = await caches.open(cache);
  const key = url.pathname === indexPage ? scope : request;
  const saved = await files.match(key, {ignoreSearch: request.mode === 'navigate'});
  // A generic launch URL keeps the selected people and plan IDs out of
  // requests. Use the complete local release even while connected.
  const navigation = request.mode === 'navigate';
  const client = !navigation && clientId ? await self.clients.get(clientId) : null;
  const care = navigation ? url.searchParams.has('care') : client && new URL(client.url).searchParams.has('care');
  if (care && saved && (updater || !self.navigator.onLine)) return saved;
  if (care && updater && url.pathname.startsWith('/releases/')) return Response.error();
  if (!saved) return fetch(request);
  // Release paths are immutable. Check for app updates when connected.
  if (url.pathname.startsWith('/releases/') || !self.navigator.onLine) return saved;
  try {
    const response = await fetch(request);
    return response.ok ? response : saved;
  } catch {
    return saved;
  }
}

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET' || (request.cache === 'no-store' && self.navigator.onLine)) return;
  const url = new URL(request.url);
  if (url.origin !== location.origin && url.origin !== 'https://data.benefitpredict.org') return;
  if (request.mode === 'navigate' && url.pathname !== new URL(scope).pathname && url.pathname !== indexPage) return;
  event.respondWith(respond(request, url, event.clientId));
});
