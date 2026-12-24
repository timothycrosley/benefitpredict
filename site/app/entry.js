import { mount } from './application.js?v=e7a1c98ef9';

// Every calculator URL starts here. Select capabilities from the source
// schema on the public page, independent of state or carrier.
const source = document.body.dataset.source || 'service-book';
const adapters = {
  'service-book': {
    directoryState: 'WA',
    tools: {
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
    load: () => import('../wa/king/app.js?v=4f52339a91'),
  },
  catalog: {
    directory: {
      plan: 'clinicPlan', care: 'clinicCare', code: 'clinicQuery', query: 'clinicLocation',
      count: 'clinicCount', reset: 'clinicReset', toggle: 'clinicToggle', list: 'clinicList',
    },
    actions: { privacy: 'privacyLink', reset: 'resetArea' },
    tools: {
      drugExample: 'Try pantoprazole 20 mg',
      drugNote: 'You can show rules on plan cards or include priced fills in expected care. If a plan reports only a generic rate, we use it for preferred generics.',
    },
    names: { choose: 'results', have: 'estimate', find: 'directory', careTitle: 'expectedTitle', careCount: 'itemCount', demo: 'householdDemo' },
    load: () => import('../us/national.js?v=f2add9bc86'),
  },
};
const adapter = adapters[source];
// The homepage shortcut carries no household data. Consume it before the
// county router updates the URL, then use the normal controls after restore.
const phoneSetup = location.hash === '#phone-setup';
if (phoneSetup) history.replaceState(history.state, '', location.pathname + location.search);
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
  if (phoneSetup && !document.getElementById('workspace').hidden) {
    document.getElementById('household-offline').click();
    const modal = document.getElementById('modal');
    const phone = modal.querySelector('[data-phone]:not([hidden])');
    const transfer = modal.querySelector('#transfer-household:not([hidden])');
    if (phone) phone.click();
    else if (transfer && source === 'catalog') {
      transfer.open = true;
      transfer.querySelector('summary').focus();
    }
  }
} catch {
  const status = document.getElementById('status');
  status.hidden = false;
  const retry = document.createElement('button');
  retry.type = 'button';
  retry.textContent = 'Try again';
  retry.onclick = () => location.reload();
  status.replaceChildren('The calculator could not start. Check your connection. ', retry);
}
