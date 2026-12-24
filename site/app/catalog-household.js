import { privacyControls, bindPrivacy, transferPanel } from './dialogs.js?v=ac3ac6de53';
import { householdTransfer } from './transfer.js?v=d6c0d5d05f';
import { coverageLabels, coverageControl, coverageOrder, coverageLabel } from '../coverage-options.js?v=69ef0e95c4';
import { povertyGuideline } from './engine.js?v=92a9f40a06';
import { OPT_OUT, savingAllowed, setRemember, writeHousehold } from './privacy.js?v=3e4201b58d';
import { householdMembers } from '../us/household.js?v=1d9562e2f5';

const $ = id => document.getElementById(id);
const labels = { ...coverageLabels, appleMember: 'Medicaid / CHIP' };
const validAge = age => Number.isInteger(age) && age >= 0 && age <= 120;
const group = p => ({ key: p.coverage, label: labels[p.coverage], cls: 'group-plan' });
const label = (p, i) => p.name?.trim() || 'Person ' + (i + 1);

// Edit the same people as the detailed coverage and benefits cards. Keep
// ages and coverage assignments together when a person is removed.
export function catalogHousehold({ app, household, refresh, restore, customSize, showPlans, examples, applyCare, savedControls }) {
  $('privacy-controls').outerHTML = privacyControls({
    description: 'Names, ages, income, coverage and spending progress stay in this browser for this county.',
  });
  $('transfer-slot').outerHTML = transferPanel({
    automatic: true, description: 'Save household details for this county only. The file excludes estimates and bill details.',
  });
  const transfer = householdTransfer($('transfer-household'), app.launch);
  let selectedPlan;
  let active = 0, people = [], key, temporary, market, busy = false;
  const input = id => $(id).dispatchEvent(new Event('input', { bubbles: true }));
  const ages = () => people.map(p => p.age);
  const current = () => people[active];

  function save() {
    if (!key || temporary || busy || !people.length || !ages().every(validAge)) return;
    try {
      writeHousehold(key, {
        selectedPlan, activeMember: active,
        people: people.map(({ name, age, pregnant, choice, payer, network, progressByYear }) => ({ name, age, pregnant, choice, payer, network, progressByYear })),
        income: $('income').value, size: customSize() ? $('size').value : '',
      });
    } catch { $('saveStatus').textContent = 'Browser storage is unavailable.'; }
  }

  function reset() {
    active = 0;
    transfer.reset();
    people = [];
    selectedPlan = undefined;
    key = null;
    $('member-editor').hidden = $('household-bar').hidden = $('toggle-hero').hidden = true;
    $('modal').close();
  }

  async function open(state, county, preview) {
    selectedPlan = undefined;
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
      const plan = data.selectedPlan;
      if (plan?.kind === 'market' && typeof plan.id === 'string' && [2026, 2027].includes(plan.year))
        selectedPlan = { kind: 'market', id: plan.id, year: plan.year, variant: plan.variant };
      active = Number.isInteger(data.activeMember) && data.people[data.activeMember] ? data.activeMember : 0;
      people = data.people.map(p => ({
        progressByYear: p.progressByYear && typeof p.progressByYear === 'object' ? p.progressByYear : {},
        age: p.age, name: typeof p.name === 'string' ? p.name.slice(0, 40) : '',
        payer: p.choice==='workplace' ? p.payer : undefined,
        network: p.choice==='workplace' ? p.network : undefined,
        choice: Object.hasOwn(labels, p.choice) ? p.choice : undefined,
        pregnant: ['now', 'ended'].includes(p.pregnant) ? p.pregnant : 'none',
      }));
      restore(people, data);
    } catch { /* Missing or unusable local data never blocks the calculator. */ }
  }

  function draw(members, records, year, federal) {
    if (!members || !members.length || !members.every(m => validAge(m.age))) return;
    people = members.map((member, i) => ({
      ...member, progressByYear: people[i]?.progressByYear || {}, id: 'member-' + i, name: people[i]?.name || '',
      pregnant: member.age >= 19 ? people[i]?.pregnant || 'none' : 'none',
      choice: records[i]?.choice,
      payer: records[i]?.choice==='workplace' ? records[i].payer : undefined,
      network: records[i]?.choice==='workplace' ? records[i].network : undefined,
    }));
    active = Math.min(active, people.length - 1);
    $('member-editor').hidden = $('household-bar').hidden = $('toggle-hero').hidden = false;
    $('member-programs').hidden = current().coverage !== 'appleMember';
    app.drawPeople({ people }, current(), {
      personGroupInfo: group, personLabel: label, limit: 99,
      coverage: (root, p) => coverageControl(root, { ...p, selected: p.coverage }, labels),
    });
    const count = people.length;
    const income = $('income').value;
    const size = Math.max(count, Number($('size').value));
    const percent = federal && income && $('income').validity.valid
      ? ' · ' + Math.round(100 * Number(income) / povertyGuideline(market, size)) + '% FPL' : '';
    $('hh-summary').classList.toggle('solo-count', count === 1 && !percent);
    $('hh-summary').textContent = count + (count === 1 ? ' person' : ' people') + percent;
    $('market-help').textContent = year !== 2027 ? year + ' historical reference · confirm current benefits' :
      federal ? 'Income is optional. Leave blank for full prices.' : 'Check savings with your marketplace.';
    return current();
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
  const index = id => people.findIndex(person => person.id === id);
  app.bindPeople({
    current,
    remove(id) { remove(index(id)); },
    add() {
      if (people.length >= 99) return;
      active = people.length;
      people.push({ age: 35 });
      applyAges();
    },
    select(id) {
      if (index(id) < 0) return;
      active = index(id);
      refresh();
      save();
      $('person-name').focus();
    },
    rename() { refresh(); save(); },
    age(value) {
      current().age = value;
      applyAges();
    },
    choose(choice) {
      if (!Object.hasOwn(labels, choice)) return;
      const saved = household.save();
      saved[active].choice = choice;
      household.restore(saved);
      refresh();
      save();
    },
    pregnancy() {
      refresh();
      save();
    },
  });
  for (const id of ['income', 'aid', 'size', 'coveredAges', 'coverageMembers']) {
    $(id).addEventListener('input', () => queueMicrotask(save));
    $(id).addEventListener('change', () => queueMicrotask(save));
  }
  function privacy() {
    $('remember').checked = savingAllowed();
    $('saveLocal').hidden = !$('remember').checked;
    if (!$('remember').checked) {
      temporary = true;
      selectedPlan = undefined;
    }
    transfer.update();
    savedControls();
  }
  privacy();
  window.addEventListener('storage', e => {
    if (!e.key || e.key === OPT_OUT) privacy();
    if (key && e.key === key && !temporary && savingAllowed()) {
      temporary = true;
      $('saveStatus').textContent = 'Household changed in another tab. Reload before saving more edits.';
    }
  });
  bindPrivacy(() => {
    try {
      setRemember($('remember').checked);
      temporary = !savingAllowed();
      save();
      $('saveStatus').textContent = temporary ? 'Saved details removed across all counties.' : 'Saving enabled.';
    } catch { $('saveStatus').textContent = 'Browser storage is unavailable.'; }
    privacy();
  });
  $('open-wizard').onclick = async () => {
    const scope = key;
    $('open-wizard').disabled = true;
    try {
      const [{ openGuidedWizard }, choices] = await Promise.all([
        import('../wa/king/wizard.js?v=0bde7a2932'), examples().catch(() => []),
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
        $('size').value = model.size > people.length ? model.size : '';
        $('coveredAges').value = ages().join(', ');
        input('coveredAges');
        input('size');
        busy = false;
        save();
      };
      openGuidedWizard({
        state: model, items,
        modal: app.modal,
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
  function selectPlan(id, year, variant) {
    if (temporary || !savingAllowed()) return;
    selectedPlan = { kind: 'market', id, year, variant };
    save();
  }
  const picker = document.createElement('select');
  picker.id = 'spending-member';
  const field = document.createElement('label');
  field.className = 'field';
  field.append('Spending for', picker);
  $('paid').closest('.field').before(field);
  picker.onchange = () => {
    active = Number(picker.value);
    refresh();
    save();
  };
  function spendingMember() {
    const insured = people.filter(p => p.coverage === 'market');
    const member = insured.includes(current()) ? current() : insured[0];
    const options = insured.map(p => new Option(label(p,p.i), people.indexOf(p)));
    if (options.length !== picker.length || options.some((o,i) =>
        o.value !== picker.options[i].value || o.text !== picker.options[i].text))
      picker.replaceChildren(...options);
    picker.value = String(people.indexOf(member));
    field.hidden = people.length < 2 || !member;
    return member;
  }
  function clear() {
    selectedPlan = undefined;
    if (key) localStorage.removeItem(key);
  }
  return { draw, reset, open, selectPlan, spendingMember, save, clear,
    savedPlan: year => selectedPlan?.year === year ? selectedPlan.id : null };
}
