import { mount } from './application.js?v=08e2f62013';

// Every calculator URL starts here. Select capabilities from the source
// schema on the public page, independent of state or carrier.
const source = document.body.dataset.source || 'service-book';
const adapters = {
  'service-book': {
    modes: '.modes',
    load: () => import('../wa/king/app.js?v=321e9826de'),
  },
  catalog: {
    modes: '#modes', extra: '#extraModes', host: '#member-editor',
    names: { choose: 'results', have: 'estimate', find: 'directory' },
    load: () => import('../us/national.js?v=565ebeb2e0'),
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
  names: adapter.names, launch,
});
// Initial data and saved people must settle before accepting edits. Otherwise
// an early keystroke could disappear when the adapter restores the household.
const editor = document.getElementById('person-panel');
editor.inert = true;
const nameInput = document.getElementById("person-name");
nameInput.disabled = true;
const panels = await adapter.load();
await panels.attach(app);
editor.inert = false;
nameInput.disabled = false;
