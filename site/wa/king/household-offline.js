import { transferControls, cancelInstall, prepareInstall } from './household-transfer.js?v=20261220y';

const importFields = `
  <label>Household file<input type="file" accept=".bp" data-file></label>
  <label>Transfer key<input type="password" data-unlock autocomplete="off"></label>
  <button class="btn secondary" data-restore>Import household</button>
  <p class="small" role="status"></p>`;

import { WA_DATA } from '../data-base.js?v=1e1b98af6e';
import { RELEASE } from './code-lookup.js?v=40bbf24d6c';

const base = new URL('./', import.meta.url);
const scope = new URL('./', location.href).href;
const indexName = 'bp-wa-downloads';
const local = ['localhost', '127.0.0.1'].includes(location.hostname);
const publicFile = (release, path) => local
  ? new URL('/releases/' + release.version + '/WA/' + path, location.origin).href
  : release.base + path;

function dataFiles(slug) {
  const names = ['areas', 'area-leads', 'clinic-locations', 'clinic-prices', 'clinics',
    'community', 'complaints', 'doctors', 'hospital-prices', 'locations', 'marketplace',
    'meps', 'meta', 'pharmacies', 'pharmacy-finders', 'plans', 'practices', 'rx-identity',
    'services', 'zips'];
  const files = names.map(name => slug + '/data/' + name + '.json');
  files.push(slug + '/map/' + (slug === 'king' ? 'king' : 'county') + '.pmtiles',
    'apple-health/plans.json', 'apple-health/pdl.json', 'data/cash-prices.json', 'data/off-exchange.json');
  // Download every part. No plan, provider, ZIP or billing choice is sent.
  const lookup = ['index', slug + '/plans'];
  for (const letter of 'abcdefghijklmnop') lookup.push(slug + '/part-' + letter, 'cash/part-' + letter);
  return [...files.map(path => publicFile(WA_DATA, path)),
    ...lookup.map(path => publicFile(RELEASE, path + '.json.gz'))];
}

async function download(slug, progress, signal) {
  const {prepare} = await import('/offline/storage.js');
  await prepare();
  const registration = await navigator.serviceWorker.register('/wa/household-sw.js', {scope});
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
  const index = await caches.open(indexName);
  const name = 'bp-wa-' + slug + '-' + crypto.randomUUID();
  const cache = await caches.open(name);
  let bytes = 0, completed = 0;
  const queue = new Set([scope, new URL('household.webmanifest', scope).href,
    new URL('/offline/icon-192.png', scope).href, new URL('/offline/icon-512.png', scope).href,
    ...dataFiles(slug)]);
  for (const asset of ['mark.svg', 'sound.svg', 'map/vendor/maplibre-gl.css',
    'map/vendor/maplibre-gl.js', 'map/vendor/pmtiles.js']) queue.add(new URL(asset, base).href);

  async function save(url) {
    let response = await fetch(url, {cache:'no-store', signal});
    if (!response.ok && local && new URL(url).pathname.startsWith('/releases/')) {
      url = 'https://data.benefitpredict.org' + new URL(url).pathname;
      response = await fetch(url, {cache:'no-store', signal});
    }
    if (!response.ok || response.redirected) throw Error('Download failed for ' + url);
    const blob = await response.clone().blob();
    if (!blob.size) throw Error('Empty file');
    const path = new URL(url).pathname;
    if (url === scope) {
      const html = await blob.text();
      const doc = new DOMParser().parseFromString(html, 'text/html');
      if (!doc.querySelector('#have') || !doc.querySelector('#find')) throw Error('Wrong page');
      // Network fallback can happen even when navigator.onLine is true.
      // Only the cached page should start in the saved care view.
      const headers = new Headers(response.headers);
      headers.delete('content-encoding');
      headers.delete('content-length');
      response = new Response(html.replace('<head>', '<head><meta name="offline-copy" content="true">'), {headers});
      for (const el of doc.querySelectorAll('script[src],link[rel=stylesheet]')) {
        const asset = new URL(el.getAttribute('src') || el.getAttribute('href'), scope);
        if (asset.href.startsWith(base.href)) queue.add(asset.href);
      }
    } else if (path.endsWith('.js') && !path.includes('/vendor/')) {
      // Follow versioned static modules and lazy imports such as Find care.
      const source = await blob.text();
      for (const match of source.matchAll(/(?:from\s+|import\(\s*)["'](\.{1,2}\/[^"']+\.js(?:\?[^"']*)?)["']/g)) {
        const asset = new URL(match[1], url);
        if (asset.origin === location.origin) queue.add(asset.href);
      }
    } else if (path.endsWith('.json')) JSON.parse(await blob.text());
    else if (path.endsWith('.gz')) {
      const header = new Uint8Array(await blob.slice(0, 2).arrayBuffer());
      if (header[0] === 31 && header[1] === 139) {
        await new Response(blob.stream().pipeThrough(new DecompressionStream('gzip'))).json();
      } else JSON.parse(await blob.text());
    } else if (path.endsWith('.pmtiles') && await blob.slice(0,7).text() !== 'PMTiles') throw Error('Invalid map');
    await cache.put(url, response);
    bytes += blob.size;
    progress(++completed, bytes);
  }

  // Keep the old complete set available until the replacement is ready.
  try {
    while (completed < queue.size) {
      signal.throwIfAborted();
      const batch = [...queue].slice(completed, completed + 5).map(save);
      const results = await Promise.allSettled(batch);
      const failure = results.find(result => result.status === 'rejected');
      if (failure) throw failure.reason;
    }
    signal.throwIfAborted();
    const entry = {cache: name, bytes, saved: Date.now(), release: WA_DATA.version};
    const previous = await (await index.match(scope))?.json();
    await index.put(scope, Response.json(entry));
    // Once committed, cleanup failure must never remove the new download.
    if (previous) await caches.delete(previous.cache).catch(() => {});
    return entry;
  } catch (error) {
    await caches.delete(name);
    throw error;
  }
}

export function householdOffline({slug, county, modal, remembering, clearRates, saveRates, store, downloadStore, downloadChoices, openCoverage, persist}) {
  const button = document.getElementById('household-offline');
  const apple = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  let installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  const appleSetup = apple && !installed;
  const options = {store, remembering, downloadStore};
  let prompt;
  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault();
    prompt = event;
    refresh();
  });
  window.addEventListener('appinstalled', () => { installed = true; prompt = null; refresh(); });
  let entry, controller, message = '';
  const mb = bytes => (bytes / 1e6).toFixed(1) + ' MB';
  const supported = 'serviceWorker' in navigator && 'caches' in window && window.isSecureContext;
  const panel = () => document.getElementById('county-download');
  function refresh() {
    button.textContent = entry ? 'Manage offline access' : 'Save for offline use';
    const root = panel();
    if (!root) return;
    root.querySelector('[role=status]').textContent = message ||
      (!navigator.onLine && !entry ? 'Connect to the internet to download this county.' : '');
    root.querySelector('[data-info]').textContent = entry
      ? 'Saved ' + new Date(entry.saved).toLocaleDateString() + ' · ' + mb(entry.bytes) +
        (entry.release !== WA_DATA.version ? ' · Update available' : '') : '';
    const {active, members, careOnly} = downloadChoices();
    const missing = members.filter(person => !person.ready);
    const savedId = remembering() && localStorage.getItem(downloadStore);
    const savedPerson = members.find(p => p.id === savedId);
    const ready = remembering() && (savedId ? savedPerson?.ready : !missing.length);
    root.querySelector('[data-launch]').hidden = !entry || !ready || !!controller || !!installed;
    if (entry && ready) root.querySelector('[data-info]').prepend((savedId ? savedPerson.name : 'Whole household') + ' · ');
    const one = root.querySelector('[data-save=one]');
    const all = root.querySelector('[data-save=all]');
    const unavailable = !remembering() || !navigator.onLine || !!controller;
    one.disabled = unavailable || !active?.ready;
    all.disabled = unavailable || !!missing.length;
    one.querySelector('small').textContent = active ? active.name + ' · ' + active.plan : 'Select a person';
    all.querySelector('small').textContent = members.length === 1 ? '1 person' : members.length + ' people';
    const pending = root.querySelector('[data-missing]');
    pending.replaceChildren();
    if (missing.length) {
      pending.textContent = members.length <= 1 ? 'Choose coverage before downloading.' : 'Choose coverage for everyone before downloading the whole household.';
      for (const person of missing) {
        const item = document.createElement(!careOnly && navigator.onLine ? 'button' : 'p');
        item.className = item.tagName === 'BUTTON' ? 'link' : 'small';
        item.textContent = person.name + ' · ' + person.plan;
        item.onclick = () => openCoverage(person.id);
        pending.append(item);
      }
    }
    root.querySelector('[data-cancel]').hidden = !controller;
    if (!entry) root.querySelector('[data-again]')?.remove();
    const auto = root.querySelector('[data-auto]');
    if (auto) auto.disabled = !!controller || root.querySelector('[data-prepare]').disabled;
    root.querySelector('[data-options]').hidden = !!controller || !!root.querySelector('[data-again]');
    all.hidden = members.length <= 1;
    one.querySelector('span').textContent = all.hidden ? (entry ? 'Update download' : 'Save for offline use') : 'Just this person';
    one.classList.toggle('secondary', !all.hidden);
    root.querySelector('[data-install]').hidden = !prompt;
    root.querySelector('[data-help]').hidden = !!prompt;
    root.querySelector('[data-delete]').hidden = !!controller || !entry;
  }
  async function check() {
    if (!supported) return;
    try {
      if (!await caches.has(indexName)) { entry = null; refresh(); return; }
      const index = await caches.open(indexName);
      entry = await (await index.match(scope))?.json();
      if (entry && (!await caches.has(entry.cache) || !(await navigator.serviceWorker.getRegistration(scope))?.active)) entry = null;
      refresh();
    } catch { message = 'This browser is blocking offline storage.'; }
  }
  if (installed) document.body.classList.add('household-app');
  const checked = check();
  window.addEventListener('pageshow', event => { if (event.persisted) check(); });
  window.addEventListener('online', refresh);
  window.addEventListener('offline', refresh);
  button.onclick = () => {
    if (!supported) return modal('Offline access', '<p>Open this calculator over HTTPS in a browser with offline storage enabled.</p>');
    modal('Download for offline use', `
      <div id="county-download">
        <p>Save estimates, benefits and the ${county} County care map. A new download replaces the previous one for this county.</p>
        ${appleSetup && remembering() ? `<div data-method>
          <label class="check"><input type="checkbox" data-auto checked> Set up the Home Screen app automatically</label>
          <p class="small">Experimental. The app’s launch link contains an encrypted copy of your selected details. It may persist or sync across devices. A separate key cookie expires after 10 minutes. Use a trusted device and don’t share the link. Uncheck to transfer by file instead.</p>
        </div>` : ''}
        <div data-options>
          <button class="btn secondary" data-save="one"><span></span><small></small></button>
          <button class="btn" data-save="all">Whole household<small></small></button>
          <div data-missing></div>
        </div>
        <button class="btn secondary" data-cancel hidden>Cancel download</button>
        <p class="small">${remembering() ? 'Includes public county files' + (slug === 'king' ? ' (about 40 MB)' : '') + '. Look up workplace prices before going offline.' : 'Turn on Remember my details in Privacy to save your selected coverage.'}</p>
        <p data-info></p><p role="status"></p>
        <div data-launch hidden>
          <button class="btn" data-install hidden>Add to Home Screen</button>
          <div data-help>
            ${appleSetup ? `<div data-apple>
              <strong>Add to Home Screen</strong>
              <p>In Safari, tap <b>Share → Add to Home Screen</b>. Leave <b>Open as Web App</b> on and tap <b>Add</b>.</p>
              <p data-next>Open the new icon while online. If prompted, import your encrypted file.</p>
              <button class="link" data-prepare>Prepare automatic setup</button>
              <button class="link" data-stop hidden>Cancel automatic setup</button>
            </div>` : '<p class="small">Use your browser’s Install app or Add to Home screen option, or bookmark saved care.</p>'}
            <a class="link" data-open-care href="./?care">Open saved care in this browser</a>
          </div>
        </div>
        ${remembering() ? `<details data-transfer>
          <summary>Import or export an encrypted file</summary>
          <p class="small">Export from the browser where you saved your plan. Keep the file on this device. It includes saved household details, plans, care and spending. County downloads and workplace rate lookups stay separate.</p>
          <button class="btn secondary" data-backup>Save encrypted file</button>
          <label hidden>Transfer key · tap to select and copy<input readonly data-secret autocomplete="off"></label>
          <p class="small">On first launch, the app asks for the file and key if automatic setup didn’t work. Delete the file when finished.</p>
          ${importFields}
        </details>` : ''}

        <button class="link" data-delete hidden>Remove download</button>
        <p class="small">Use this same browser and profile to reopen saved care. Update your download when prices change.</p>
      </div>`);
    refresh();
    const dialog = panel();
    const auto = dialog.querySelector('[data-auto]');
    const next = dialog.querySelector('[data-next]');
    const prepare = dialog.querySelector('[data-prepare]');
    const stop = dialog.querySelector('[data-stop]');
    function manual(reason) {
      if (!next) return;
      next.textContent = reason;
      prepare.hidden = false;
      stop.hidden = true;
      const details = dialog.querySelector('[data-transfer]');
      if (details) details.open = true;
    }
    async function setup() {
      if (!auto || !remembering() || !entry) return;
      prepare.disabled = true;
      auto.disabled = true;
      next.textContent = 'Preparing automatic setup…';
      try {
        await prepareInstall(options, () => manual('Automatic setup expired. Prepare again or import a file.'));
        next.textContent = 'Open the new icon within 10 minutes while online. The app will restore your details and download the public county files again.';
        prepare.hidden = true;
        stop.hidden = false;
      } catch {
        manual('Automatic setup is unavailable. Export your file and save the key before installing.');
      } finally { prepare.disabled = false; auto.disabled = false; }
    }
    if (auto) {
      if (document.querySelector('link[rel=manifest]').href.startsWith('blob:')) {
        prepare.hidden = true;
        stop.hidden = false;
        next.textContent = 'Open the icon within 10 minutes of preparing setup. If it expires, import your file.';
      }
      prepare.onclick = () => { auto.checked = true; setup(); };
      stop.onclick = () => { cancelInstall(); auto.checked = false; manual('Export a file and save the key before installing.'); };
      auto.onchange = () => {
        if (!auto.checked) stop.click();
        else if (entry) setup();
      };
    }
    const transfer = panel().querySelector('[data-transfer]');
    if (transfer) {
      transferControls(transfer, options);
      document.getElementById('modal').addEventListener('close', () => transfer.remove(), {once:true});
    }
    panel().querySelector('[data-install]').onclick = async () => {
      const event = prompt;
      if (!event) return;
      prompt = null;
      try { await event.prompt(); } finally { refresh(); }
    };
    panel().querySelector('[data-cancel]').onclick = () => controller?.abort();
    for (const choice of panel().querySelectorAll('[data-save]')) choice.onclick = async () => {
      if (controller || !remembering()) return;
      const {active, members} = downloadChoices();
      const single = choice.dataset.save === 'one';
      if (!active?.ready || (!single && members.some(person => !person.ready))) return refresh();
      controller = new AbortController();
      message = 'Preparing download…';
      refresh();
      try {
        persist();
        entry = await download(slug, (count, bytes) => {
          message = 'Saving ' + count + ' files · ' + mb(bytes);
          refresh();
        }, controller.signal);
        if (!remembering()) throw Error('Saving disabled');
        if (single) localStorage.setItem(downloadStore, active.id);
        else localStorage.removeItem(downloadStore);
        const ratesSaved = saveRates();
        if (auto?.checked) await setup();
        else if (auto) manual('Export a file and save the key before installing.');
        message = 'Ready offline on this device.';
        const dialog = panel();
        if (dialog && document.getElementById('modal').open) {
          const again = document.createElement('button');
          again.className = 'link';
          again.dataset.again = '';
          again.textContent = 'Change download';
          const method = dialog.querySelector('[data-method]');
          if (method) method.hidden = true;
          again.onclick = () => { if (method) method.hidden = false; again.remove(); message = ''; refresh(); };
          dialog.querySelector('[data-launch]').after(again);
          document.getElementById('modal').scrollTop = 0;
        }
        if (ratesSaved === false) message += ' Workplace prices could not be saved. Check browser storage.';
      } catch (error) {
        if (!controller.signal.aborted) console.warn('County download failed', error);
        message = controller.signal.aborted ? 'Download canceled.' : 'Could not save all files. Check your connection and available storage, then retry.';
        if (entry) message += ' Your previous download is still available.';
      } finally { controller = null; refresh(); }
    };
    panel().querySelector('[data-delete]').onclick = async () => {
      if (!entry || controller) return;
      try {
        const index = await caches.open(indexName);
        await index.delete(scope);
        await caches.delete(entry.cache);
        entry = null;
        cancelInstall();
        localStorage.removeItem(downloadStore);
        clearRates();
        const registration = await navigator.serviceWorker.getRegistration(scope);
        if (registration?.scope === scope) await registration.unregister();
        message = 'Download removed. Manage saved household details in Privacy.';
        refresh();
      } catch { message = 'Could not remove this download. Try again.'; refresh(); }
    };
  };
  async function firstLaunch(ready, imported) {
    if (!installed || !remembering()) return;
    if (!ready) {
      const section = document.getElementById('coverage-required');
      section.querySelector('h2').textContent = 'Import your household';
      section.querySelector('p').textContent = 'Automatic setup didn’t finish. In your original browser, open the plan overview, choose Manage offline access, then export an encrypted file. Select it here and enter its separate key.';
      section.querySelector('#restore-coverage').hidden = true;
      section.querySelector('#restore-coverage').insertAdjacentHTML('beforebegin',
        '<div data-import>' + importFields + '</div>');
      transferControls(section.querySelector('[data-import]'), options);
      return;
    }
    if (!imported) return;
    await checked;
    if (entry || !remembering()) return;
    const note = document.createElement('div');
    note.className = 'panel';
    note.id = 'install-progress';
    note.setAttribute('role','status');
    document.getElementById('care-header').before(note);
    note.textContent = 'Household restored. Preparing offline care…';
    controller = new AbortController();
    try {
      entry = await download(slug, (_, bytes) => {
        note.textContent = 'Household restored. Saving offline care · ' + mb(bytes);
      }, controller.signal);
      note.textContent = 'Your household is ready offline.';
      setTimeout(() => note.remove(),6000);
    } catch {
      note.textContent = 'Household restored. Connect to the internet to finish saving offline care. ';
      const retry = document.createElement('button');
      retry.className = 'link';
      retry.textContent = 'Try again';
      retry.onclick = () => { note.remove(); firstLaunch(ready, true); };
      note.append(retry);
    } finally { controller = null; refresh(); }
  }
  return {hasDownload:() => !!entry, firstLaunch};
}
