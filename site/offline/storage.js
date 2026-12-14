const root = location.protocol === 'file:' ? null : new URL('/offline/', location.href);
export async function prepare() {
  if (!navigator.serviceWorker || !window.caches) throw new Error('Storage unavailable');
  const existing = await navigator.serviceWorker.getRegistration(root);
  const registration = existing?.active && !navigator.onLine
    ? existing : await navigator.serviceWorker.register(new URL('sw.js', root));
  const worker = registration.installing || registration.waiting || registration.active;
  if (!worker) throw new Error('No worker');
  if (worker.state !== 'activated') await new Promise((resolve, reject) => {
    const check = () => {
      if (worker.state === 'activated') resolve();
      if (worker.state === 'redundant') reject(new Error('Offline setup failed'));
    };
    worker.addEventListener('statechange', check);
    check();
  });
  return caches.open('benefitpredict-local-plans-v1');
}

export async function savePlan(cache, plan) {
  const key = new URL('saved/' + encodeURIComponent(plan.key), root).href;
  await cache.put(key, new Response(JSON.stringify(plan), {headers:{'Content-Type':'application/json'}}));
  return key;
}
