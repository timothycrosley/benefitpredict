// One native dialog per calculator. Move live panels instead of copying their
// event handlers, saved state or sensitive inputs into a second set of fields.
const $ = id => document.getElementById(id);

export function mountDialog() {
  document.body.insertAdjacentHTML('beforeend', `<dialog id="modal" aria-labelledby="modal-title">
    <form method="dialog"><h2 id="modal-title"></h2><button aria-label="Close">×</button></form>
    <div id="modal-content"></div>
  </dialog>`);
  const dialog = $('modal');
  const content = $('modal-content');
  let restore = null;
  function release() {
    restore?.();
    restore = null;
  }
  dialog.addEventListener('close', () => {
    if (!dialog.open) release();
  });
  function modal(title, html) {
    release();
    $('modal-title').textContent = title;
    content.innerHTML = html;
    if (!dialog.open) dialog.showModal();
    else dialog.querySelector('[aria-label="Close"]').focus({ preventScroll: true });
    dialog.scrollTop = 0;
    return content;
  }
  function present(title, panels, { expand = [], reveal = [], intro = '' } = {}) {
    modal(title, intro);
    const positions = panels.map(panel => {
      const marker = document.createComment('dialog panel');
      panel.before(marker);
      const wasOpen = panel.open;
      const wasHidden = panel.hidden;
      if (reveal.includes(panel)) panel.hidden = false;
      if (expand.includes(panel)) panel.open = true;
      content.append(panel);
      return () => {
        if (expand.includes(panel)) panel.open = wasOpen;
        if (reveal.includes(panel)) panel.hidden = wasHidden;
        marker.replaceWith(panel);
      };
    });
    restore = () => {
      for (const field of content.querySelectorAll('[data-secret], [data-unlock], [data-file]')) field.value = '';
      for (const selector of ['[data-transfer]', '#transfer-household']) {
        const transfer = content.querySelector(selector);
        if (transfer) transfer.open = false;
      }
      for (const moveBack of positions) moveBack();
    };
  }
  function compare(year, { intro, controls = [] }) {
    present(`Compare ${year} plans`, controls, { intro });
  }
  function offline({ instructions = '', panels = [] } = {}) {
    const plan = $('offlineTools');
    // Some coverage types only support a household or county download.
    const available = plan.getClientRects().length > 0;
    present('Download for offline use', available ? [plan, ...panels] : panels, {
      intro: instructions,
      expand: available && !instructions ? [plan] : [],
    });
  }
  return { modal, present, compare, offline };
}

export function privacyControls({ checked = false, description, additional = '' }) {
  return `<div class="privacy-controls">
    <label class="check"><input type="checkbox" id="remember" ${checked ? 'checked' : ''}> Remember my details on this device</label>
    <p class="small">${description} Turn this off to remove saved households and comparisons across counties and stop saving. Anyone using this browser profile could see saved entries. The federal eligibility answer is never saved.</p>
    <button class="link" id="forget" type="button">Remove saved details</button>
    ${additional}
  </div>`;
}

export function bindPrivacy(onChange) {
  const remember = $('remember');
  remember.onchange = onChange;
  $('forget').onclick = () => {
    remember.checked = false;
    remember.dispatchEvent(new Event('change'));
  };
}

export const importFields = `
  <label>Household file<input type="file" accept=".bp" data-file></label>
  <label>Transfer key<input type="password" data-unlock autocomplete="off"></label>
  <button type="button" class="btn secondary" data-restore>Import household</button>
  <p class="small" role="status"></p>`;

export function transferPanel({ description, automatic = false }) {
  return `<details id="transfer-household" data-transfer ${automatic ? 'hidden' : ''}>
    <summary>${automatic ? 'Transfer household or add to Home Screen' : 'Import or export an encrypted file'}</summary>
    <p class="small">${description} Anyone with the file and key can read them. Keep them separate.</p>
    <button type="button" class="btn secondary" data-backup>Save encrypted file</button>
    <label hidden>Transfer key · tap to select and copy<input readonly data-secret autocomplete="off"></label>
    <p class="small">If automatic setup fails, import the file with its separate key. Delete the file when finished.</p>
    ${automatic ? `<p class="small">Automatic setup puts an encrypted copy in the Home Screen launch link, which may persist or sync. A separate key expires after ten minutes. Open the app promptly on this device. For offline estimates, also save a plan under Estimate costs.</p>
      <button type="button" class="btn" data-prepare>Prepare automatic setup</button>` : ''}
    ${importFields}
  </details>`;
}

export function planBackup({ description, title }) {
  $('offlineTools').innerHTML = `<summary>${title}</summary>
    <p class="small">${description} Includes the selected benefit variant, which may reflect savings or family coverage. Excludes spending, searches, income and ages. Anyone with the file or access to this browser can see the plan and area.</p>
    <p class="small">Save on this device, then open the offline app to add it to your home screen. Download a file for a backup or another device. Refresh the snapshot by exporting again.</p>
    <button type="button" class="btn" data-offline="save">Save on this device</button>
    <button type="button" class="btn secondary" data-offline="download">Download HTML file</button>
    <p class="small" role="status" id="offlineStatus"></p>
    <a class="small" href="/offline/">Open offline app &amp; saved plans</a>`;
}
