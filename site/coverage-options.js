// The ordering depends only on the person's inputs, never on the last click.
export function coverageOrder(age, eligible) {
  const order =
    age >= 65
      ? ["medicare", "workplace", "appleMember", "market"]
      : eligible
        ? ["appleMember", "market", "workplace", "medicare"]
        : ["market", "workplace", "appleMember", "medicare"];
  return { primary: order.slice(0, 2), other: [...order.slice(2), "none"] };
}
export const coverageLabels = {
  market: "Marketplace",
  workplace: "Workplace",
  medicare: "Medicare",
  appleMember: "Apple Health",
  none: "Uninsured",
};

// Keep the distinction from Medicare Advantage visible when choosing a plan.
export function coverageLabel(id, selected, labels = coverageLabels) {
  return id === "medicare" && selected !== id ? "Original Medicare (Parts A & B)" : labels[id];
}

export function coverageControl(root, { primary, other, selected }, labels = coverageLabels) {
  const key = [...primary, ...other].join(",");
  if (root.dataset.order !== key) {
    root.dataset.order = key;
    root.innerHTML =
      primary.map((id) => `<button type="button" data-cov="${id}">${coverageLabel(id, selected, labels)}</button>`).join("") +
      `<select id="program" aria-label="Other coverage">
        <option value="" disabled hidden>Other</option>${other.map(id => `<option value="${id}">${coverageLabel(id, selected, labels)}</option>`).join("")}
      </select>`;
  }
  for (const button of root.querySelectorAll("[data-cov]"))
    button.setAttribute("aria-pressed", String(button.dataset.cov === selected));
  const medicare = root.querySelector('[data-cov="medicare"], option[value="medicare"]');
  const label = coverageLabel("medicare", selected, labels);
  if (medicare.textContent !== label) medicare.textContent = label;
  const menu = root.querySelector("select");
  menu.value = other.includes(selected) ? selected : "";
  menu.classList.toggle("chosen", !!menu.value);
  menu.title = labels[menu.value] || "Other coverage";
}
