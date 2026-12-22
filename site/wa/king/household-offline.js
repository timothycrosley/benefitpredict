import { medicareUrl } from "../../medicare.js?v=82d0c44bb3";
import { transferControls, cancelInstall } from './household-transfer.js?v=9d56303a08';

import { reviewDownload, snapshot } from './coverage-changes.js?v=db572f5fc3';
import { rateMoney, changeText } from './saved-care.js?v=9dd965b9ed';
import { installGuide } from './install-guide.js?v=fe98db4c06';

const importFields = `
  <label>Household file<input type="file" accept=".bp" data-file></label>
  <label>Transfer key<input type="password" data-unlock autocomplete="off"></label>
  <button class="btn secondary" data-restore>Import household</button>
  <p class="small" role="status"></p>`;

import { WA_DATA } from '../data-base.js?v=6d6d09de78';
import { RELEASE } from './code-lookup.js?v=cd3201b405';

const base = new URL('./', import.meta.url);
const scope = new URL('./', location.href).href;
const indexName = 'bp-wa-downloads';
const local = ['localhost', '127.0.0.1'].includes(location.hostname);
const publicFile = (release, path) => local
  ? new URL('/releases/' + release.version + '/WA/' + path, location.origin).href
  : release.base + path;

function dataFiles(slug, siteRelease, codeRelease) {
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
  return [...files.map(path => publicFile(siteRelease, path)),
    ...lookup.map(path => publicFile(path.startsWith('cash/') ?
      {version: codeRelease.cashVersion, base: codeRelease.cashBase} : codeRelease, path + '.json.gz'))];
}

async function download(slug, progress, signal, compare) {
  // An installed app may have pinned an older version of these modules.
  // Fetch the new public release pointers before assembling a replacement.
  const stamp = Date.now();
  let siteRelease = WA_DATA, codeRelease = RELEASE;
  if (compare) {
    const [site, codes] = await Promise.all([
      import('../data-base.js?refresh=' + stamp), import('./code-lookup.js?refresh=' + stamp)
    ]);
    siteRelease = site.WA_DATA;
    codeRelease = codes.RELEASE;
  }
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
  const queue = new Set([scope, new URL('household.webmanifest', scope).href, new URL('app-only.webmanifest', scope).href,
    new URL('/offline/icon-192.png', scope).href, new URL('/offline/icon-512.png', scope).href,
    new URL(medicareUrl(location.hostname),location.origin).href, ...dataFiles(slug,siteRelease,codeRelease)]);
  for (const asset of ['mark.svg', 'sound.svg', 'map/vendor/maplibre-gl.css',
    'map/vendor/maplibre-gl.js', 'map/vendor/pmtiles.js']) queue.add(new URL(asset, base).href);

  async function save(url) {
    const source = url === scope ? scope + '?download=' + stamp : url;
    let response = await fetch(source, {cache:'no-store', signal});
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
      if (!doc.querySelector('#household-offline') || !doc.querySelector('#have') || !doc.querySelector('#find')) throw Error('Wrong page');
      // Network fallback can happen even when navigator.onLine is true.
      // Only the cached page should start in the saved care view.
      const headers = new Headers(response.headers);
      headers.delete('content-encoding');
      headers.delete('content-length');
      response = new Response(html.replace('<head>', '<head><meta name="offline-copy" content="true">'), {headers});
      for (const el of doc.querySelectorAll('script[src],link[rel=stylesheet]')) {
        const asset = new URL(el.getAttribute('src') || el.getAttribute('href'), scope);
        if (asset.href.startsWith(base.href) ||
            (asset.origin === location.origin && asset.pathname === '/app/entry.js')) queue.add(asset.href);
      }
    } else if (path.endsWith('.js') && !path.includes('/vendor/')) {
      // Follow versioned static modules and lazy imports such as Find care.
      const source = await blob.text();
      for (const match of source.matchAll(/(?:from\s+|import\(\s*)["'](\.{1,2}\/[^"']+\.js(?:\?[^"']*)?)["']/g)) {
        const asset = new URL(match[1], url);
        if (asset.origin === location.origin && asset.search !== '?refresh=' &&
            asset.pathname !== '/us/national.js') queue.add(asset.href);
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
    const entry = {cache: name, bytes, saved: Date.now(), release: siteRelease.version, updater: true};
    const previous = await (await index.match(scope))?.json();
    if (compare) {
      if (!previous || !await caches.has(previous.cache)) throw Error('Missing previous download');
      const before = await snapshot(await caches.open(previous.cache),slug);
      const after = await snapshot(cache,slug);
      await compare(before,after,entry.cache);
    }
    signal.throwIfAborted();
    await index.put(scope, Response.json(entry));
    // Once committed, cleanup failure must never remove the new download.
    if (previous) await caches.delete(previous.cache).catch(() => {});
    return entry;
  } catch (error) {
    await caches.delete(name);
    throw error;
  }
}

export function householdOffline({slug, county, modal, remembering, clearRates, saveRates, store, downloadStore, downloadChoices, openCoverage, persist, updatePrices}) {
  const button = document.getElementById('household-offline');
  const shortcut = document.getElementById('app-update');
  const updateControls = `
    <div data-info></div>
    <p class="small" data-update-help hidden>Refresh the app and ${county} County data without changing your household. We’ll check saved medicines and providers, new coverage or lifted approval requirements for cash care, missing prices, and base price increases over 20%.</p>
    <button type="button" class="btn" data-update hidden>Update app and data</button>`;
  const guide = installGuide();
  let installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  const appleSetup = guide.apple && !installed;
  const options = {store, remembering, downloadStore};
  let prompt;
  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault();
    prompt = event;
    refresh();
  });
  window.addEventListener('appinstalled', () => { installed = true; prompt = null; refresh(); });
  let entry, controller, message = '', retryUpdate = false;
  const mb = bytes => (bytes / 1e6).toFixed(1) + ' MB';
  const supported = 'serviceWorker' in navigator && 'caches' in window && window.isSecureContext;
  const panel = () => document.getElementById('county-download');
  // A one-use, tab-local handoff. No household data goes into URLs or the
  // public download index. Only resume if this exact replacement committed.
  const updateKey = store + '.update';
  async function resumeUpdate() {
    try {
      const raw = sessionStorage.getItem(updateKey);
      if (!raw) return false;
      sessionStorage.removeItem(updateKey);
      const pending = JSON.parse(raw);
      await checked;
      if (!remembering() || !entry || pending.cache !== entry.cache) return false;
      report = pending.report;
      return true;
    } catch { return false; }
  }
  function compareFor(singleId, reload = false) {
    return async (before,after,cache) => {
      if (!remembering()) throw Error('Saving disabled');
      const people = JSON.parse(localStorage.getItem(store))?.people;
      if (!people?.length) throw Error('Household unavailable');
      report = await reviewDownload(before,after,people,county,singleId);
      if (!remembering()) throw Error('Saving disabled');
      if (reload) {
        // Capture the current member and tab even if the dialog was closed
        // during the download. A storage failure leaves the old cache intact.
        persist();
        sessionStorage.setItem(updateKey, JSON.stringify({cache,report}));
      }
    };
  }
  let report;
  function showReport(resumed = false) {
    if (!report || !remembering()) return;
    const {changes,prices} = report;
    let saved = true;
    if (prices.length) {
      try { updatePrices(prices); persist(); } catch { saved = false; }
    }
    report = null;
    const notice = document.createElement('section');
    notice.className = 'update-report';
    notice.setAttribute('role','status');
    const heading = document.createElement('strong');
    heading.textContent = changes.length ? 'Review changes to your saved care' : 'Updated successfully';
    notice.append(heading);
    const list = document.createElement('ul');
    for (const change of changes) {
      const item = document.createElement('li');
      const text = change.kind === 'price'
        ? rateMoney(change.prior)+' → '+rateMoney(change.current)+' ('+changeText(change.prior,change.current)+')'
        : change.kind === 'missing-price' ? 'no comparable price in this download'
        : change.kind === 'approval-removed' ? 'saved as cash. Prior authorization is no longer listed as required'
        : change.kind === 'now-covered' ? (change.saved ? 'saved as cash. Now listed as covered' : 'previously unlisted, now listed as covered') + (change.approval ? ' with prior authorization' : '')
        : change.kind === 'medicine' ? 'no longer listed on the drug benefit' :
        change.kind === 'pharmacy' ? 'no longer listed for this plan' : 'no longer shown as a direct network match';
      item.textContent = change.personPlan + ' · ' + change.name + ' — ' + text;
      list.append(item);
    }
    if (changes.length) notice.append(list);
    const detail = document.createElement('p');
    detail.textContent = changes.length ? 'Listings can be incomplete. Confirm with your insurer before changing care.' : '';
    if (changes.some(c=>c.kind==='price' || c.kind==='missing-price')) {
      detail.textContent += ' Review base prices and compare nearby providers in Benefits → Saved care.';
    }
    if (!saved) detail.textContent += ' Price history could not be saved. Check available storage.';
    if (changes.length || !saved) {
      const dismiss = document.createElement('button');
      dismiss.type = 'button';
      dismiss.className = 'link';
      dismiss.textContent = 'Dismiss';
      dismiss.onclick = () => notice.remove();
      notice.append(detail,dismiss);
    } else {
      notice.classList.add('update-success');
      setTimeout(() => notice.remove(), 4000);
    }
    document.querySelector('.update-report')?.remove();
    const root = panel();
    const dialog = document.getElementById('modal');
    if (root && dialog.open) {
      root.prepend(notice);
      dialog.scrollTop = 0;
      dialog.addEventListener('close', () => {
        if (remembering() && notice.isConnected) document.getElementById('workspace').before(notice);
      }, {once:true});
    } else {
      document.getElementById('workspace').before(notice);
      if (resumed) requestAnimationFrame(() => notice.scrollIntoView({block:'nearest'}));
    }
  }
  function refresh() {
    shortcut.hidden = !entry || !remembering();
    button.textContent = entry ? 'Manage offline access' : 'Save for offline use';
    const root = panel();
    if (!root) return;
    root.querySelector('p[role=status]').textContent = message ||
      (!navigator.onLine ? 'Connect to the internet to download or update county data.' : '');
    root.querySelector('[data-info]').textContent = entry
      ? 'Last updated ' + new Date(entry.saved).toLocaleString(undefined, {dateStyle:'medium', timeStyle:'short'}) +
        '\nCurrent download · ' + mb(entry.bytes) +
        (entry.release !== WA_DATA.version ? ' · Update available' : '') : '';
    const {active, members, careOnly} = downloadChoices();
    const missing = members.filter(person => !person.ready);
    const savedId = remembering() && localStorage.getItem(downloadStore);
    const savedPerson = members.find(p => p.id === savedId);
    const ready = remembering() && (savedId ? savedPerson?.ready : !missing.length);
    const unavailable = !remembering() || !navigator.onLine || !!controller;
    const update = root.querySelector('[data-update]');
    update.hidden = !entry || !ready || !!controller || !!root.querySelector('[data-again]');
    update.disabled = unavailable;
    update.textContent = retryUpdate ? 'Retry update' : 'Update app and data';
    root.querySelector('[data-update-help]').hidden = update.hidden;
    root.querySelector('[data-cancel]').hidden = !controller;
    if (root.hasAttribute('data-quick')) {
      if (!navigator.onLine && !controller) update.hidden = true;
      if (root.querySelector('.update-report')) {
        update.hidden = true;
        root.querySelector('[data-update-help]').hidden = true;
      } else if (!controller && (!entry || !ready)) {
        root.querySelector('p[role=status]').textContent = 'Save your selected coverage under Benefits to update this device.';
      }
      return;
    }
    root.querySelector('[data-launch]').hidden = !entry || !ready || !!controller || !!installed;
    if (entry && ready) root.querySelector('[data-info]').prepend((savedId ? savedPerson.name : 'Whole household') + ' · ');
    const one = root.querySelector('[data-save=one]');
    const all = root.querySelector('[data-save=all]');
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
    root.querySelector('[data-phone]')?.toggleAttribute('hidden', !!controller || !remembering());
    root.querySelector('[data-empty]')?.toggleAttribute('hidden', !!controller);
    if (!entry) root.querySelector('[data-again]')?.remove();
    const auto = root.querySelector('[data-auto]');
    if (auto) {
      root.querySelector('[data-method]').hidden = !!controller;
      auto.disabled = !!controller;
      root.querySelector('[data-prepare]').hidden = !auto.checked;
      root.querySelector('[data-manual]').hidden = auto.checked;
      root.querySelector('[data-disclaimer]').hidden = !auto.checked;
    }
    root.querySelector('[data-options]').hidden = !!controller || !!root.querySelector('[data-again]') || (!!entry && (careOnly || (ready && members.length === 1)));
    all.hidden = members.length <= 1;
    one.querySelector('span').textContent = all.hidden ? (entry ? 'Update download' : 'Save for offline use') : 'Just this person';
    one.classList.toggle('secondary', !all.hidden);
    root.querySelector('[data-install]').hidden = !prompt || !!auto;
    root.querySelector('[data-help]').hidden = !!prompt && !auto;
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
  async function updateDownload() {
    if (controller || !navigator.onLine || !remembering() || !entry) return;
    controller = new AbortController();
    report = null;
    retryUpdate = false;
    message = 'Checking for current county data…';
    refresh();
    try {
      persist();
      const singleId = localStorage.getItem(downloadStore);
      entry = await download(slug, (_,bytes) => {
        message = 'Updating offline data · ' + mb(bytes);
        refresh();
      },controller.signal,compareFor(singleId,true));
    } catch {
      report = null;
      try { sessionStorage.removeItem(updateKey); } catch { /* Storage blocked. */ }
      retryUpdate = !controller.signal.aborted;
      message = (controller.signal.aborted ? 'Update canceled.' : 'Could not finish the update.') + ' Your previous download is still available.';
      controller = null;
      refresh();
      if (retryUpdate && !document.getElementById('modal').open) shortcut.click();
      return;
    }
    location.reload();
  }
  function bindUpdate() {
    panel().querySelector('[data-cancel]').onclick = () => controller?.abort();
    panel().querySelector('[data-update]').onclick = updateDownload;
  }
  shortcut.onclick = () => {
    if (!controller && !retryUpdate) message = '';
    modal('Update BenefitPredict', `
      <div id="county-download" data-quick>
        ${updateControls}
        <button type="button" class="btn secondary" data-cancel hidden>Cancel update</button>
        <p role="status"></p>
      </div>`);
    bindUpdate();
    refresh();
  };
  button.onclick = () => {
    if (!supported) return modal('Offline access', '<p>Open this calculator over HTTPS in a browser with offline storage enabled.</p>');
    modal('Download for offline use', `
      <div id="county-download">
        <p>Save benefits, estimates and the ${county} County care map${slug === 'king' ? ' (about 40 MB)' : ''}. A new download replaces this county’s previous copy.</p>
        ${appleSetup && remembering() ? `<div data-method>
          <label class="check"><input type="checkbox" data-auto checked> Set up the Home Screen app automatically</label>
          <p class="small" data-disclaimer>Experimental. The encrypted setup link may persist or sync across devices. Its separate key cookie expires in 10 minutes. Use a trusted device and keep the link private.</p>
        </div>` : ''}
        ${!installed && !appleSetup ? '<p class="small">On a shared device, anyone using this browser profile may see your plans and spending. An installed app may share this browser’s saved details or ask for an encrypted file.</p>' : ''}
        ${!installed && !appleSetup && !downloadChoices().careOnly && !/Android/.test(navigator.userAgent) && remembering()
          ? '<button class="btn secondary" data-phone>Get on your phone · QR code</button>' : ''}
        ${updateControls}
        <div data-options>
          <button class="btn secondary" data-save="one"><span></span><small></small></button>
          <button class="btn" data-save="all">Whole household<small></small></button>
          <div data-missing></div>
        </div>
        ${!installed ? '<div data-empty><a class="link" href="./install.html">Install app only, without my data →</a></div>' : ''}
        <button class="btn secondary" data-cancel hidden>Cancel download</button>
        ${!remembering() ? '<p>Turn on Remember my details in Privacy to save your selected coverage.</p>' :
          downloadChoices().members.some(p=>p.workplace) ? '<p class="small">Look up workplace prices before going offline.</p>' : ''}
        <p role="status"></p>
        <div data-launch hidden>
          <button class="btn" data-install hidden>Add to Home Screen</button>
          <div data-help>
            ${appleSetup && remembering() ? `<button class="btn" data-prepare>Prepare automatic setup</button>
              <div data-manual hidden><p data-next></p>${guide.html}</div>` :
              guide.html + '<p class="small">Open the app online the first time. Import your file if prompted.</p>'}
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

      </div>`);
    refresh();
    const dialog = panel();
    dialog.querySelector('[data-phone]')?.addEventListener('click', async e=>{
      const control = e.currentTarget;
      control.disabled = true;
      try {
        const {phoneSetup} = await import('./qr-send.js?v=aa6920184f');
        if (dialog.isConnected && dialog.closest('dialog').open && remembering() && !controller)
          phoneSetup({modal,slug,options,downloadChoices,persist});
      } catch {
        control.disabled = false;
        dialog.querySelector('[role=status]').textContent = 'Couldn’t open phone setup. Try again online.';
      }
    });
    dialog.querySelector('[data-empty] a')?.addEventListener('click', cancelInstall);
    const auto = dialog.querySelector('[data-auto]');
    function setup() {
      if (!auto || !remembering() || !entry) return;
      try {
        sessionStorage.setItem(store + '.prepare', String(Date.now()));
        location.assign('./setup.html');
      } catch { manual('Automatic setup needs session storage. Use an encrypted file instead.'); }
    }
    function manual(reason) {
      auto.checked = false;
      cancelInstall();
      dialog.querySelector('[data-next]').textContent = reason;
      dialog.querySelector('[data-transfer]').open = true;
      refresh();
    }
    if (auto) {
      dialog.querySelector('[data-method]').after(dialog.querySelector('[data-launch]'));
      dialog.querySelector('[data-prepare]').onclick = setup;
      auto.onchange = () => {
        if (!auto.checked) manual('Export your file and save its key before installing.');
        else {
          dialog.querySelector('[data-transfer]').open = false;
          refresh();
        }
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
    bindUpdate();
    for (const choice of panel().querySelectorAll('[data-save]')) choice.onclick = async () => {
      if (controller || !remembering()) return;
      const {active, members} = downloadChoices();
      const single = choice.dataset.save === 'one';
      if (!active?.ready || (!single && members.some(person => !person.ready))) return refresh();
      controller = new AbortController();
      report = null;
      message = 'Preparing download…';
      refresh();
      try {
        persist();
        entry = await download(slug, (count, bytes) => {
          message = 'Saving ' + count + ' files · ' + mb(bytes);
          refresh();
        }, controller.signal, entry ? compareFor(single ? active.id : null) : undefined);
        if (!remembering()) throw Error('Saving disabled');
        if (single) localStorage.setItem(downloadStore, active.id);
        else localStorage.removeItem(downloadStore);
        const ratesSaved = saveRates();
        const alert = report?.changes.length;
        showReport();
        message = 'Ready offline on this device.';
        if (auto?.checked) {
          // Keep any coverage changes visible until the user chooses to proceed.
          if (!alert && ratesSaved !== false) setup();
          if (ratesSaved === false) message += ' Workplace prices could not be saved. Check browser storage.';
          return;
        }
        if (auto) manual('Export a file and save the key before installing.');
        const dialog = panel();
        if (dialog && document.getElementById('modal').open) {
          const again = document.createElement('button');
          again.className = 'link';
          again.dataset.again = '';
          again.textContent = 'Change download';
          again.hidden = members.length === 1;
          again.onclick = () => { again.remove(); message = ''; refresh(); };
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
        document.querySelector('.update-report')?.remove();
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
  async function firstLaunch(ready, imported, issue) {
    if (report) showReport(true);
    if ((!installed && location.search !== '?care=import') || !remembering()) return;
    if (!ready) {
      const section = document.getElementById('coverage-required');
      section.querySelector('h2').textContent = 'Import your household';
      section.querySelector('p').textContent = (issue || 'Your saved plan could not be opened.') +
        (guide.apple ? ' In Safari, choose Manage offline access to prepare a new icon or export a file.' :
          ' Export an encrypted file from your plan overview in the original browser.') +
        ' To import, select the file and enter its separate key below.';
      if (location.search === '?care=import') section.querySelector('p').textContent = 'You installed the app without a household. Choose your encrypted file and enter the key from your original browser. The app downloads public county data after import.';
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
  return {hasDownload:() => !!entry, firstLaunch, resumeUpdate};
}
