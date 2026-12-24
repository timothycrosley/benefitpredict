// Reuse the provider lookup without putting a household, network or query in a URL.
let dialog, frame, ready = false, selection;

function send() {
  if (ready && dialog.open) frame.contentWindow.postMessage(selection, location.origin);
}

export function openWorkplace({ state, county, code, payer, network } = {}) {
  selection = {type:"workplace-select", state, county, code, payer, network};
  if (!dialog) {
    dialog = document.createElement("dialog");
    dialog.id = "workplace-search";
    dialog.setAttribute("aria-label","Workplace network prices");
    dialog.style.cssText = "width:min(96vw,1000px);height:min(92dvh,900px);max-width:96vw;max-height:94dvh;padding:0;border:0;border-radius:16px;background:white;color:#103d39;margin:auto;overflow:hidden";
    const bar = document.createElement("div");
    bar.style.cssText = "display:flex;align-items:center;justify-content:space-between;padding:0 18px;height:62px;border-bottom:1px solid #cadcd7";
    const heading = document.createElement("strong");
    heading.textContent = "Workplace prices";
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "Close ×";
    close.style.cssText = "font:inherit;background:#e0f5ed;color:#07493d;border:0;padding:8px 14px;border-radius:24px;cursor:pointer";
    close.onclick = () => dialog.close();
    bar.append(heading,close);
    frame = document.createElement("iframe");
    frame.title = "Find workplace rates by network and service";
    frame.style.cssText = "width:100%;height:calc(100% - 63px);border:0;display:block";
    window.addEventListener("message", event => {
      if (event.origin !== location.origin || event.source !== frame.contentWindow) return;
      if (event.data?.type==="workplace-ready") { ready = true; send(); }
      if (event.data?.type==="workplace-close") dialog.close();
    });
    frame.src = "/us/workplace/?embed";
    dialog.append(bar,frame);
    document.body.append(dialog);
  }
  dialog.showModal();
  send();
}
