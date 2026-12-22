// The index maps a public county URL to its last complete release. No
// household details, user requests or search results are stored in it.
const indexName = 'bp-wa-downloads'; // Keep existing installed copies readable.
export async function countyWorker(scope, script) {
  const registration = await navigator.serviceWorker.register(script, {scope});
  const worker = registration.installing || registration.waiting || registration.active;
  if (!worker) throw Error('Offline worker unavailable');
  if (worker.state !== 'activated') await new Promise((resolve, reject) => {
    const check = () => {
      if (worker.state === 'activated') resolve();
      if (worker.state === 'redundant') reject(Error('Offline worker unavailable'));
    };
    worker.addEventListener('statechange', check);
    check();
  });
  return caches.open(indexName);
}

export async function replaceCounty(index, scope, entry, previous) {
  await index.put(scope, Response.json(entry));
  // Once committed, cleanup failure must never remove the new download.
  if (previous) await caches.delete(previous.cache).catch(() => {});
}

export async function saveQueue(queue, save, signal) {
  // Shell modules may enqueue their dependencies. Let every writer in the
  // batch settle before discarding a failed candidate.
  for (let n = 0; n < queue.size;) {
    signal.throwIfAborted();
    const batch = [...queue].slice(n, n + 5);
    const results = await Promise.allSettled(batch.map(save));
    const failed = results.find(result => result.status === 'rejected');
    if (failed) throw failed.reason;
    // New dependencies can arrive during the last partial batch.
    n += batch.length;
  }
  signal.throwIfAborted();
}

export function modules(source, base) {
  const assets = [];
  for (const match of source.matchAll(/(?:from\s+|import\(\s*)["'](\.{1,2}\/[^"']+\.m?js(?:\?v=[a-f0-9]+)?)["']/g)) {
    const link = new URL(match[1], base);
    if (link.origin === location.origin) assets.push(link);
  }
  return assets;
}
