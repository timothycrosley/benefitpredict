// Interactive client tabs and copy-to-clipboard buttons for all market guides.
const tabs = [...document.querySelectorAll("[data-ai-tab]")];
const panels = [...document.querySelectorAll("[data-ai-panel]")];

function activate(id) {
  for (const t of tabs) {
    const on = t.dataset.aiTab === id;
    t.setAttribute("aria-selected", String(on));
    t.tabIndex = on ? 0 : -1;
  }
  for (const p of panels) {
    p.hidden = p.dataset.aiPanel !== id;
  }
}

function openLocalSetup() {
  activate(location.hash === "#local-mcp" ? "local" : "url");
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
  setTimeout(() => {
    btn.textContent = prev;
  }, 1600);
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

for (const [index, tab] of tabs.entries()) {
  const id = tab.dataset.aiTab;
  const panel = panels.find((p) => p.dataset.aiPanel === id);
  tab.id = "tab-" + id;
  panel.id = "panel-" + id;
  tab.setAttribute("aria-controls", panel.id);
  panel.setAttribute("role", "tabpanel");
  panel.setAttribute("aria-labelledby", tab.id);
  panel.tabIndex = 0;
  tab.addEventListener("keydown", (event) => {
    const next = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: tabs.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    const target = tabs.at(next % tabs.length);
    target.focus();
    activate(target.dataset.aiTab);
  });
}
const market = document.getElementById("ai-market");
market.addEventListener("change", () => location.assign(market.value));
