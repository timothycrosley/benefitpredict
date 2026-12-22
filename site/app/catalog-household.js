import { householdTransfer } from './transfer.js';
import { drawPeople } from './application.js';
import { coverageLabels, coverageControl, coverageOrder, coverageLabel } from '../coverage-options.js';
import { povertyGuideline } from './engine.js';
import { OPT_OUT, savingAllowed, setRemember, writeHousehold } from './privacy.js';
import { householdMembers } from '../us/household.js';

const $ = id => document.getElementById(id);
const labels = { ...coverageLabels, appleMember: 'Medicaid / CHIP' };
const validAge = age => Number.isInteger(age) && age >= 0 && age <= 120;
const group = p => ({ key: p.coverage, label: labels[p.coverage], cls: 'group-plan' });
const label = (p, i) => p.name?.trim() || 'Person ' + (i + 1);

// Edit the same people as the detailed coverage and benefits cards. Keep
// ages and coverage assignments together when a person is removed.
export function catalogHousehold({ launch, household, refresh, restore, customSize, showPlans, examples, applyCare, savedControls }) {
  const transfer = householdTransfer($('transfer-household'), launch);
  let active = 0, people = [], key, temporary, market, busy = false;
  const input = id => $(id).dispatchEvent(new Event('input', { bubbles: true }));
  const ages = () => people.map(p => p.age);
  const current = () => people[active];

  function save() {
    if (!key || temporary || busy || !people.length || !ages().every(validAge)) return;
    try {
      writeHousehold(key, {
        people: people.map(({ name, age, pregnant, choice }) => ({ name, age, pregnant, choice })),
        income: $('income').value, size: customSize() ? $('size').value : '',
      });
    } catch { $('saveStatus').textContent = 'Browser storage is unavailable.'; }
  }

  function reset() {
    active = 0;
    transfer.reset();
    people = [];
    key = null;
    $('member-editor').hidden = $('household-bar').hidden = $('toggle-hero').hidden = true;
    $('modal').close();
  }

  async function open(state, county, preview) {
    market = state;
    temporary = preview;
    key = 'benefitpredict.household.' + state + '.' + county;
    const target = key;
    await transfer.connect(target, save);
    if (target !== key || preview || !savingAllowed()) return;
    try {
      const data = JSON.parse(localStorage.getItem(key));
      if (!Array.isArray(data?.people) || !data.people.length || data.people.length > 99 ||
          !data.people.every(p => validAge(p?.age))) return;
      people = data.people.map(p => ({
        age: p.age, name: typeof p.name === 'string' ? p.name.slice(0, 40) : '',
        choice: Object.hasOwn(labels, p.choice) ? p.choice : undefined,
        pregnant: ['now', 'ended'].includes(p.pregnant) ? p.pregnant : 'none',
      }));
      restore(people, data);
    } catch { /* Missing or unusable local data never blocks the calculator. */ }
  }

  function draw(members, records, year, federal) {
    if (!members || !members.length || !members.every(m => validAge(m.age))) return;
    people = members.map((member, i) => ({
      ...member, id: 'member-' + i, name: people[i]?.name || '',
      pregnant: member.age >= 19 ? people[i]?.pregnant || 'none' : 'none',
      choice: records[i]?.choice,
    }));
    active = Math.min(active, people.length - 1);
    $('member-editor').hidden = $('household-bar').hidden = $('toggle-hero').hidden = false;
    drawPeople({ people }, current(), {
      personGroupInfo: group, personLabel: label, limit: 99,
      coverage: (root, p) => coverageControl(root, { ...p, selected: p.coverage }, labels),
    });
    const count = people.length;
    const income = $('income').value;
    const size = Math.max(count, Number($('size').value));
    const percent = federal && income && $('income').validity.valid
      ? ' · ' + Math.round(100 * Number(income) / povertyGuideline(market, size)) + '% FPL' : '';
    $('hh-summary').textContent = count + (count === 1 ? ' person' : ' people') + percent;
    $('market-help').textContent = year !== 2027 ? year + ' historical reference · confirm current benefits' :
      federal ? 'Income is optional. Leave blank for full prices.' : 'Check savings with your marketplace.';
    $('other-household').textContent = federal ? 'Household size and savings' : 'Household and coverage';
  }
  function applyAges() {
    $('coveredAges').value = ages().join(', ');
    input('coveredAges');
    save();
  }
  function remove(i) {
    if (people.length < 2 || i < 0) return;
    people.splice(i, 1);
    const saved = household.save();
    saved.splice(i, 1);
    household.restore(saved);
    active = Math.min(i, people.length - 1);
    applyAges();
    $('person-name').focus();
  }
  $('add-person').onclick = () => {
    if (people.length >= 99) return;
    active = people.length;
    people.push({ age: 35 });
    applyAges();
    $('person-name').focus();
  };
  $('remove-person').onclick = () => remove(active);
  $('people-tabs').onclick = event => {
    const button = event.target.closest('button');
    if (!button) return;
    const index = people.findIndex(p => p.id === (button.dataset.person || button.dataset.tabRemove));
    if (button.dataset.tabRemove) return remove(index);
    if (index >= 0) {
      active = index;
      refresh();
      $('person-name').focus();
    }
  };
  $('person-name').oninput = e => {
    current().name = e.target.value;
    refresh();
    save();
  };
  $('person-age').oninput = e => {
    current().age = e.target.valueAsNumber;
    applyAges();
  };
  const choose = choice => {
    if (!Object.hasOwn(labels, choice)) return;
    const saved = household.save();
    saved[active].choice = choice;
    household.restore(saved);
    refresh();
    save();
  };
  $('person-coverage').onclick = e => choose(e.target.closest('button')?.dataset.cov);
  $('person-coverage').onchange = e => choose(e.target.value);
  function pregnancy() {
    current().pregnant = $('person-pregnant').checked ? $('person-pregnant-when').value : 'none';
    $('pregnant').checked = people.some(p => p.pregnant === 'now');
    input('pregnant');
    save();
  }
  $('person-pregnant').onchange = $('person-pregnant-when').onchange = pregnancy;
  $('other-household').onclick = () => {
    showPlans();
    const field = $('sizeField').hidden ? $('coveredAges') : $('size');
    field.focus();
    field.scrollIntoView({ block: 'center' });
  };
  for (const id of ['income', 'aid', 'size', 'coveredAges', 'coverageMembers']) {
    $(id).addEventListener('input', () => queueMicrotask(save));
    $(id).addEventListener('change', () => queueMicrotask(save));
  }
  $('coverageMembers').addEventListener('click', e => {
    if (e.target.closest('[data-choice]')) save();
  });
  function privacy() {
    $('remember').checked = savingAllowed();
    $('saveLocal').hidden = !$('remember').checked;
    if (!$('remember').checked) temporary = true;
    transfer.update();
    savedControls();
  }
  privacy();
  window.addEventListener('storage', e => {
    if (!e.key || e.key === OPT_OUT) privacy();
  });
  $('remember').onchange = () => {
    try {
      setRemember($('remember').checked);
      temporary = !savingAllowed();
      save();
      $('saveStatus').textContent = temporary ? 'Saved details removed across all counties.' : 'Saving enabled.';
    } catch { $('saveStatus').textContent = 'Browser storage is unavailable.'; }
    privacy();
  };
  $('forget').onclick = () => {
    $('remember').checked = false;
    $('remember').onchange();
  };
  $('open-wizard').onclick = async () => {
    const scope = key;
    $('open-wizard').disabled = true;
    try {
      const [{ openGuidedWizard }, choices] = await Promise.all([
        import('../wa/king/wizard.js'), examples().catch(() => []),
      ]);
      if (scope !== key) return;
      const starters = {}, items = new Map(), descriptions = {};
      choices.forEach(([name, lines], i) => {
        const id = 'example' + i;
        starters[name] = { [id]: 1 };
        items.set(id, { name, lines });
        descriptions[name] = lines.some(line => line.nonlocal) ? 'Includes nonlocal sample prices.' : 'Review prices in your care list.';
      });
      const model = {
        people: people.map(p => ({ ...p, care: {}, coverageSource: p.choice ? 'manual' : undefined })),
        income: $('income').value, size: Number($('size').value) || people.length,
      };
      const sync = () => {
        people = model.people;
        busy = true;
        const saved = household.save();
        household.restore(people.map(p => ({ ...saved[p.i], choice: p.coverage })));
        $('income').value = model.income;
        $('aid').checked = !!model.income;
        $('pregnant').checked = people.some(p => p.pregnant === 'now');
        $('size').value = model.size > people.length ? model.size : '';
        $('coveredAges').value = ages().join(', ');
        input('coveredAges');
        input('size');
        busy = false;
        save();
      };
      openGuidedWizard({
        state: model, items,
        modal(title, body) {
          $('modal-title').textContent = title;
          $('modal-content').innerHTML = body;
          $('modal').showModal();
        },
        market: {
          code: market, program: labels.appleMember, starters, descriptions,
          guideline: size => povertyGuideline(market, size),
          gauge: ({ fpl }) => '<p>About ' + Math.round(fpl) + '% of the federal poverty guideline. Check eligibility with your state.</p>',
          incomeHelp: 'Income can affect Medicaid, CHIP and marketplace savings. Confirm eligibility and final prices with the program.',
          publicShopper: p => p.coverage === 'appleMember',
          choose(p, choice) { p.coverage = choice; p.coverageSource = 'manual'; },
          options(p, state) {
            const [member] = householdMembers([p.age], [{ choice: p.coverage }], market, state.income, state.size);
            const { primary, other } = member || coverageOrder(p.age, false);
            return [...primary, ...other].map(id => '<option value="' + id + '"' +
              (id === p.coverage ? ' selected' : '') + '>' + coverageLabel(id, p.coverage, labels) + '</option>').join('');
          },
        },
        onUpdate: sync,
        onFinish() {
          sync();
          applyCare(model.people, items);
          showPlans();
        },
      });
    } catch { $('market-help').textContent = 'Setup unavailable. You can still edit each person below.'; }
    finally { $('open-wizard').disabled = false; }
  };
  return { draw, reset, open, clear() { if (key) localStorage.removeItem(key); } };
}
