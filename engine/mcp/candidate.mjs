// Opt-in Node adapter. No Worker imports, fetches, logging or persisted household state.
import { createEngine, fromNational, fromWashington, localPlans } from "../js/index.mjs";
import { cents } from "../js/markets.mjs";
import { PIN } from "../../site/app/releases.js";

const wasm = new URL("../../build/engine-wasm/package/benefitpredict.wasm", import.meta.url);
const error = (code, message) => ({ error: { code, message } });

async function load(store, county, args) {
  const { state, year, zip } = args;
  const location = { county: county.fips, year, zip };
  if (state === "WA") {
    const [book, { services }, meta] = await Promise.all([
      store.wa.countyPlans(county.slug),
      store.wa.countyServices(county.slug),
      args.carrier ? store.wa.countyMeta(county.slug) : null,
    ]);
    const market = fromWashington({ county: county.fips, book, services, revision: store.wa.siteVersion });
    return {
      market: localPlans(market, location),
      carriers: new Map(meta?.carriers?.map((c) => [c.id, c.full || c.name])),
    };
  }
  const release = store.release(state);
  const book = await release.catalog();
  if (book.state !== state) throw Error("Unexpected catalog");
  // The tools compare plans, without inferring a practice or network price.
  return { market: localPlans(fromNational({ book, revision: PIN }), location) };
}

function events(args) {
  return (args.care || args.items || []).map((item) => {
    const service = item.benefit_row || item.id;
    const code = /^[0-9A-Z]{5}$/.test(item.id) ? item.id : undefined;
    return {
      service,
      member: item.person ?? 0,
      count: item.qty ?? 1,
      code,
      allowed_cents: item.allowed == null ? undefined : cents(item.allowed),
      provenance: item.allowed == null ? undefined : { source: "explicit_allowed" },
    };
  });
}

function household(args) {
  return {
    ages: args.ages || [args.age ?? 40],
    months: args.months,
    size: args.household_size,
    zip_code: args.zip,
    income_cents: args.income == null ? undefined : cents(args.income),
    no_federal: args.no_federal,
    employer: args.employer_offer,
    medicare_clear: args.medicare_clear,
    pregnancies: args.pregnant_age == null ? [] : [{ age: args.pregnant_age, ended: !!args.pregnancy_ended }],
    prior: args.items ? [{
      // Match the WA calculator's opening ledger when only the deductible is known.
      paid_cents: args.state === "WA"
        ? Math.max(cents(args.paid_so_far ?? 0), cents(args.deductible_met ?? 0))
        : cents(args.paid_so_far ?? 0),
      deductible_cents: cents(args.deductible_met ?? 0),
    }] : undefined,
  };
}

function display(quotes, carriers, args) {
  const needle = args.carrier?.toLowerCase();
  return quotes.filter((q) =>
    (!args.metal || args.metal === q.metal) &&
    (!needle || [q.carrier, carriers?.get(q.carrier)].some((v) => v?.toLowerCase().includes(needle)))
  ).slice(0, args.limit || 10);
}

export async function createCandidate(store) {
  if (!store.offlineOnly) throw Error("Candidate comparisons require offline mode");
  const engine = await createEngine(wasm);
  return async function compare(tool, county, args) {
    if (
      args.video || args.hospital || args.allow_substitutions || args.csr ||
      (args.setting && args.setting !== "office") || (args.level && args.level !== "mid") ||
      (args.pregnancy_ended && args.pregnant_age == null) ||
      (args.care || args.items || []).some((i) => i.units != null || i.id.startsWith("rx:"))
    ) return error("unsupported_options", "Candidate cannot represent all requested options");
    if (args.paid_so_far > 0 && args.deductible_met == null)
      return error("missing_balance", "Supply deductible_met with prior spending");
    if (args.state !== "WA" && (args.paid_so_far > 0 || args.deductible_met > 0) &&
        args.items?.some(i => /^(rx|.* drugs$)/i.test(i.benefit_row || i.id)))
      return error("unsupported_options", "Separate medical and pharmacy balances are required for this comparison");
    try {
      const { market, carriers } = await load(store, county, args);
      const input = { ...market, household: household(args), care: events(args), plan_id: args.plan_id };
      const operation = tool === "rank_plans" ? "rank_plans" : "estimate";
      const response = engine.execute({ schema_version: 1, operation, input });
      if (!response.error && operation === "rank_plans")
        response.result = display(response.result, carriers, args);
      return response;
    } catch (cause) {
      // Keep the existing tool response intact. Never turn a failure into a price.
      return error(cause.code === "invalid_input" ? "invalid_input" : "candidate_failure",
        "Unable to calculate the candidate comparison with these inputs and offline data");
    }
  };
}
