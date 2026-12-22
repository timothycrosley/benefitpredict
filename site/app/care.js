// The plan engine owns prices, limits and per-person assignment. These
// controls display only supplied care and reward choices.
const esc = value => String(value).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const $ = id => document.getElementById(id);

// Show the search alongside its categories on the shopping screen. The
// estimate screen mounts its own search field above the selected plan.
export function careSearch(groups, id, placeholder) {
  const field = id ? `<label for="${esc(id)}">Add care, medicine, or equipment</label>
    <input id="${esc(id)}" type="search" autocomplete="off" placeholder="${esc(placeholder)}">` : '';
  return field + careGroups(groups);
}

export function careGroups(groups) {
  return `<div class="chips" role="group" aria-label="Type of care">
    ${Object.entries(groups).map(([key, label]) => `<button type="button" class="chip" data-group="${esc(key)}" aria-pressed="false">${esc(label)}</button>`).join('')}
  </div>`;
}

export function quantityControl({ id, name, count, unit, minimum = 0, maximum = Infinity }) {
  const button = delta => {
    const disabled = count + delta < minimum || count + delta > maximum;
    return `<button type="button" data-step="${delta}" data-id="${esc(id)}"
      aria-label="${delta < 0 ? 'Decrease' : 'Increase'} ${esc(name)}"${disabled ? ' disabled' : ''}>${delta < 0 ? '−' : '+'}</button>`;
  };
  return `<span class="step">${button(-1)}<output aria-label="${esc(unit ? 'Units (' + unit + ')' : 'Times a year')}">${count}</output>${button(1)}</span>`;
}

export function rewardSettings(programs, model, refresh) {
  $('caps').innerHTML = '<p class="hint">Enter household amounts for activities you expect to complete. Blank means $0. We cap each at the estimated eligible reward.</p>' +
    [...programs].map(([id, p]) => `<label>${esc(p.issuer)} · <a href="${esc(p.source)}" target="_blank" rel="noreferrer">${esc(p.name)}</a> ($)<input type="number" min="0" step="0.01" data-cap="${esc(id)}" value="${esc(model.caps[id] ?? '')}"></label>`).join('');
  $('caps').oninput = e => {
    model.caps[e.target.dataset.cap] = Math.max(0, e.target.valueAsNumber || 0);
    refresh();
  };
  $('reward-mode').value = model.customRewards ? 'custom' : 'all';
  $('reward-mode').onchange = () => {
    model.customRewards = $('reward-mode').value === 'custom';
    refresh();
  };
}

export function careSummary(scenario, count) {
  return count ? scenario + ' · ' + count + (count === 1 ? ' service' : ' services') : 'No services · Premiums only';
}

// Unify the controls around the source-specific example lists, pharmacy
// rules and contribution calculations without copying live input fields.
export function mountCare() {
  const more = document.createElement('button');
  more.id = 'more-examples';
  more.type = 'button';
  more.setAttribute('aria-haspopup', 'dialog');
  more.innerHTML = 'More situations and conditions <span aria-hidden="true">→</span>';
  const rewards = $('rewards').closest('label');
  rewards.lastChild.textContent = ' Include rewards in my estimate';
  const settings = document.createElement('div');
  settings.id = 'reward-settings';
  settings.hidden = true;
  settings.innerHTML = `<label for="reward-mode">Rewards to count</label>
    <select id="reward-mode"><option value="all">Maximum estimated rewards</option><option value="custom">Only what I expect to earn</option></select>
    <div id="caps" hidden></div>`;
  if ($('reward-settings')) $('reward-settings').replaceWith(settings);
  else rewards.after(settings);
  if ($('more-examples')) $('more-examples').replaceWith(more);
  else {
    $('quickCare').after(more);
    more.insertAdjacentHTML('afterend', '<p class="hint">Browse visits, lab tests, imaging and more</p>');
    const hint = more.nextElementSibling;
    hint.after($('videoOption'), $('videoMissing'));
    $('videoOption').querySelector('label').lastChild.textContent = " I'd use video visits when they cost less";
    $('videoMissing').insertAdjacentHTML('afterend', `<details id="rx-options"><summary>Prescription assumptions</summary>
      <p class="hint">Examples exclude prescriptions. Add priced fills to include them. The estimate assumes approval of restrictions. Unknown tiers may produce a range.</p>
      <button type="button" class="link" id="care-rx">Check prescriptions →</button></details>`);
    $('rx-options').after($('rewardOption'), $('hsaTool'));
    $('rewardOption').querySelector('summary').textContent = 'How rewards are estimated';
  }
}
