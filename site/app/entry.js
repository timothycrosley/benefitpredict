import { mount } from './application.js?v=4897e5163d';

// Every calculator URL starts here. Select capabilities from the source
// schema on the public page, independent of state or carrier.
const source = document.body.dataset.source || 'service-book';
const adapters = {
  'service-book': {
    modes: '.modes',
    actions: { about: '#about-h', privacy: 'privacy', reset: 'reset', updates: true },
    load: () => import('../wa/king/app.js?v=47f4e03f32'),
  },
  catalog: {
    actions: { privacy: 'privacyLink', reset: 'resetArea' },
    modes: '#modes', extra: '#extraModes', host: '#member-editor',
    names: { choose: 'results', have: 'estimate', find: 'directory' },
    load: () => import('../us/national.js?v=6fcf72254d'),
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
  modes: document.querySelector(adapter.modes),
  extra: adapter.extra && document.querySelector(adapter.extra),
  host: adapter.host && document.querySelector(adapter.host),
  names: adapter.names, actions: adapter.actions, launch,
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
