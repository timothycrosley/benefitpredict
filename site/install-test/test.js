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

// Fictional samples ONLY. A cookie path limits when the browser sends it,
// but isn't a security boundary. Never use this to store a household key.
// The cookie's path has no page or assets. A worker can read that scope
// via Cookie Store without navigating there or issuing a network request.
function writeCookie(id, value, seconds) {
  const path = base.pathname + 'cookie-worker.js/probe/' + id + '/';
  document.cookie = '__Secure-bp_probe=' + value + '; Secure; SameSite=Strict; Path=' + path + '; Max-Age=' + seconds;
}

async function readCookie(id) {
  await navigator.serviceWorker.register('./cookie-worker.js');
  const registration = await navigator.serviceWorker.ready;
  return new Promise((resolve, reject) => {
    const {port1,port2} = new MessageChannel();
    const timeout = setTimeout(() => { port1.close(); reject(Error('Worker timeout')); }, 6000);
    port1.onmessage = ({data}) => {
      clearTimeout(timeout);
      port1.close();
      if (data.error) reject(Error(data.error));
      else resolve(data.value);
    };
    registration.active.postMessage(id, [port2]);
  });
}

async function consumeCookie(id) {
  const value = await readCookie(id);
  if (value) {
    writeCookie(id, '', 0);
    if (await readCookie(id)) throw Error('Cookie deletion failed');
  }
  return value;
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
  const size = sizes.find(n => String(n) === params.get('size')) || 16384;
  const inline = params.get('format') === 'data';
  const key = await crypto.subtle.generateKey({name:'AES-GCM',length:256}, true, ['encrypt','decrypt']);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const encrypted = await crypto.subtle.encrypt({name:'AES-GCM', iv}, key, new TextEncoder().encode(sample(size)));
  const bytes = new Uint8Array([...iv, ...new Uint8Array(encrypted)]);
  const id = await number(bytes);
  const raw = encode(new Uint8Array(await crypto.subtle.exportKey('raw', key)));
  writeCookie(id, raw, 600);
  let stored;
  try { stored = await readCookie(id) === raw; }
  catch {
    writeCookie(id, '', 0);
    return report('Cookie Store unavailable', 'This browser could not check the test cookie using a service worker.');
  }
  if (!stored) return report('Cookie unavailable', 'Safari could not save the temporary test cookie. Check cookie permissions.');
  const url = new URL('?launch', base);
  url.hash = 'cookie1.' + id + '.' + encode(bytes);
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
  report('Test ' + id, 'Cookie verified. Add to your Home Screen and open the new icon within 10 minutes.',
    (inline ? 'Data URL' : 'Blob') + ' · ' + size + ' bytes · ' + url.href.length + ' launch URL characters');
  el('steps').hidden = false;
  el('clear').onclick = () => {
    writeCookie(id, '', 0);
    el('steps').hidden = true;
    report('Safari test cookie cleared', 'Reload this page to prepare another test.');
  };
}

async function verify() {
  const mode = standalone ? 'Standalone' : 'Browser preview';
  if (!launch) return report('Install page reopened', 'The app did not use the generated start URL.', mode);
  if (!fragment) return report('Fragment missing', 'The launch address arrived without the encrypted sample.', mode);
  const invalid = () => report('Fragment incomplete', 'The sample was changed or truncated.', mode);
  if (fragment.startsWith('probe.')) return report('Earlier test', 'Remove this icon and install a fresh copy of the cookie test.', mode);
  const match = /^cookie1\.([a-f0-9]{8})\.([A-Za-z0-9_-]{1,22000})$/.exec(fragment);
  if (!match) return invalid();
  let bytes;
  try {
    bytes = Uint8Array.from(atob(match[2].replaceAll('-','+').replaceAll('_','/')), c => c.charCodeAt(0));
  } catch { return invalid(); }
  const size = bytes.length - 28;
  if (!sizes.includes(size) || encode(bytes) !== match[2] || await number(bytes) !== match[1]) return invalid();
  const context = mode + ' · Test ' + match[1] + ' · ' + size + ' bytes';
  let raw;
  try { raw = await consumeCookie(match[1]); }
  catch { return report('Cookie access failed', 'Could not read or clear the temporary test cookie.', context); }
  if (!raw) return report('Fragment intact · Cookie missing',
    'No matching cookie was found. It may not have transferred, may have expired, or may already have been used.', context);
  try {
    const material = Uint8Array.from(atob(raw.replaceAll('-','+').replaceAll('_','/')), c => c.charCodeAt(0));
    const key = await crypto.subtle.importKey('raw',material,'AES-GCM',false,['decrypt']);
    const plain = await crypto.subtle.decrypt({name:'AES-GCM',iv:bytes.slice(0,12)}, key, bytes.slice(12));
    if (new TextDecoder().decode(plain) !== sample(size)) return invalid();
    report(standalone ? 'Cookie handoff succeeded' : 'Preview restored',
      'Both fictional plans decrypted. The test cookie was removed from this app. Safari’s copy expires automatically.', context);
  } catch {
    report('Cookie found · Decryption failed', 'The cookie was removed but did not unlock the sample.', context);
  }
}

if (!window.isSecureContext || !crypto.subtle) report('HTTPS required', 'Open this test over HTTPS in Safari.');
else (standalone || launch || fragment ? verify() : prepare()).catch(() =>
  report('Test unavailable', 'The browser could not prepare or read the local test. Check storage permissions.'));
