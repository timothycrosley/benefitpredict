import { mount } from './application.js?v=7c10678e53';

// Every calculator URL starts here. Select capabilities from the source
// schema on the public page, independent of state or carrier.
const source = document.body.dataset.source || 'service-book';
const adapters = {
  'service-book': {
    directoryState: 'WA',
    tools: {
      pregnancyId: 'publicPregnant', programName: 'Apple Health (Medicaid and CHIP)',
      drugExample: 'Try a name or strength',
      drugNote: 'Check each drug list for preapproval, alternatives and quantity limits.',
    },
    illustration: '/wa/king/sound.svg',
    directory: {
      plan: 'map-plan', care: 'map-care', code: 'map-code', query: 'map-query',
      zip: 'map-zip', radius: 'map-radius',
      count: 'map-count', reset: 'map-reset', toggle: 'map-toggle', list: 'map-list',
    },
    actions: { about: '#about-h', privacy: 'privacy', reset: 'reset', updates: true },
    load: () => import('../wa/king/app.js?v=27fc24fc08'),
  },
  catalog: {
    directory: {
      plan: 'clinicPlan', care: 'clinicCare', code: 'clinicQuery', query: 'clinicLocation',
      count: 'clinicCount', reset: 'clinicReset', toggle: 'clinicToggle', list: 'clinicList',
    },
    actions: { privacy: 'privacyLink', reset: 'resetArea' },
    tools: {
      pregnancyId: 'pregnant', programName: 'Medicaid and CHIP',
      drugExample: 'Try pantoprazole 20 mg',
      drugNote: 'You can show rules on plan cards or include priced fills in expected care. If a plan reports only a generic rate, we use it for preferred generics.',
    },
    names: { choose: 'results', have: 'estimate', find: 'directory', careTitle: 'expectedTitle', careCount: 'itemCount', demo: 'householdDemo' },
    load: () => import('../us/national.js?v=c36f866e93'),
  },
};
const adapter = adapters[source];
let installation = location.hash.startsWith('#install=') ? location.hash.slice(9) : '';
if (installation) history.replaceState(null, '', location.pathname + location.search);
const launch = {
  county: document.body.dataset.county || document.documentElement.dataset.county || 'King',
  takeInstall() {
    const payload = installation;
    installation = '';
    return payload;
  },
};
const app = mount({
  directoryState: adapter.directoryState, illustration: adapter.illustration,
  tools: adapter.tools,
  names: adapter.names, actions: adapter.actions, directory: adapter.directory, launch,
});
// Initial data and saved people must settle before accepting edits. Otherwise
// an early keystroke could disappear when the adapter restores the household.
const editor = document.getElementById('person-panel');
editor.inert = true;
const nameInput = document.getElementById("person-name");
nameInput.disabled = true;
try {
  const panels = await adapter.load();
  await panels.attach(app);
  editor.inert = false;
  nameInput.disabled = false;
} catch {
  const status = document.getElementById('status');
  status.hidden = false;
  const retry = document.createElement('button');
  retry.type = 'button';
  retry.textContent = 'Try again';
  retry.onclick = () => location.reload();
  status.replaceChildren('The calculator could not start. Check your connection. ', retry);
}
