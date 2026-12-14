import {prepare, savePlan} from './storage.js';

const root = new URL('./', import.meta.url);
const read = async url => {
  const response = await fetch(url, {cache:'no-cache'});
  if (!response.ok) throw new Error('Missing offline asset');
  return response.text();
};

// Inline the same local ES module graph that the installed version uses. No remote dependencies,
// generated copies of benefit formulas or module requests from a file:// document.
async function portable(plan) {
  const modules = new Map();
  async function inline(url) {
    if (url.origin !== root.origin) throw new Error('External code is not permitted');
    if (!modules.has(url.href)) modules.set(url.href, (async () => {
      let source = await read(url);
      const imports = [...source.matchAll(/^import .*? from ['"](\.[^'"]+)['"]/gm)];
      for (const [, path] of imports) source = source.replace(path, await inline(new URL(path, url)));
      const bytes = new TextEncoder().encode(source);
      let text = '';
      for (let i=0; i<bytes.length; i+=8192) text += String.fromCharCode(...bytes.subarray(i,i+8192));
      return 'data:text/javascript;base64,' + btoa(text);
    })());
    return modules.get(url.href);
  }
  const [template, script] = await Promise.all([read(root), inline(new URL('app.js', root))]);
  const json = JSON.stringify(plan).replaceAll('<', '\\u003c');
  const html = template.replace(/<link rel="(?:manifest|apple-touch-icon)"[^>]*>/g, '')
    .replace('id="snapshot"></script>', () => 'id="snapshot">' + json + '</script>')
    .replace('src="./app.js"', () => 'src="' + script + '"');
  return new Blob([html], {type:'text/html;charset=utf-8'});
}

export async function exportPlan(plan, action) {
  plan.version = 1;
  plan.saved = new Date().toISOString();
  plan.key = [plan.region, plan.year, plan.id, plan.variant].filter(Boolean).join('-');
  if (action === 'download') {
    const url = URL.createObjectURL(await portable(plan));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'BenefitPredict-' + plan.key.replace(/[^a-z0-9-]/gi, '_') + '.html';
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    return;
  }
  await savePlan(await prepare(), plan);
  return new URL('#' + encodeURIComponent(plan.key), root).href;
}

export async function runExport(button, snapshot) {
  const box = button.closest('details');
  const status = box.querySelector('[role=status]');
  const action = button.dataset.offline;
  const buttons = box.querySelectorAll('button');
  buttons.forEach(b => b.disabled = true);
  status.textContent = 'Preparing this plan and area…';
  try {
    const plan = await snapshot();
    if (!plan.services.length) throw new Error('No services');
    const href = await exportPlan(plan, action);
    status.textContent = plan.title + ' · ' + plan.area + ' · ' + plan.year + ' · ';
    if (plan.groups) {
      const count = plan.services.filter(item => item.sites?.length).length;
      status.append(count ? 'Billing group prices for ' + count + (count === 1 ? ' service. ' : ' services. ')
        : 'No matching billing group prices saved. Use examples or an insurer quote. ');
    }
    if (href) {
      const link = document.createElement('a');
      link.href = href;
      link.textContent = 'Open saved estimator →';
      status.append('Saved. ', link);
    } else {
      status.append('File prepared. Open it in a web browser or import it in the offline app.');
    }
  } catch {
    status.textContent = action === 'download'
      ? 'Could not prepare this file. Check your connection and try again.'
      : 'Could not save on this device. Check your connection and browser storage or download the file instead.';
  } finally {
    buttons.forEach(b => b.disabled = false);
  }
}
