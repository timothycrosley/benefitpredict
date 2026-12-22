// Only pages inside /offline/ are controlled. No API requests or user inputs are cached.
const shell = 'benefitpredict-offline-shell-v11';
const assets = [
  './', './app.js', './storage.js', './manifest.webmanifest', './icon-192.png', './icon-512.png',
  '../wa/king/engine.js', '../wa/king/coverage.js', '../wa/king/regence.js', '../wa/king/rewards.js',
  '../app/engine.js', '../us/compare.mjs', '../us/hospital-prices.mjs', '../us/rx/tiers.mjs',
];
const paths = new Set(assets.map(path => new URL(path, self.location).pathname));
self.addEventListener('install', event => event.waitUntil((async () => {
  const cache = await caches.open(shell);
  await cache.addAll(assets.map(path => new Request(new URL(path, self.location), {cache:'reload'})));
  await self.skipWaiting();
})()));
self.addEventListener('activate', event => event.waitUntil((async () => {
  for (const key of await caches.keys())
    if (key.startsWith('benefitpredict-offline-shell-') && key !== shell) await caches.delete(key);
  await self.clients.claim();
})()));
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (url.origin !== location.origin || event.request.method !== 'GET' || !paths.has(url.pathname)) return;
  event.respondWith(caches.open(shell).then(async cache =>
    (await cache.match(event.request, {ignoreSearch:true})) || fetch(event.request)));
});
