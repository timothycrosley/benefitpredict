import { cancelInstall, prepareInstall, receiveInstall, transferControls } from '../wa/king/household-transfer.js?v=9d56303a08';
import { savingAllowed } from './privacy.js?v=297f80c86f';

// Keys are scoped to one county and the signed payload is bound to this store.
// Reuse the same encrypted file and one-time key handoff for every release.
export function householdTransfer(root, launch) {
  const encrypted = launch.takeInstall();
  let payload = location.search === '?care' ? encrypted : '', options, generation = 0;
  const explain = message => { root.querySelector('[role=status]').textContent = message; };
  function clear() {
    if (document.querySelector('link[data-personalized]')) cancelInstall();
    root.hidden = true;
    root.open = false;
    root.querySelector('[data-secret]').value = '';
    root.querySelector('[data-secret]').parentElement.hidden = true;
    root.querySelector('[data-unlock]').value = '';
    root.querySelector('[data-file]').value = '';
    explain('');
  }
  root.querySelector('[data-backup]').addEventListener('click', () => { if (options) options.capture(); });
  function update() {
    root.hidden = !options || !savingAllowed();
    if (root.hidden) clear();
  }
  root.ontoggle = () => {
    if (!root.open) {
      root.querySelector('[data-secret]').value = '';
      root.querySelector('[data-secret]').parentElement.hidden = true;
      root.querySelector('[data-unlock]').value = '';
    }
  };
  function reset() {
    generation++;
    options = null;
    clear();
  }
  async function connect(store, save) {
    const current = ++generation;
    const remembering = () => current === generation && savingAllowed();
    options = { capture: save, store, downloadStore: store + '.selected', remembering };
    transferControls(root, options);
    const prepare = root.querySelector('[data-prepare]');
    prepare.disabled = false;
    prepare.onclick = async () => {
      prepare.disabled = true;
      try {
        save();
        await prepareInstall(options, () => {
          if (current === generation) explain('Setup expired. Prepare again or use a file.');
        });
        explain('Ready for ten minutes. Add this page to your Home Screen now, then open the app.');
      } catch {
        if (current === generation) explain('Automatic setup unavailable. Save an encrypted file and its separate key instead.');
      } finally { prepare.disabled = false; }
    };
    update();
    const received = payload;
    payload = '';
    if (!received || !(navigator.standalone || matchMedia('(display-mode: standalone)').matches) ||
        !remembering() || localStorage.getItem(store) !== null) return;
    try {
      if (await receiveInstall(received, options, explain)) return;
    } catch { /* The manual import remains available. */ }
    if (remembering()) {
      root.closest('#saved').open = root.open = true;
      explain('Automatic setup did not complete. Import the encrypted household file with its separate key.');
    }
  }
  return { reset, connect, update };
}
