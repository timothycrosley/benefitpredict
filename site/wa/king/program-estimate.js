import { money, esc } from "../../medicare.js?v=82d0c44bb3";
export const budgetText = (year) =>
  year.high > year.low ? money(year.low) + "–" + money(year.high) : money(year.total);
export function showCashPrice(root, q) {
  root.querySelector("[data-cost-label]").textContent = q.component
    ? "Cash estimate · hospital charges only"
    : q.estimated
      ? "Estimated cash price"
      : "Cash price";
  root.querySelector("[data-cost]").textContent = q.total != null ? money(q.total) : q.range || q.prompt;
}
export function quoteText(q) {
  if (q.cash) {
    const price = q.total != null ? money(q.total) : q.range;
    return price
      ? price + (q.component ? " facility only" : q.estimated ? " estimated" : "") + " · cash"
      : q.prompt;
  }
  if (q.total != null) return money(q.total) + (q.component ? " clinician" : "");
  if (q.excluded) return "Not covered";
  if (q.range) return q.range;
  if (q.prompt) return q.prompt;
  return q.label;
}
export function yearSummary(year) {
  const incomplete = year.missing.length || year.partial.length;
  const rows = year.lines
    .map(
      (
        q,
      ) => `<tr><th><button type="button" class="link" data-price-item="${esc(q.id)}">${esc(q.name)} × ${q.count}</button>
    <small>${esc(q.label)}</small></th>
    <td>${esc(quoteText(q))}</td></tr>`,
    )
    .join("");
  return `<h2>Estimated 2027 cost</h2>
    <table class="lines program-year"><tbody>
      <tr><th>Plan premiums and fees</th><td>${money(year.premiums)}</td></tr>
      <tr><th>Already paid</th><td>${money(year.paid)}</td></tr>
      ${rows}
      ${year.extra ? `<tr><th>Part A hospital and skilled nursing</th><td>${money(year.extra)}</td></tr>` : ""}
      <tr class="total"><th>${incomplete ? "Partial estimate" : "Estimated total"}</th><td>${incomplete && !year.high ? "Incomplete" : budgetText(year)}</td></tr>
    </tbody></table>
    ${year.missing.length ? `<p class="small">Needs confirmation · ${esc(year.missing.join(", "))}. Missing amounts are excluded from the subtotal.</p>` : ""}
    ${year.partial.length ? `<p class="small">Only part of the bill or a conditional scenario is priced for ${esc(year.partial.join(", "))}.</p>` : ""}
    <p class="small">Includes recorded payments and remaining care using the balances you entered. Assumes covered services and any required approvals. Count family fees once.</p>`;
}
