// Keep snippets readable and selectable even when scripting is unavailable.
function highlight(code, source) {
  const tokens = /("[^"\n]*"|'[^'\n]*'|\b(?:as|await|const|def|else|fn|for|from|if|import|in|let|mut|new|of|return|type|use)\b|\b[\d_]+(?:\.\d+)?\b)/g;
  code.replaceChildren();
  for (const [i, part] of source.split(tokens).entries()) {
    if (i % 2 === 0) {
      code.append(part);
    } else {
      const tag = /^["']/.test(part) ? "i" : /^\d/.test(part) ? "span" : "b";
      const el = document.createElement(tag);
      el.textContent = part;
      code.append(el);
    }
  }
}

for (const demo of document.querySelectorAll(".choices")) {
  const sample = demo.nextElementSibling;
  const code = sample.querySelector("code");
  const template = code.textContent;
  const values = demo.closest("section").querySelectorAll(".result dd");
  demo.hidden = false;
  demo.addEventListener("click", event => {
    const choice = event.target.closest("button");
    if (!choice) return;
    for (const button of demo.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button === choice));
    }
    highlight(code, template.replace(demo.dataset.token, choice.dataset.value));
    choice.dataset.result.split("|").forEach((text, i) => { values[i].textContent = text; });
  });

  const save = sample.querySelector("[data-save]");
  save.hidden = false;
  save.addEventListener("click", () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([code.textContent + "\n"], {type: "text/plain"}));
    link.download = sample.querySelector(".file span").textContent;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  });
}

for (const snippet of document.querySelectorAll("pre code")) {
  let source = snippet.textContent;
  if (["localhost", "127.0.0.1"].includes(location.hostname)) {
    source = source.replace("https://benefitpredict.org/guides/benefitpredict-data.tgz",
      location.origin + "/guides/benefitpredict-data.tgz");
  }
  highlight(snippet, source);
}
for (const button of document.querySelectorAll("[data-copy]")) {
  button.hidden = false;
  button.setAttribute("aria-live", "polite");
  button.addEventListener("click", async () => {
    const snippet = button.closest(".sample, .install").querySelector("code");
    try {
      await navigator.clipboard.writeText(snippet.textContent);
      button.textContent = "Copied";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(snippet);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      button.textContent = "Selected";
    }
    setTimeout(() => { button.textContent = "Copy"; }, 2000);
  });
}
const links = [...document.querySelectorAll("aside a")];
const sections = links.map(link => document.querySelector(link.hash));
function updateSection() {
  let current = sections.findIndex(section => !section.hidden);
  sections.forEach((section, i) => {
    if (!section.hidden && section.getBoundingClientRect().top <= 90) current = i;
  });
  if (innerHeight + scrollY >= document.documentElement.scrollHeight - 1) current = links.length - 1;
  links.forEach((link, i) => {
    if (i === current) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  });
}
updateSection();
addEventListener("scroll", updateSection, {passive:true});

const modes = document.querySelector(".modes");
if (modes) {
  function selectMode(mode) {
    for (const button of modes.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
    }
    for (const el of document.querySelectorAll("[data-for]")) {
      el.hidden = el.dataset.for !== mode;
    }
    updateSection();
  }
  modes.hidden = false;
  modes.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (button) selectMode(button.dataset.mode);
  });
  // A direct link to the pricing example must also work from data-only mode.
  document.querySelectorAll('a[href="#native"]').forEach(link => {
    link.addEventListener("click", () => selectMode("native"));
  });
  selectMode("native");
}
