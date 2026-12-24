// A small static overlay over the checkout's existing site. No edits to site/.
import { mkdir, readFile, writeFile, copyFile } from 'node:fs/promises';
import assert from 'node:assert/strict';

const root = new URL('../../', import.meta.url);
const out = new URL('build/engine-browser/', root);
const read = path => readFile(new URL(path, root), 'utf8');
const overlay = await read('engine/browser/overlay.js');
await mkdir(new URL('candidate/', out), { recursive: true });
for (const file of ['index.mjs','wasm.mjs','markets.mjs','release.mjs','benefitpredict.wasm']) {
  await copyFile(new URL('build/engine-wasm/package/' + file, root), new URL('candidate/' + file, out));
}
await copyFile(new URL('engine/browser/worker.mjs', root), new URL('candidate/worker.mjs', out));

async function patch(path, edits) {
  let body = await read('site/' + path);
  for (const [marker, suffix] of edits) {
    assert.equal(body.split(marker).length, 2, 'Review candidate integration point in ' + path);
    body = body.replace(marker, () => marker + '\n  ' + suffix);
  }
  const dest = new URL(path, out);
  await mkdir(new URL('.', dest), { recursive: true });
  await writeFile(dest, body + '\n' + overlay);
}

// These are revision identifiers for the staged site, independent of SDK downloads.
const wa = JSON.stringify((await read('site/wa/data-base.js')).match(/version: "([^"]+)"/)[1]);
await patch('wa/king/app.js', [
  ['function drawChoose() {', 'clearCandidate();'],
  ['off-exchange plans enroll directly with the insurer.</p></div>`}`;',
    `showCandidate(root, true, () => {
    const plans = book.plans.filter(p => !p.offExchange);
    return {
      state: 'WA', county, year: 2027, ages, revision: ${wa},
      book: { 2027: { plans, designs: book.designs } },
      services: care.services.filter(s => ['pcp','specialist'].includes(s.id)),
      reference: Object.fromEntries(plans.map(p => {
        const n = E.fullPremium(p, ages);
        return [p.id, n == null ? null : Math.round(n * 100)];
      })),
    };
  });`],
]);
await patch('us/national.js', [
  ['function render() {', 'clearCandidate();'],
  ["async function selectCounty(postal = '', guide) {", 'clearCandidate();'],
  ["async function selectState(wanted, historical = false, postal = '') {", 'clearCandidate();'],
  ['function hide(message) {', 'clearCandidate();'],
  ["invalidAge || invalidAid || noShoppers ? [] : localPlans(plans, area, postal, ages, scenario, +$('tier').value);",
    `if (local.length) {
    const grossRows = local;
    showCandidate($('expectedPanel'), false, () => {
      const code = state.value, fips = county.value;
      return {
        state: code, county: fips, year: yearNow, ages, tier: family ? undefined : tier, zip: postal || undefined,
        book: { state: code, base_year: yearNow, counties: { [fips]: [fips, area, fips] },
          catalogs: { [code + '/' + fips]: { year: yearNow, plans } } },
        reference: Object.fromEntries(grossRows.map(r => [r.plan.id, r.premium])),
      };
    });
  }`],
]);
const home = await read('site/index.html');
const marker = '<div class="data-invite data-tools" id="ai-tools">';
assert.equal(home.split(marker).length, 2, 'Review candidate homepage integration point');
const preview = await read('engine/homepage.html');
await writeFile(new URL('index.html', out), home.replace(marker, () => preview + marker));
const css = (await read('site/home.css')).replaceAll('#python-library', ':is(#python-library, #pricing-sdk)');
await writeFile(new URL('home.css', out), css);
console.log('Staged local overlay', out.pathname);
