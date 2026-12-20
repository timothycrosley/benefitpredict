// Choose instructions locally. The actual browser prompt takes precedence.
export function installGuide(nav = navigator) {
  const ua = nav.userAgent;
  const ipad = /iPad/.test(ua) || (nav.platform === 'MacIntel' && nav.maxTouchPoints > 1);
  const apple = ipad || /iPhone|iPod/.test(ua);
  const android = /Android/.test(ua) || nav.userAgentData?.platform === 'Android';
  const safari = /Safari/.test(ua) && !/Chrome|CriOS|EdgiOS|FxiOS|OPiOS/.test(ua);
  let title, steps;
  if (apple) {
    title = 'Add to your ' + (ipad ? 'iPad' : 'iPhone');
    steps = [
      safari ? 'Tap <b>Share</b> in Safari. You may need to open the page menu first.' :
        'Open this page in <b>Safari</b> and follow any setup instructions there. Tap <b>Share</b>.',
      'Choose <b>Add to Home Screen</b>. If missing, look in <b>Edit Actions</b>.',
      'Leave <b>Open as Web App</b> on if shown, then tap <b>Add</b>.'
    ];
  } else if (android) {
    title = 'Install on Android';
    steps = /Firefox/.test(ua) ? ['Tap the Firefox menu and choose <b>Install</b>.','Confirm <b>Add to Home screen</b>.'] :
      ['Open the browser menu <b>⋮</b>. Select <b>Install and create shortcut</b> or <b>Add to Home screen</b>.','Tap <b>Install</b> and confirm. If you only see a shortcut, try Chrome.'];
  } else if (safari && /Macintosh/.test(ua)) {
    title = 'Install on your Mac';
    steps = ['In Safari, choose <b>File → Add to Dock</b>.','Select <b>Add</b>, then open the app from the Dock.'];
  } else if (/Edg\//.test(ua)) {
    title = 'Install with Edge';
    steps = ['Open <b>Settings and more → More tools → Apps</b>.','Choose <b>Install this site as an app</b> and confirm.'];
  } else {
    title = 'Install on this device';
    steps = ['Look for the install icon in the address bar. In Chrome, open <b>⋮ → Cast, save, and share</b>.','Choose <b>Install page as app</b> and confirm. If unavailable, try Chrome or Edge.'];
  }
  return {apple, title, html:'<strong>'+title+'</strong><ol>'+steps.map(step=>'<li>'+step+'</li>').join('')+'</ol>'};
}

const instructions = globalThis.document?.getElementById('install-instructions');
if (instructions) {
  const action = document.getElementById('install-now');
  instructions.innerHTML = installGuide().html;
  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault();
    action.hidden = false;
    action.onclick = async () => {
      action.hidden = true;
      await event.prompt();
    };
  });
  window.addEventListener('appinstalled', () => {
    action.hidden = true;
    instructions.textContent = 'Installed. Open BenefitPredict to import your household.';
  });
}
