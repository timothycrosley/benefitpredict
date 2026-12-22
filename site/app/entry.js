import { mount } from './application.js?v=8b5a53cb05';

// Every calculator URL starts here. Select capabilities from the source
// schema on the public page, independent of state or carrier.
const source = document.body.dataset.source || 'service-book';
const adapters = {
  'service-book': {
    directoryState: 'WA',
    illustration: '/wa/king/sound.svg',
    directory: {
      plan: 'map-plan', care: 'map-care', code: 'map-code', query: 'map-query',
      zip: 'map-zip', radius: 'map-radius',
      count: 'map-count', reset: 'map-reset', toggle: 'map-toggle', list: 'map-list',
    },
    actions: { about: '#about-h', privacy: 'privacy', reset: 'reset', updates: true },
    load: () => import('../wa/king/app.js?v=2a7e981263'),
  },
  catalog: {
    directory: {
      plan: 'clinicPlan', care: 'clinicCare', code: 'clinicQuery', query: 'clinicLocation',
      count: 'clinicCount', reset: 'clinicReset', toggle: 'clinicToggle', list: 'clinicList',
    },
    actions: { privacy: 'privacyLink', reset: 'resetArea' },
    extra: '#extraModes',
    names: { choose: 'results', have: 'estimate', find: 'directory', careTitle: 'expectedTitle', careCount: 'itemCount', demo: 'householdDemo' },
    load: () => import('../us/national.js?v=b423333c89'),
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
  extra: adapter.extra && document.querySelector(adapter.extra),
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
