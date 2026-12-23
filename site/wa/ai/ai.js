// Interactive client tabs and copy-to-clipboard buttons for /wa/ai/.
const tabs = [...document.querySelectorAll("[data-ai-tab]")];
const panels = [...document.querySelectorAll("[data-ai-panel]")];

function activate(id) {
  for (const t of tabs) {
    const on = t.dataset.aiTab === id;
    t.setAttribute("aria-pressed", String(on));
    t.setAttribute("aria-selected", String(on));
  }
  for (const p of panels) {
    p.hidden = p.dataset.aiPanel !== id;
  }
}

function openLocalSetup() {
  if (location.hash === "#local-mcp") activate("local");
}
openLocalSetup();
window.addEventListener("hashchange", openLocalSetup);

for (const tab of tabs) {
  tab.addEventListener("click", () => activate(tab.dataset.aiTab));
}

async function copyText(text, btn) {
  const prev = btn.textContent;
  try {
    await navigator.clipboard.writeText(text);
    btn.textContent = "Copied";
  } catch {
    btn.textContent = "Copy failed";
  }
  setTimeout(() => { btn.textContent = prev; }, 1600);
}

for (const btn of document.querySelectorAll("[data-copy]")) {
  btn.addEventListener("click", () => copyText(btn.dataset.copy, btn));
}

for (const btn of document.querySelectorAll("[data-copy-target]")) {
  btn.addEventListener("click", () => {
    const el = document.getElementById(btn.dataset.copyTarget);
    if (el) copyText(el.textContent.trim(), btn);
  });
}
