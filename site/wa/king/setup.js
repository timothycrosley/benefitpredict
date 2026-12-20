import { prepareInstall, cancelInstall } from './household-transfer.js?v=20261220ad';
import { installGuide } from './install-guide.js?v=20261220z';

const slug = new URL('./', location.href).pathname.split('/').at(-2);
const store = 'benefitpredict.wa.' + slug + '.v2';
const ticket = store + '.prepare';
const remembering = () => localStorage.getItem('benefitpredict.no_remember') !== '1';
const status = document.getElementById('setup-status');
const steps = document.getElementById('setup-steps');
const stop = document.querySelector('[data-stop]');

function end(message) {
  steps.hidden = stop.hidden = true;
  status.textContent = message;
  status.hidden = false;
}
async function start() {
  // Only a click in this tab may initiate an installation. A copied page
  // address or a restored history entry must never generate another key.
  const requested = Number(sessionStorage.getItem(ticket));
  sessionStorage.removeItem(ticket);
  if (!requested || Date.now() - requested > 60000 || !remembering()) {
    end('Setup isn’t active. Return to your plan and choose Manage offline access to start again.');
    return;
  }
  await prepareInstall({store, downloadStore:store.replace('.v2','.download.v2'), remembering}, () =>
    end('Setup expired. Return to Manage offline access to prepare a new icon.'));
  status.hidden = true;
  steps.querySelector('div').innerHTML = installGuide().html;
  steps.hidden = stop.hidden = false;
  stop.onclick = () => {
    cancelInstall();
    end('Automatic setup canceled. Your offline download is still available in this browser.');
  };
  window.addEventListener('storage', event => {
    if (!remembering() || event.key === null || (event.key === store && !event.newValue)) {
      cancelInstall();
      end('Automatic setup canceled.');
    }
  });
}
start().catch(() => end('Couldn’t prepare automatic setup. Return to Manage offline access to try again or export an encrypted file.'));
