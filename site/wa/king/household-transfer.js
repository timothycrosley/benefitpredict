// Both transfer methods use the selected scope and omit the eligibility answer.
const encoder = new TextEncoder();
const b64 = bytes => btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
const un64 = text => Uint8Array.from(atob(text.replaceAll('-', '+').replaceAll('_', '/')), c => c.charCodeAt(0));
const omitPrivateAnswer = (name, value) => name === 'noFederal' ? undefined : value;

function selectedHousehold(store, downloadStore) {
  const household = JSON.parse(localStorage.getItem(store));
  if (!household?.people?.length) throw Error();
  const selected = localStorage.getItem(downloadStore);
  if (!selected) return household;
  const person = household.people.find(p => p.id === selected);
  if (!person) throw Error();
  // Exclude other members, shared providers, household income and group inputs.
  return {people:[person], activePersonId:selected, care:person.care, ages:String(person.age),
    year:person.selectedPlan?.year || household.year, mode:'have', remember:true, single:true};
}

function writeHousehold(store, downloadStore, household) {
  if (!Array.isArray(household?.people) || !household.people.length || household.people.length > 12) throw Error();
  const old = localStorage.getItem(downloadStore);
  try {
    if (household.single && household.people.length === 1) localStorage.setItem(downloadStore, household.people[0].id);
    else localStorage.removeItem(downloadStore);
    localStorage.setItem(store, JSON.stringify(household, omitPrivateAnswer));
  } catch (error) {
    if (old) localStorage.setItem(downloadStore, old);
    else localStorage.removeItem(downloadStore);
    throw error;
  }
}

export function transferControls(root, {store, remembering, downloadStore}) {
  const status = root.querySelector('[role=status]');
  const save = root.querySelector('[data-backup]');
  const field = root.querySelector('[data-secret]');
  const file = root.querySelector('[type=file]');
  const additionalData = encoder.encode('BenefitPredict household v1/' + store.replace(/\.app\.v2$/, '.v2'));
  if (save) save.onclick = async () => {
    if (!remembering()) return;
    try {
      const household = selectedHousehold(store, downloadStore);
      const key = await crypto.subtle.generateKey({name:'AES-GCM', length:128}, true, ['encrypt']);
      const iv = crypto.getRandomValues(new Uint8Array(12));
      const payload = encoder.encode(JSON.stringify(household, omitPrivateAnswer));
      const cipher = await crypto.subtle.encrypt({name:'AES-GCM', iv, additionalData}, key, payload);
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob([iv, cipher], {type:'application/octet-stream'}));
      link.download = 'BenefitPredict-household.bp';
      field.value = b64(new Uint8Array(await crypto.subtle.exportKey('raw', key)));
      field.parentElement.hidden = false;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
      status.textContent = 'Keep the key separate from the file. It disappears when you close this panel.';
    } catch { status.textContent = 'Could not export. Check that your household is saved on this device.'; }
  };
  if (field) field.onclick = () => field.select();
  root.querySelector('[data-restore]').onclick = async () => {
    if (!remembering()) return;
    const selected = file.files[0];
    if (!selected || selected.size > 5000000) {
      status.textContent = 'Choose your household .bp file.';
      return;
    }
    try {
      const secret = root.querySelector('[data-unlock]').value.trim();
      const key = await crypto.subtle.importKey('raw', un64(secret), 'AES-GCM', false, ['decrypt']);
      const data = new Uint8Array(await selected.arrayBuffer());
      const plain = await crypto.subtle.decrypt({name:'AES-GCM', iv:data.slice(0,12), additionalData}, key, data.slice(12));
      const household = JSON.parse(new TextDecoder().decode(plain));
      if (!Array.isArray(household?.people) || !household.people.length || household.people.length > 12) throw Error();
      if (!remembering()) return;
      if (localStorage.getItem(store) && !confirm('Replace the household and spending saved in this county with your file?')) return;
      writeHousehold(store, downloadStore, household);
      if (location.search === '?care=import' || navigator.standalone || matchMedia('(display-mode: standalone)').matches) {
        try { sessionStorage.setItem(store + '.imported','1'); } catch { /* Manual save remains available. */ }
        history.replaceState(null, '', location.search === '?care=import' ? './?care=import' : './?care');
        location.reload();
      } else location.replace(new URL('./', location.href).href);
    } catch { status.textContent = 'Could not restore. Check the key, county, file and available storage.'; }
  };
}

// Only authenticated ciphertext travels in the generated manifest's fragment.
// Derive the lookup path from the sealed bytes. No page or resource lives
// under this path. The browser and the installed app may have separate keys.
const workerURL = '/wa/transfer-worker.js';
const prefix = workerURL + '/';
const lifetime = 600;
// Keep the launch fragment within the size tested on iPhone.
const maxBytes = 16384;
const maxEncoded = Math.ceil(maxBytes * 4 / 3);
const marker = 'benefitpredict.wa.pending-install.v2';
const cookieId = async bytes => b64(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)));
const aad = store => encoder.encode('BenefitPredict install v1/' + store);
function setKey(id, value) {
  if (!/^[\w-]{43}$/.test(id)) return;
  document.cookie = '__Secure-bp_install=' + value + '; Secure; SameSite=Strict; Path=' +
    prefix + id + '/; Max-Age=' + (value ? lifetime : 0);
}
function erase(id) { setKey(id, ''); }

async function readKey(id) {
  const registration = await navigator.serviceWorker.register(workerURL, {scope:prefix});
  const worker = registration.active || registration.installing || registration.waiting;
  if (!worker) throw Error();
  return new Promise((resolve, reject) => {
    const {port1,port2} = new MessageChannel();
    const timeout = setTimeout(() => { port1.close(); reject(Error()); }, 6000);
    port1.onmessage = ({data}) => {
      clearTimeout(timeout);
      port1.close();
      if (typeof data === 'string') resolve(data);
      else reject(Error());
    };
    worker.postMessage(id,[port2]);
  });
}

let objectURL, expiry;
export function cancelInstall() {
  clearTimeout(expiry);
  if (objectURL) {
    document.querySelector('link[rel=manifest]').href = './household.webmanifest';
    URL.revokeObjectURL(objectURL);
    objectURL = null;
  }
  const id = localStorage.getItem(marker);
  if (id) erase(id);
  localStorage.removeItem(marker);
}

export async function prepareInstall({store,downloadStore,remembering}, onExpire) {
  cancelInstall();
  const household = selectedHousehold(store, downloadStore);
  const expires = Date.now() + lifetime*1000;
  const json = JSON.stringify({expires,household}, omitPrivateAnswer);
  const compressed = await new Response(new Blob([json]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer();
  const key = await crypto.subtle.generateKey({name:'AES-GCM',length:256},true,['encrypt']);
  const raw = new Uint8Array(await crypto.subtle.exportKey('raw',key));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const cipher = await crypto.subtle.encrypt({name:'AES-GCM', iv, additionalData:aad(store)},key,compressed);
  if (iv.length + cipher.byteLength > maxBytes || !remembering()) throw Error();
  const sealed = new Uint8Array([...iv, ...new Uint8Array(cipher)]);
  const id = await cookieId(sealed);
  const scope = new URL('./', location.href);
  const response = await fetch(new URL('household.webmanifest', scope));
  if (!response.ok) throw Error();
  const manifest = await response.json();
  manifest.scope = manifest.id = scope.href;
  manifest.start_url = scope.href + '?care#install=v1.' + b64(sealed);
  for (const icon of manifest.icons) icon.src = new URL(icon.src, scope).href;
  if (!remembering()) throw Error();
  try {
    localStorage.setItem(marker,id);
    const secret = b64(raw);
    setKey(id, secret);
    if (await readKey(id) !== secret || !remembering() || localStorage.getItem(marker) !== id || Date.now() >= expires) throw Error();
    objectURL = URL.createObjectURL(new Blob([JSON.stringify(manifest)],{type:'application/manifest+json'}));
    document.querySelector('link[rel=manifest]').href = objectURL;
    expiry = setTimeout(() => {
      if (localStorage.getItem(marker) === id) cancelInstall();
      onExpire();
    }, Math.max(0, expires-Date.now()));
  } catch (error) {
    erase(id);
    if (localStorage.getItem(marker) === id) cancelInstall();
    throw error;
  }
}

export async function receiveInstall(payload, {store,downloadStore,remembering}) {
  if (!remembering() || localStorage.getItem(store) !== null || !payload.startsWith('v1.')) return false;
  const encoded = payload.slice(3);
  if (encoded.length > maxEncoded || !/^[\w-]+$/.test(encoded)) return false;
  const bytes = un64(encoded);
  if (bytes.length < 29 || b64(bytes) !== encoded) return false;
  const id = await cookieId(bytes);
  let secret;
  try {
    secret = await readKey(id);
  } finally { erase(id); }
  if (!/^[\w-]{43}$/.test(secret)) return false;
  const key = await crypto.subtle.importKey('raw',un64(secret),'AES-GCM',false,['decrypt']);
  const plain = await crypto.subtle.decrypt({name:'AES-GCM',iv:bytes.slice(0,12),additionalData:aad(store)},key,bytes.slice(12));
  const {expires,household} = await new Response(new Blob([plain]).stream().pipeThrough(new DecompressionStream('gzip'))).json();
  if (!Number.isSafeInteger(expires) || expires <= Date.now() || !remembering() || localStorage.getItem(store) !== null) return false;
  writeHousehold(store, downloadStore, household);
  return true;
}
