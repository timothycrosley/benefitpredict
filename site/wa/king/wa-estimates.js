import { workplaceDesign } from "./ratecommons.js?v=4b54ef9557";
import { claim, newYear } from "./engine.js?v=67b0bff1ad";

const cents = (x) => Math.round(x * 100) / 100;
export function workplaceYear(basket, benefits, progress, paid, lookup) {
  const design = workplaceDesign(benefits);
  const balance =
    design &&
    newYear(design, { paid: Number(progress?.paid) || 0, met: progress?.met === "" ? null : progress?.met });
  const missing = ["payroll premiums"];
  const lines = [];
  let total = paid;
  for (const { item, qty } of basket) {
    const code = item.codes?.length === 1 && /^[A-Z0-9]{5}$/.test(item.codes[0]) ? item.codes[0] : null;
    const rate = code && lookup(code);
    let owe = null;
    const reason = !code ? "Needs a complete rate" : !rate ? "View estimate" : !design ? "Add plan benefits" : null;
    if (!reason && Number.isFinite(rate.median) && rate.median > 0) {
      owe = 0;
      for (let i = 0; i < qty; i++) owe += claim(design, balance, "service", rate.median).owe;
      owe = cents(owe);
      total += owe;
    }
    if (owe == null || item.facility) missing.push(item.name);
    lines.push({ item, qty, owe, reason, component: !!item.facility });
  }
  total = cents(total);
  return { lines, missing, partial: [], total, low: total, high: total };
}
