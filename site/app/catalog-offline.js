import { additions } from '../us/additions.mjs?v=73df947d4a';
import { staticURL } from '../us/static-data.mjs?v=d024747df9';
import { exampleSources, surveyURL } from './benchmarks.js?v=e0047e8257';
import videoMarkets from '../us/video/markets.mjs';
import { guideURL } from './guides.js?v=a59285f344';
import { countyWorker, modules, replaceCounty, saveQueue } from './offline.js?v=b466922e8a';
import { marketplaceRelease, countyCatalog } from './releases.js?v=886bf3532f';

// Keep one public county shell. Saving a comparison is a separate, optional
// action. Never enumerate browser requests to decide what should be saved.
async function download({ state, county, year, scope, signal, file, mirror, progress }) {
  const index = await countyWorker(scope, '/household-sw.js');
  const name = 'bp-county-' + crypto.randomUUID();
  const cache = await caches.open(name);
  const settings = { signal, cache: 'no-store', credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error' };
  let bytes = 0;
  async function put(url, response) {
    if (!response.ok || response.redirected) throw Error();
    const size = (await response.clone().blob()).size;
    if (!size) throw Error();
    await cache.put(url, response);
    bytes += size;
    progress(bytes);
  }
  const base = new URL('/us/', location.origin);
  const url = path => new URL(path, base).href;
  const queue = new Set([scope, url('area.js'), url('index.html'), url('data/states.json'),
    guideURL(state), url('landscapes/' + state + '.svg'), url('/offline/icon-192.png'), url('/offline/icon-512.png')]);
  const dataURL = path => url(staticURL(path));
  queue.add(dataURL('prices/index.json'));
  if (videoMarkets.includes(state + year)) queue.add(url('video/' + state + year + '.json'));
  async function asset(link) {
    const response = await fetch(link, settings);
    const path = new URL(link).pathname;
    if (link === scope || path === '/us/index.html') {
      const doc = new DOMParser().parseFromString(await response.clone().text(), 'text/html');
      if (link === scope) {
        if (doc.documentElement.dataset.state !== state || doc.documentElement.dataset.county !== county)
          throw Error();
      } else if (!doc.querySelector('#workspace') || doc.body.dataset.usRelease !== document.body.dataset.usRelease) throw Error();
      for (const el of doc.querySelectorAll('script[src],link[rel=stylesheet],link[rel=icon]')) {
        const target = new URL(el.getAttribute('src') || el.getAttribute('href'), base);
        if (target.origin !== location.origin || (target.search && !/^\?v=[0-9a-f]+$/.test(target.search)))
          throw Error();
        queue.add(target.href);
      }
    } else if (/\.m?js$/.test(path)) {
      if (!/javascript/.test(response.headers.get('Content-Type'))) throw Error();
      for (const item of modules(await response.clone().text(), link)) {
        if (item.pathname !== '/wa/king/app.js') queue.add(item.href);
      }
    } else if (path.endsWith('.json')) {
      const data = await response.clone().json();
      if (link === dataURL('prices/index.json')) {
        for (const key of exampleSources(data, county).keys()) queue.add(dataURL('prices/' + key + '.json'));
      }
      if (path.endsWith('/states.json') && !data[state]) throw Error();
      if (path.endsWith('/' + state + '.json') && !data[county]) throw Error();
      if (file && link === dataURL('data/' + file + '.json') &&
          (data.year !== year || !Array.isArray(data.plans) || !data.plans.length)) throw Error();
    }
    await put(link, response);
  }
  try {
    if (mirror) {
      // CI and local development read the frozen site catalog.
      if (!/^[A-Z]{2}(?:27)?\/[a-zA-Z0-9_-]+$/.test(file)) throw Error();
      queue.add(dataURL('data/' + state + '.json'));
      queue.add(dataURL('data/' + file + '.json'));
    } else {
      // Use the same digest and join checks as the live calculator. A failed
      // verification must not advance the installed copy.
      const release = marketplaceRelease(async (link, options) => {
        const response = await fetch(link, { ...options, cache: 'no-store' });
        await put(link, response.clone());
        return response;
      });
      countyCatalog(await release.catalog(state, signal), state, county, year);
    }
    await saveQueue(queue, asset, signal);
    // Supplements are optional for earlier releases and for the offline base calculator.
    try {
      const entries = await additions(state, county, signal, put);
      for (const entry of Object.values(entries)) await entry.load();
    } catch { signal.throwIfAborted(); }
    // Survey examples are optional. Preserve a usable offline copy if
    // this separate public file is unavailable.
    try { await asset(surveyURL()); } catch { signal.throwIfAborted(); }
    const previous = await (await index.match(scope))?.json();
    signal.throwIfAborted();
    await replaceCounty(index, scope, {cache: name, bytes, saved: Date.now(), year}, previous);
    return bytes;
  } catch (error) {
    await caches.delete(name);
    throw error;
  }
}

export function offlineControls(root) {
  const save = root.querySelector('[data-save-area]');
  const remove = root.querySelector('[data-remove-area]');
  const status = root.querySelector('[role=status]');
  const size = bytes => (bytes / 1e6).toFixed(1) + ' MB';
  return async options => {
    const { state, county, signal, year } = options;
    const scope = new URL('./', location.href).href;
    if (!/^\/[a-z]{2}\/[a-z0-9-]+\/$/.test(location.pathname) || !/^[0-9]{5}$/.test(county) ||
        !navigator.serviceWorker || !window.caches) return;
    root.hidden = false;
    save.disabled = remove.disabled = false;
    remove.hidden = true;
    const display = message => { if (!signal.aborted) status.textContent = message; };
    const ready = bytes => {
      if (signal.aborted) return;
      remove.hidden = false;
      display(year + ' county calculator saved offline · ' + size(bytes));
    };
    display('');
    save.onclick = async () => {
      save.disabled = remove.disabled = true;
      try {
        display('Preparing public files…');
        ready(await download({ ...options, scope, progress: n => display('Saving ' + size(n)) }));
      } catch { display('Could not save this area. Any previous offline copy is unchanged.'); }
      finally { if (!signal.aborted) save.disabled = remove.disabled = false; }
    };
    remove.onclick = async () => {
      save.disabled = remove.disabled = true;
      try {
        const index = await caches.open('bp-wa-downloads');
        const entry = await (await index.match(scope))?.json();
        if (entry) {
          await index.delete(scope);
          await caches.delete(entry.cache);
          const registration = await navigator.serviceWorker.getRegistration(scope);
          if (registration?.scope === scope) await registration.unregister();
        }
        if (!signal.aborted) remove.hidden = true;
        display('Removed this offline calculator.');
      } catch { display('Could not remove this copy. Try again.'); }
      finally { if (!signal.aborted) save.disabled = remove.disabled = false; }
    };
    try {
      if (!await caches.has('bp-wa-downloads')) return;
      const entry = await (await (await caches.open('bp-wa-downloads')).match(scope))?.json();
      if (!entry || signal.aborted || save.disabled) return;
      if (entry.year === year) ready(entry.bytes);
      else {
        remove.hidden = false;
        display('Saved copy for ' + entry.year + '. Saving this year replaces it.');
      }
    } catch { display('Offline storage unavailable.'); }
  };
}
