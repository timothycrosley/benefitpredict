import { countyData } from './market.mjs';

const host = document.querySelector('#county-export');
host.innerHTML = `
  <form class="county-form">
    <div class="download-row">
      <button type="submit">Download market.json ↓</button>
      <span>DC · 11001 · 2026 · 99213</span>
    </div>
    <details>
      <summary>Choose a different market or code</summary>
      <div class="fields">
        <label>State<input name="state" value="DC" required maxlength="2" pattern="[A-Za-z]{2}"></label>
        <label>County FIPS<input name="county" value="11001" required pattern="[0-9]{5}" maxlength="5"></label>
        <label>Plan year<select name="year"><option>2026</option><option>2027</option></select></label>
        <label>Billing code<input name="code" value="99213" required maxlength="10"></label>
        <label>ZIP if needed<input name="zip" pattern="[0-9]{5}" maxlength="5"></label>
      </div>
      <p>Use five-digit county codes. The browser loads public state files and filters locally. Some states have large downloads. For example, try WA · 53033 · 2027 for King County or CA · 06037 · 2026 · ZIP 90012 for Los Angeles County.</p>
    </details>
    <div role="status"></div>
  </form>`;
const form = host.querySelector('form');
const button = form.querySelector('button');
const status = form.querySelector('[role=status]');
const options = () => {
  const data = Object.fromEntries(new FormData(form));
  return { ...data, state: data.state.toUpperCase(), code: data.code.toUpperCase(), year: Number(data.year) };
};
form.addEventListener('input', () => {
  const {state, county, year, code} = options();
  form.querySelector('span').textContent = [state, county, year, code].join(' · ');
  status.textContent = '';
});
form.addEventListener('submit', async event => {
  event.preventDefault();
  if (button.disabled) return;
  const location = options();
  const controls = form.querySelectorAll('input, select, button');
  controls.forEach(control => { control.disabled = true; });
  status.textContent = 'Loading and verifying the public release…';
  try {
    // The local site server serves pinned mirrors. Public R2 allows the site origin.
    const read = ['localhost', '127.0.0.1'].includes(window.location.hostname)
      ? (url, init) => fetch(new URL(url).pathname, init)
      : fetch;
    const market = await countyData(location, read);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(market)], {type:'application/json'}));
    a.download = 'market.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    status.textContent = market.plans.length + ' plans · ' + market.prices.length +
      ' price rows' + (market.prices.length ? '' : ' · No matching price disclosures for this code.');
  } catch (error) {
    status.textContent = error.message === 'Unexpected marketplace release data'
      ? 'No verified release for this selection. Check state, county and year, or use the Parquet export.'
      : 'Download failed. ' + error.message;
  } finally {
    controls.forEach(control => { control.disabled = false; });
  }
});
