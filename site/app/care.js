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

// Alternatives in a care example describe overlapping use. Keep the
// highest quantity for each service so removing one example is reversible.
export function exampleCounts(manual, groups) {
  const care = { ...manual };
  for (const lines of groups) {
    for (const [id, qty] of Object.entries(lines)) care[id] = Math.max(care[id] || 0, qty);
  }
  return care;
}

// A catalog can price the same service differently by person and source.
// Never coalesce personal quotes, individual additions or different rates.
export function careRows(basket) {
  const rows = new Map();
  for (const line of basket) {
    const key = line.example && line.localRates && !line.siteQuote && !line.rateCode
      ? JSON.stringify([line.member, line.householdIndex, line.service, line.reference, line.allowed])
      : line;
    if (!rows.has(key)) rows.set(key, { item: line, sources: [line] });
    else {
      const row = rows.get(key);
      row.sources.push(line);
      row.item = { ...row.item, ...exampleCounts({}, row.sources.map(({ qty }) => ({ qty }))) };
    }
  }
  return [...rows.values()];
}

export const surveyGroup = "Office visits from the U.S. survey";
export function visitScenarios(data) {
  const surveySamples = new Map(), alternate = new Map();
  const entries = {};
  const result = { surveySamples, alternate, entries };
  if (data?.year !== 2023 || !Array.isArray(data.cohorts)) return result;
  for (const { code, label, service, n, median, p75 } of data.cohorts) {
    if (!["pcp", "specialist"].includes(service) || typeof label !== "string" ||
        ![n, median, p75].every(Number.isInteger) || n < 100 || median < 1 || p75 < median || p75 > 99) continue;
    const names = [];
    for (const [kind, count] of [["Median", median], ["75th percentile", p75]]) {
      if (names.length && median === p75) break;
      const name = label + " · " + kind;
      entries[name] = { [service]: count };
      surveySamples.set(name, { code, n });
      names.push(name);
    }
    if (names.length === 2) {
      alternate.set(names[0], names[1]);
      alternate.set(names[1], names[0]);
    }
  }
  return result;
}

export function exampleGuide({ modal, groups, surveySamples, hint, search, details, toggle,
  selection, groupNote = () => '', yearLabels = new Map(), member, individual }) {
  modal("More situations and conditions", `<div class="guide example-guide">
    <p class="small">Use these examples to estimate costs. Your clinician can advise you on care.</p>
    <p class="small muted">${esc(hint)}</p>
    ${groups[surveyGroup] ? '<button type="button" class="link" id="survey-examples">Try visit counts from a national survey</button>' : ""}
    ${individual ? '<button type="button" class="link" id="single-care">Browse individual services</button>' : ''}
    <div class="example-fields">
      ${member?.options.length > 1 ? '<label>Who needs care?<select id="example-member"></select></label>' : ''}
      <label>Find care<input type="search" id="example-search" placeholder="Try heart or colonoscopy" autocomplete="off"></label>
      <label>Category<select id="example-group"><option value="">All categories</option>
        ${Object.keys(groups).map(group => `<option>${esc(group)}</option>`).join("")}</select></label>
    </div>
    <div id="example-results"></div>
    <div class="example-footer"><span class="small" role="status" id="example-status"></span>
      <button type="button" class="btn" id="examples-done">Done</button></div>
  </div>`);
  if (individual) $("single-care").onclick = () => { $("modal").close(); individual(); };
  const results = $("example-results");
  const update = () => {
    const active = selection();
    for (const button of results.querySelectorAll("[data-example]")) {
      const selected = active.has(button.dataset.example);
      button.setAttribute("aria-pressed", String(selected));
      button.querySelector("b").textContent = selected ? "✓ Added" : "+ Add";
    }
    $("example-status").textContent = `${active.size} example${active.size === 1 ? "" : "s"} selected`;
  };
  const render = () => {
    const matches = search($("example-search").value, $("example-group").value);
    results.innerHTML = matches.map(([group, names]) => `<section><h3>${esc(group)}</h3>
      ${group === surveyGroup ? `<p class="small">Choose a middle estimate (median) or a busier year (75th percentile). Switching replaces the other count. Add tests and prescriptions separately.</p>
        <details><summary>Where these numbers come from</summary>
        <p class="small">These are weighted annual counts among U.S. survey participants who had at least one office visit for that condition with that type of doctor. Primary care includes family, general and internal medicine. One visit can address multiple conditions.</p>
        <p class="small">These national examples don’t predict your care or local use. We show groups with at least 100 respondents. See the 2023 AHRQ Medical Expenditure Panel Survey
          <a href="https://meps.ahrq.gov/data_stats/download_data_files_detail.jsp?cboPufNumber=HC-248G" target="_blank" rel="noreferrer">office visits</a>,
          <a href="https://meps.ahrq.gov/data_stats/download_data_files_detail.jsp?cboPufNumber=HC-249" target="_blank" rel="noreferrer">conditions</a> and
          <a href="https://meps.ahrq.gov/data_stats/download_data_files_detail.jsp?cboPufNumber=HC-248I" target="_blank" rel="noreferrer">condition links</a>.</p></details>` : ""}
      ${groupNote(names)}
      ${names.map(name => {
        const lines = details(name).map(esc);
        if (surveySamples.has(name)) lines.push(`${surveySamples.get(name).n} respondents`);
        return `<button type="button" class="example-option" data-example="${esc(name)}">
          <strong>${esc(yearLabels.get(name) || name)}</strong><b></b><span>${lines.join(" · ")}</span></button>`;
      }).join("")}</section>`).join("") || '<p>No examples found. Try another term or add individual services in Expected care.</p>';
    update();
  };
  const person = $("example-member");
  if (person) {
    person.replaceChildren(...Array.from(member.options, opt => new Option(opt.text, opt.value)));
    person.value = member.value;
    person.onchange = () => { member.value = person.value; update(); };
  }
  $("example-search").oninput = render;
  if ($("survey-examples")) $("survey-examples").onclick = () => {
    $("example-search").value = "";
    $("example-group").value = surveyGroup;
    render();
  };
  $("example-group").onchange = render;
  $("examples-done").onclick = () => $("modal").close();
  results.onclick = e => {
    const button = e.target.closest("[data-example]");
    if (button) { toggle(button.dataset.example); update(); }
  };
  render();
}
