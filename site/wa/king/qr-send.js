import encode from './vendor/qr/index.js';
import {sealInstall} from './household-transfer.js?v=9d56303a08';
import {frames} from './qr-parts.js?v=07661e81fb';

export function phoneSetup({modal,slug,options,downloadChoices,persist}) {
  const {members,active} = downloadChoices();
  modal('Get BenefitPredict on your phone', `
    <section id="qr-send">
      <p>Scan with your phone’s camera to open setup. Then start the scanner on your phone and choose what to transfer here.</p>
      <canvas aria-label="Scan to open phone setup"></canvas>
      <p class="small">Keep your screen private. Anyone who scans both the data and key can copy your details. The encrypted install link may sync across devices. The key stays separate and expires within 10 minutes.</p>
      <div data-scope><button class="btn" data-qr-one></button>
        <button class="btn secondary" data-qr-all>Whole household</button></div>
      <p role="status"></p>
    </section>`);
  const root = document.getElementById('qr-send');
  const get = selector => root.querySelector(selector);
  const canvas = get('canvas');
  const one = get('[data-qr-one]'), all = get('[data-qr-all]');
  one.textContent = members.length===1 ? 'Show transfer codes' : 'Just '+active.name;
  one.disabled = !active.ready;
  all.hidden = members.length===1;
  all.disabled = members.some(p=>!p.ready);
  if (all.disabled) get('[role=status]').textContent = 'Select coverage for everyone to send the whole household.';
  function draw(text) {
    const matrix = encode(text,'raw',{border:4});
    const scale = 6;
    canvas.width = canvas.height = matrix.length*scale;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = 'white';
    ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.fillStyle = 'black';
    matrix.forEach((row,y)=>row.forEach((dark,x)=>{
      if (dark) ctx.fillRect(x*scale,y*scale,scale,scale);
    }));
  }
  draw(new URL('setup.html?scan',location.href).href);
  let codes, timer, expiry, stopped = false;
  const events = new AbortController();
  function stop() {
    stopped = true;
    events.abort();
    clearInterval(timer);
    clearTimeout(expiry);
    codes = null;
    canvas.width = 0;
    root.textContent = 'Transfer closed. Start again from your plan if needed.';
  }
  const signal = events.signal;
  root.closest('dialog').addEventListener('close',stop,{signal});
  window.addEventListener('pagehide',stop,{signal});
  window.addEventListener('storage',e=>{
    if (!options.remembering() || e.key===options.store || e.key===null) stop();
  },{signal});
  async function begin(person) {
    one.disabled = all.disabled = true;
    let until;
    try {
      if (!options.remembering()) return stop();
      persist();
      const sealed = await sealInstall(options,person);
      if (stopped || !root.isConnected || !options.remembering()) return stop();
      codes = frames(slug,sealed);
      until = new Date(sealed.expires).toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'});
      expiry = setTimeout(stop,sealed.expires-Date.now());
    } catch {
      stop();
      root.textContent = 'Couldn’t prepare transfer codes. Try one person or use the encrypted file option for a large household.';
      return;
    }
    const size = codes.length-1;
    root.innerHTML = `<p>Keep the phone scanner pointed here. Show the key only when your phone asks for it.</p>
      <div data-screen></div><p data-count></p>
      <div data-play><button class="link" data-prev>Previous</button>
        <button class="link" data-pause>Pause</button><button class="link" data-next>Next</button></div>
      <button class="btn" data-key>Show separate key</button>
      <button class="link" data-finish>Finish</button>`;
    get('[data-screen]').append(canvas);
    get('[data-play]').hidden = size===1;
    let index = 1;
    function show(i) {
      if (!codes) return;
      index = i;
      const label = i ? 'Data code '+i+' of '+size : 'Key · Scan once, then finish here';
      get('[data-count]').textContent = label+' · Expires '+until;
      canvas.setAttribute('aria-label',label);
      draw(codes[i]);
    }
    function pause() {
      clearInterval(timer);
      timer = null;
      get('[data-pause]').textContent = 'Play';
    }
    function play() {
      get('[data-pause]').textContent = 'Pause';
      timer = setInterval(()=>show(index%size+1),1200);
    }
    get('[data-prev]').onclick = ()=>{ pause(); show(index===1 ? size : index-1); };
    get('[data-next]').onclick = ()=>{ pause(); show(index%size+1); };
    get('[data-pause]').onclick = ()=>timer ? pause() : play();
    get('[data-key]').onclick = e=>{
      pause();
      const key = index!==0;
      get('[data-play]').hidden = key || size===1;
      e.currentTarget.textContent = key ? 'Back to data codes' : 'Show separate key';
      show(key ? 0 : 1);
    };
    get('[data-finish]').onclick = ()=>root.closest('dialog').close();
    show(1);
    if (size>1 && !matchMedia('(prefers-reduced-motion: reduce)').matches) play();
    else pause();
    root.closest('dialog').scrollTop = 0;
  }
  one.onclick = ()=>begin(active.id);
  all.onclick = ()=>begin(null);
}
