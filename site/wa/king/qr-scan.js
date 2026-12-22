import decode from './vendor/qr/decode.js';
import {collector} from './qr-parts.js?v=07661e81fb';

export function scanSetup(slug,status,remembering,complete) {
  document.querySelector('h1').textContent = 'Scan from your computer';
  document.querySelector('[data-open-care]').hidden = true;
  status.textContent = 'Use only your own computer. Start the scanner, then show the transfer codes on your computer. Keep the entire square in view.';
  const panel = document.createElement('section');
  panel.innerHTML = `<video playsinline muted hidden style="width:100%;aspect-ratio:1;object-fit:cover;border-radius:12px"></video>
    <button class="btn">Start scanner</button>
    <p class="small">The camera reads codes on this device. The encrypted setup link may persist or sync. Its separate key cookie expires within 10 minutes. Existing app details won’t be replaced.</p>
    <a href="./install.html">Use the encrypted file option instead</a>`;
  status.after(panel);
  const video = panel.querySelector('video');
  const button = panel.querySelector('button');
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d',{willReadFrequently:true});
  let timer,expiry,session = 0;
  function stop(message) {
    session++;
    clearTimeout(timer);
    clearTimeout(expiry);
    expiry = null;
    video.srcObject?.getTracks().forEach(track=>track.stop());
    video.srcObject = null;
    video.hidden = true;
    canvas.width = 0;
    button.disabled = !remembering();
    button.textContent = 'Start scanner';
    if (message) status.textContent = message;
  }
  window.addEventListener('pagehide',()=>stop('Scan again when ready.'));
  window.addEventListener('storage',()=>{ if (!remembering()) stop('Saving is turned off in Privacy.'); });
  button.onclick = async ()=>{
    if (video.srcObject) return stop('Scan canceled.');
    if (!remembering()) return stop('Turn on saving in Privacy before scanning.');
    const current = ++session;
    expiry = setTimeout(()=>stop('Scanner timed out. Start again when ready.'),600000);
    button.disabled = true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'},width:{ideal:1280},height:{ideal:1280}}});
      if (session!==current) return stream.getTracks().forEach(track=>track.stop());
      video.srcObject = stream;
      video.hidden = false;
      await video.play();
    } catch {
      if (current===session) stop('Couldn’t open the camera. Allow camera access in your browser or use the file option.');
      return;
    }
    if (session!==current) return;
    button.disabled = false;
    button.textContent = 'Cancel scan';
    status.textContent = 'Show the data codes on your computer. Hold steady while they cycle.';
    const accept = collector(slug);
    // A stationary camera can keep sampling the same blurred module edges.
    // Vary pixel alignment on misses, still decoding only one frame per tick.
    const scales = [1, 0.91, 0.8, 0.96];
    let attempt = 0;
    function scan() {
      if (session!==current) return;
      const {videoWidth:w,videoHeight:h} = video;
      const crop = Math.min(w,h);
      let result;
      if (crop && video.readyState>=2) {
        const size = Math.round(Math.min(crop,900) * scales[attempt]);
        if (canvas.width!==size) canvas.width = canvas.height = size;
        ctx.drawImage(video,(w-crop)/2,(h-crop)/2,crop,crop,0,0,size,size);
        try { result = accept(decode(ctx.getImageData(0,0,size,size))); }
        catch { /* A partial or blurred frame is normal while aiming. */ }
        attempt = result ? 0 : (attempt + 1) % scales.length;
      }
      if (result?.secret) {
        stop('Preparing your Home Screen app…');
        panel.remove();
        complete(result);
        return;
      }
      if (result) {
        clearTimeout(expiry);
        expiry = setTimeout(()=>stop('Transfer expired. Start again on your computer.'),result.expires-Date.now());
        status.textContent = result.count===result.size ? 'All data received. Choose “Show separate key” on your computer and scan it now.'
          : 'Scanned '+result.count+' of '+result.size+'. Looking for code '+result.missing+'. Missed codes will repeat.';
      }
      timer = setTimeout(scan,150);
    }
    scan();
  };
}
