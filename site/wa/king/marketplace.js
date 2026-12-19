// The reporting unit is shared across products. An issuer-only link must never
// turn into a plan rating, even when CMS lists just one unit for that issuer.
const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const link = (url, text) => /^https:\/\//.test(url)
  ? `<a href="${esc(url)}" rel="noopener noreferrer" target="_blank">${text} ↗</a>` : text;
const stars = n => Number.isInteger(n) && n > 0 && n <= 5 ? n + "/5" : "Unrated";
const money = n => "$" + n.toLocaleString("en-US");
const surveyNames = {
  quick: "Getting care quickly", needed: "Getting needed care", specialist: "Getting specialist care",
  service: "Customer service", drugCost: "Getting drug cost information",
};

function quality(data, plan, year) {
  const match = data?.plans?.[year]?.[plan?.id];
  const unit = data?.units?.[year]?.[match?.unit];
  return { match, unit };
}

export function qualitySummary(data, plan, year) {
  const { match, unit } = quality(data, plan, year);
  if (!unit) return data ? "No matching CMS rating" : "CMS ratings could not load";
  return `${match.type ? "Shared " + match.type + " rating" : "Issuer only"} · ${stars(unit.ratings[0])}`;
}

export function memberSurveySummary(data, plan, year) {
  const { match, unit } = quality(data, plan, year);
  if (!match?.type || !unit?.survey?.scores) return null;
  const entries = Object.entries(surveyNames)
    .map(([k, label]) => [label, unit.survey.scores[k]])
    .filter(([, v]) => Number.isFinite(v));
  if (!entries.length) return null;
  const avg = entries.reduce((s, [, v]) => s + v, 0) / entries.length;
  const star = Number.isInteger(unit.ratings?.[0]) && unit.ratings[0] > 0 && unit.ratings[0] <= 5 ? unit.ratings[0] : null;
  const detail = `${unit.survey.year} CMS member survey (out of 100): ` + entries.map(([l, v]) => `${l} ${v.toFixed(1)}`).join(" · ");
  return { year: unit.survey.year, avg: Math.round(avg), avgExact: avg.toFixed(1), star, detail };
}

export function qualityPanel(data, plan, year) {
  const { match, unit } = quality(data, plan, year);
  const label = esc(qualitySummary(data, plan, year));
  const source = link(data?.sources?.["qrs" + year]?.url, "CMS nationwide ratings (ZIP)");
  const summary = `<summary>Quality &amp; member experience · ${label}</summary>`;
  if (!unit) return `<details>${summary}<p class="small">${data
    ? "We couldn’t match a Washington reporting group for this insurer. A missing rating tells us nothing about the quality of care."
    : "We couldn’t load quality and survey data. Try reloading the page."} ${source}</p></details>`;
  const [overall, medical, experience, administration] = unit.ratings;
  const survey = unit.survey;
  const ratings = [["Overall", overall], ["Medical care", medical], ["Member experience", experience], ["Plan administration", administration]];
  const row = (name, value) => `<tr><th scope="row">${name}</th><td>${value}</td></tr>`;
  return `<details>${summary}
    <p class="small">${match.type
      ? "We matched the issuer, state and " + link(match.source, esc(match.type) + " plan type" + (Number(year) === 2026 ? " (ZIP)" : "")) + "."
      : "<strong>Issuer context only.</strong> We haven’t confirmed that this plan belongs to this reporting group."}
    CMS combines Washington products in group ${esc(match.unit)}. The same results can appear on multiple plans and metal levels.</p>
    <table class="lines"><caption>CMS stars for ${esc(year)} · out of 5</caption><tbody>
      ${ratings.map(([name, rating]) => row(name, stars(rating))).join("")}</tbody></table>
    ${ratings.includes(null) ? '<p class="hint">Unrated means CMS had insufficient data.</p>' : ""}
    ${survey ? `<table class="lines"><caption>${survey.year} member survey · out of 100</caption><tbody>
      ${Object.entries(surveyNames).map(([key, name]) => row(name,
        Number.isFinite(survey.scores[key]) ? survey.scores[key].toFixed(1) : "Unavailable")).join("")}</tbody></table>
      <p class="small">${survey.completed} completed surveys for this group · ${survey.response.toFixed(1)}% response rate. Fewer members may have answered a particular question. Higher scores mean better experiences. CMS adjusts scores for differences among respondents. They are scores out of 100, not approval percentages. Small differences may be due to chance.</p>` : ""}
    <p class="small">${source} · ${link(data.sources["survey" + year]?.url, "CMS enrollee survey (ZIP)")}</p>
  </details>`;
}

const csrSuffix = { "73": "04", "87": "05", "94": "06" };
const cases = { baby: "Having a baby", diabetes: "Managing type 2 diabetes", fracture: "Simple fracture" };

export function coverageExamples(data, plan, year, csr = "") {
  if (Number(year) !== 2026 || !plan?.id) return "";
  const suffix = plan.metal === "Silver" && csr ? csrSuffix[csr] : "01";
  const key = plan.id + "-" + suffix;
  const record = data?.examples?.[key];
  if (!record) return "";
  const name = suffix === "01" ? "base plan" : "Silver " + esc(csr);
  return `<details><summary>2026 coverage examples · ${name}</summary>
    <p class="small">These are standardized examples for one person on ${esc(key)}. Each starts fresh and leaves premiums out. The care and prices are fixed for comparison, so your estimate may be different.</p>
    ${Object.entries(cases).map(([id, title]) => {
      const [ded, copay, coins, excluded] = record.cases[id];
      const covered = ded + copay + coins;
      const excess = covered - record.limits.oop[0];
      return `<p class="small"><b>${title} · ${money(covered + excluded)}</b><br>
        ${money(ded)} deductible · ${money(copay)} copays · ${money(coins)} coinsurance · ${money(excluded)} excluded expenses</p>
        ${excess > 0 ? `<p class="note">The filed covered amounts add up to ${money(excess)} above the published ${money(record.limits.oop[0])} limit, before excluded expenses. Check the insurer’s summary before relying on this example.</p>` : ""}`;
    }).join("")}
    <p class="small">Reported limits include ${record.visits.pt} combined outpatient rehab visits and ${record.visits.chiro} chiropractic visits a year. Ask about exceptions and referrals.</p>
    <p class="small">${link(data.sources.wa2026.url, "CMS Washington 2026 filing (ZIP)")} · ${link("https://www.cms.gov/marketplace/resources/data/state-based-public-use-files", "About the files")}</p></details>`;
}
