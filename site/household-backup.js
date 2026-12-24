import { countyHouseholdKey, label } from './care-rates.js?v=155d343d73';
import { savingAllowed, writeHousehold } from './app/privacy.js?v=3e4201b58d';

const $ = id => document.getElementById(id);
const encoder = new TextEncoder();
const additionalData = encoder.encode('BenefitPredict homepage households v1');
const limit = 10 * 1024 * 1024;
const legacyKing = 'benefitpredict.v2';

// The file contains county paths, never arbitrary browser storage keys.
function validate(entries, counties) {
  if (!Array.isArray(entries) || !entries.length || entries.length > counties.size) throw Error();
  const seen = new Set();
  return entries.map(({ county, household }) => {
    const area = counties.get(county);
    const people = household?.people;
    if (!area || seen.has(county) || !Array.isArray(people) || !people.length ||
        people.length > (county.startsWith('wa/') ? 12 : 99) ||
        !people.every(p => Number.isInteger(p?.age) && p.age >= 0 && p.age <= 120 &&
          (p.name == null || typeof p.name === 'string'))) throw Error();
    seen.add(county);
    return { key: countyHouseholdKey(area), name: label(area), household };
  });
}

function importHouseholds(records) {
  const changes = records.map(record => ({
    ...record, previous: localStorage.getItem(record.key),
  }));
  const replaced = changes.filter(({ key, previous }) => previous !== null ||
    (key === 'benefitpredict.wa.king.v2' && localStorage.getItem(legacyKing) !== null));
  if (replaced.length && !confirm('Replace the saved household and spending in these counties?\n\n' +
    replaced.map(r => r.name).join('\n'))) return false;
  const written = [];
  try {
    for (const change of changes) {
      if (!writeHousehold(change.key, change.household)) throw Error();
      written.push(change);
    }
  } catch (error) {
    // A later county can exceed the storage quota. Undo earlier writes first.
    for (const { key, previous } of written.reverse()) {
      if (previous === null) localStorage.removeItem(key);
      else localStorage.setItem(key, previous);
    }
    throw error;
  }
  return true;
}

export function householdBackup(areas, restore) {
  const counties = new Map(areas.map(area => [area[0], area]));
  const dialog = $('household-backup');
  const status = dialog.querySelector('[role=status]');
  const secret = $('backup-key'), unlock = $('import-key'), file = $('backup-file');
  const download = $('export-file'), upload = $('restore-file');
  let sources, generation = 0;
  const current = id => generation === id && dialog.open && savingAllowed();

  function clear() {
    generation++;
    secret.value = unlock.value = file.value = status.textContent = '';
    secret.parentElement.hidden = true;
    upload.disabled = download.disabled = false;
  }
  dialog.onclose = () => {
    clear();
    if (document.hasFocus()) {
      const trigger = !$('household-menu').hidden ? $('household-menu').querySelector('summary') :
        $('import-households').hidden ? $('setup-link') : $('import-households');
      trigger.focus({preventScroll:true});
    }
  };
  window.addEventListener('pagehide', () => { dialog.close(); clear(); });
  secret.onclick = () => secret.select();
  $('manage-backups').onclick = $('import-households').onclick = () => {
    $('household-menu').open = false;
    clear();
    $('backup-export').hidden = !sources.size;
    dialog.showModal();
    (sources.size ? download : file).focus();
  };

  download.onclick = async () => {
    const id = generation;
    if (!current(id)) return;
    status.textContent = '';
    download.disabled = upload.disabled = true;
    try {
      const entries = Array.from(sources, ([county, source]) =>
        ({ county, household: JSON.parse(localStorage.getItem(source)) }));
      validate(entries, counties);
      const plain = encoder.encode(JSON.stringify(entries, (k,v) => k === 'noFederal' ? undefined : v));
      if (plain.length + 28 > limit) throw Error();
      const key = await crypto.subtle.generateKey({name:'AES-GCM', length:128}, true, ['encrypt']);
      const iv = crypto.getRandomValues(new Uint8Array(12));
      const cipher = await crypto.subtle.encrypt({name:'AES-GCM', iv, additionalData}, key, plain);
      const bytes = new Uint8Array(await crypto.subtle.exportKey('raw', key));
      if (!current(id)) return;
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob([iv, cipher], {type:'application/octet-stream'}));
      link.download = 'BenefitPredict-households-' + new Date().toISOString().slice(0,10) + '.bpbackup';
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
      secret.value = btoa(String.fromCharCode(...bytes));
      secret.parentElement.hidden = false;
      secret.focus();
      secret.select();
    } catch {
      if (current(id)) status.textContent = 'Could not export. Check your saved households and browser settings.';
    } finally {
      if (current(id)) {
        download.disabled = !!secret.value;
        upload.disabled = false;
      }
    }
  };

  upload.onclick = async () => {
    const id = generation;
    if (!current(id)) return;
    const selected = file.files[0];
    if (!selected || selected.size > limit || !unlock.value.trim()) {
      status.textContent = 'Choose a .bpbackup file under 10 MB and enter its backup key.';
      return;
    }
    status.textContent = '';
    download.disabled = upload.disabled = true;
    try {
      const bytes = Uint8Array.from(atob(unlock.value.trim()), c => c.charCodeAt(0));
      const key = await crypto.subtle.importKey('raw', bytes, 'AES-GCM', false, ['decrypt']);
      const data = new Uint8Array(await selected.arrayBuffer());
      const plain = await crypto.subtle.decrypt({name:'AES-GCM', iv:data.slice(0,12), additionalData}, key, data.slice(12));
      const records = validate(JSON.parse(new TextDecoder().decode(plain)), counties);
      if (!current(id) || !importHouseholds(records)) return;
      unlock.value = file.value = '';
      restore();
      window.dispatchEvent(new Event('household-change'));
      status.textContent = 'Imported ' + records.length + (records.length === 1 ? ' household.' : ' households.');
    } catch {
      if (current(id)) status.textContent = 'Could not import. Check the backup file, key and available browser storage.';
    } finally {
      if (current(id)) {
        download.disabled = !!secret.value;
        upload.disabled = false;
      }
    }
  };

  return members => {
    sources = new Map(members.map(m => [m.area[0], m.source]));
    $('import-households').hidden = !!members.length || !areas.length || !savingAllowed();
    if (!savingAllowed()) dialog.close();
  };
}
