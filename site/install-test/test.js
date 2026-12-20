// Isolated transport experiment. No calculator imports or household storage.
// Never put a key, real household, or user-provided value in a manifest.
const el = id => document.getElementById(id);
const base = new URL('./', location.href);
const standalone = navigator.standalone || matchMedia('(display-mode: standalone)').matches;
const fragment = location.hash.slice(1);
const launch = location.search === '?launch';
if (fragment) history.replaceState(null, '', location.pathname + location.search);

function report(title, detail, context = '') {
  el('result').textContent = title;
  el('detail').textContent = detail;
  el('context').textContent = context;
}

// A non-exportable test key lets us distinguish a lost fragment from a
// successful handoff to an isolated storage container. One key per profile.
async function testKey(create) {
  const db = await new Promise((resolve, reject) => {
    const request = indexedDB.open('bp-manifest-probe-v1', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('test');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  try {
    const candidate = create && await crypto.subtle.generateKey({name:'AES-GCM', length:256}, false, ['encrypt','decrypt']);
    return await new Promise((resolve, reject) => {
      const tx = db.transaction('test', create ? 'readwrite' : 'readonly');
      const store = tx.objectStore('test');
      const read = store.get('key');
      read.onsuccess = () => {
        if (!read.result && candidate) store.put(candidate, 'key');
      };
      tx.oncomplete = () => resolve(read.result || candidate);
      tx.onabort = () => reject(tx.error);
    });
  } finally { db.close(); }
}

const encode = bytes => btoa(String.fromCharCode(...bytes)).replaceAll('+','-').replaceAll('/','_').replace(/=+$/, '');
const sizes = [512, 4096, 16384];
const sample = size => JSON.stringify({people:[{name:'Example A',plan:'Demo A'},{name:'Example B',plan:'Demo B'}]}).padEnd(size);
async function number(bytes) {
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return [...new Uint8Array(digest, 0, 4)].map(n => n.toString(16).padStart(2, '0')).join('');
}

async function prepare() {
  const params = new URLSearchParams(location.search);
  const size = sizes.find(n => String(n) === params.get('size')) || 512;
  const inline = params.get('format') === 'data';
  const key = await testKey(true);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const encrypted = await crypto.subtle.encrypt({name:'AES-GCM', iv}, key, new TextEncoder().encode(sample(size)));
  const bytes = new Uint8Array([...iv, ...new Uint8Array(encrypted)]);
  const id = await number(bytes);
  const url = new URL('?launch', base);
  url.hash = 'probe.' + id + '.' + encode(bytes);
  // Absolute URLs are required because the manifest has no directory base.
  const manifest = JSON.stringify({
    id: new URL('?test=' + id, base).href, scope:base.href, start_url:url.href,
    name:'BP ' + id, short_name:'BP ' + id, display:'standalone', theme_color:'#09504c',
    icons:[192,512].map(n => ({src:new URL('/offline/icon-' + n + '.png', base).href, sizes:n+'x'+n, type:'image/png'}))
  });
  const link = document.createElement('link');
  link.rel = 'manifest';
  link.href = inline ? 'data:application/manifest+json;base64,' + btoa(manifest)
    : URL.createObjectURL(new Blob([manifest], {type:'application/manifest+json'}));
  document.head.append(link);
  for (const option of document.querySelectorAll('nav a')) {
    if (option.search === '?size=' + size) option.setAttribute('aria-current','true');
    if (inline) option.href += '&format=data';
  }
  el('alternate').href = '?size=' + size + (inline ? '' : '&format=data');
  el('alternate').textContent = inline ? 'Try a Blob manifest' : 'Try a data URL manifest';
  report('Test ' + id, 'Ready to add to your Home Screen.',
    (inline ? 'Data URL' : 'Blob') + ' · ' + size + ' bytes · ' + url.href.length + ' launch URL characters');
  el('steps').hidden = false;
}

async function verify() {
  const mode = standalone ? 'Standalone' : 'Browser preview';
  if (!launch) return report('Install page reopened', 'The app did not use the generated start URL.', mode);
  if (!fragment) return report('Fragment missing', 'The launch address arrived without the encrypted sample.', mode);
  const invalid = () => report('Fragment incomplete', 'The sample was changed or truncated.', mode);
  const match = /^probe\.([a-f0-9]{8})\.([A-Za-z0-9_-]{1,22000})$/.exec(fragment);
  if (!match) return invalid();
  let bytes;
  try {
    bytes = Uint8Array.from(atob(match[2].replaceAll('-','+').replaceAll('_','/')), c => c.charCodeAt(0));
  } catch { return invalid(); }
  const size = bytes.length - 28;
  if (!sizes.includes(size) || encode(bytes) !== match[2] || await number(bytes) !== match[1]) return invalid();
  const context = mode + ' · Test ' + match[1] + ' · ' + size + ' bytes';
  try {
    const key = await testKey(false);
    if (!key) return report('Fragment intact · Key missing', 'The app received the sample but cannot access Safari’s test key.', context);
    const plain = await crypto.subtle.decrypt({name:'AES-GCM',iv:bytes.slice(0,12)}, key, bytes.slice(12));
    if (new TextDecoder().decode(plain) !== sample(size)) return invalid();
    report(standalone ? 'Sample restored' : 'Preview restored', 'The full fragment arrived and the local test key decrypted both fictional plans.', context);
  } catch {
    report('Fragment intact · Key unavailable', 'The app could not read the test key or decrypt this sample.', context);
  }
}

if (!window.isSecureContext || !crypto.subtle) report('HTTPS required', 'Open this test over HTTPS in Safari.');
else (standalone || launch || fragment ? verify() : prepare()).catch(() =>
  report('Test unavailable', 'The browser could not prepare or read the local test. Check storage permissions.'));
