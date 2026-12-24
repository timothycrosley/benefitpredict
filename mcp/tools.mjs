import { workplaceLookup } from "./workplace.mjs";
// The canonical registry is shared by every market, both transports and
// the original WA entry point. Only the evidence adapters know the file formats.
import { guessBenefitRow, searchIndex } from "../site/wa/king/code-lookup.js";
import { contracts, legacyNames } from "./contracts.mjs";
import { marketYears, STATES } from "./data.mjs";
import { validateArgs } from "./validation.mjs";
import { serviceBook } from "./service-book.mjs";
import { catalogMarket } from "./catalog.mjs";
import { lookup, clinicPrices, hospitalPrices } from "./prices.mjs";

async function listCounties(store, { state, zip }) {
  const all = await store.counties(state);
  const cities = zip && state === "WA" ? await store.wa.zipCities().catch(() => null) : null;
  const primary = zip && state === "WA" ? (await store.wa.zipCounties())[zip] : null;
  const names = new Set([primary, ...Object.values(cities?.[zip] || {})]);
  const counties = all
    .filter((c) => !zip || names.has(c.name) || c.zips.includes(zip))
    .map(({ name, slug, fips }) => ({ county: name, slug, fips }));
  return {
    state,
    zip,
    found: !!counties.length,
    count: counties.length,
    counties,
    years: marketYears(state),
    cities: cities?.[zip],
    primary_county: primary || (counties.length === 1 ? counties[0].county : null),
    note: zip ? "ZIP areas are approximate. Confirm the county and plan service area." : undefined,
  };
}

function selectPlans(result, args, rank) {
  const matches = (rank ? result.top_plans : result.plans).filter(
    (p) =>
      (!args.carrier ||
        [p.carrier, p.carrier_id].some((v) => v?.toLowerCase().includes(args.carrier.toLowerCase()))) &&
      (!args.metal || args.metal === p.metal) &&
      (!args.cascade_only || p.cascade_standard) &&
      (args.include_off_exchange !== false || !p.off_exchange),
  );
  const field = rank ? "total_estimated_yearly_cost" : "monthly_net_premium";
  matches.sort((a, b) => (a[field] ?? Infinity) - (b[field] ?? Infinity));
  if (rank)
    return {
      ...result,
      total_plans_ranked: matches.length,
      top_plans: matches.slice(0, args.limit || 10).map((p, i) => ({ ...p, rank: i + 1 })),
    };
  return { ...result, total_matching: matches.length, plans: matches.slice(0, args.limit || 25) };
}

async function search(market, args) {
  const result = await market.services(args);
  if (args.include_drugs === false) result.drugs = [];
  const billing_codes = [];
  let code_index;
  if (args.include_codes_index !== false) {
    try {
      const idx = await market.codeIndex();
      billing_codes.push(
        ...searchIndex(idx, args.query, { limit: args.limit || 12 }).map((m) => ({
          code: m.code,
          benefitpredict_group: m.name,
          suggested_benefit_row: guessBenefitRow(m.code),
        })),
      );
      code_index = { available: true, count: Object.keys(idx.codes).length };
    } catch {
      code_index = { available: false, note: "Price index could not be loaded or verified." };
    }
  }
  return { ...result, query: args.query, billing_codes, code_index };
}

const handlers = {
  check_financial_help: (market, args) => market.aid(args),
  list_plans: async (market, args) => selectPlans(await market.offers(args), args, false),
  rank_plans: async (market, args) => selectPlans(await market.simulation(args), args, true),
  get_plan_details: (market, args) => market.details(args),
  check_drug_coverage: (market, args) => market.formulary(args),
  compare_medicaid: (market, args) => market.medicaid(args),
  search_care_and_drugs: search,
  estimate_care_cost: (market, args) => market.estimate(args),
  lookup_billing_code: lookup,
  find_clinic_prices: clinicPrices,
  compare_hospital_prices: hospitalPrices,
};

function validateHousehold(args) {
  if (args.zip && !/^\d{5}$/.test(args.zip)) throw Error("Use a five-digit ZIP.");
  if (args.ages && args.household_size < args.ages.length)
    throw Error("Household size cannot be smaller than the number of shoppers.");
  let total = 0;
  for (const entry of args.care || args.items || []) {
    if (entry.person >= args.ages?.length) throw Error("care person index is out of range");
    if (/^D\d{4}$/i.test(entry.id.trim())) throw Error("CDT dental codes are excluded.");
    total += entry.qty ?? 1;
  }
  if (total > 1000) throw Error("Total simulated care exceeds maximum allowed (1000).");
}

export function createTools(store, { legacy = false, candidate } = {}) {
  const schemas = contracts(legacy);
  const byName = new Map();
  for (const schema of schemas) {
    byName.set(schema.id, schema);
    if (legacyNames[schema.id]) byName.set(legacyNames[schema.id], schema);
  }
  async function call(name, input = {}) {
    const tool = byName.get(name);
    if (!tool) throw Error("Unknown tool " + name);
    const alias = tool.id !== name;
    const args = { ...input };
    if (!input || typeof input !== "object" || Array.isArray(input))
      throw Error("arguments must be an object.");
    if (legacy || alias) args.state ??= "WA";
    if (typeof args.state === "string") args.state = args.state.trim().toUpperCase();
    if (alias && args.state !== "WA")
      throw Error("Washington alias requires WA. Use " + tool.id + " with state.");
    if (legacy && tool.id === "search_care_and_drugs" && args.state === "WA") args.county ??= "King";
    validateArgs(tool.inputSchema, args);
    validateHousehold(args);
    const state = args.state;
    if (tool.id.startsWith("workplace_")) return workplaceLookup(store.workplace, args);
    if (tool.id === "list_counties") return listCounties(store, args);
    const county = await store.resolve(state, args.county);
    const years = marketYears(state);
    args.year ??= years[0];
    if (!years.includes(args.year))
      throw Error("Plan year not available. Available years: " + years.join(", "));
    if (tool.id === "check_financial_help" && args.year === 2026)
      return {
        state,
        county: county.name,
        fips: county.fips,
        year: args.year,
        historical: true,
        available: false,
        note: "No savings calculation for historical 2026 coverage. Use list_plans for full premiums.",
      };
    if (args.plan_id) args.plan_id = state === "WA" ? args.plan_id.trim().toUpperCase() : args.plan_id.trim();
    const adapter =
      state === "WA" ? serviceBook(store.wa, county, legacy) : catalogMarket(store, county, args);
    const result = await handlers[tool.id](adapter, args);
    if (candidate && (tool.id === "rank_plans" || tool.id === "estimate_care_cost"))
      result.candidate_engine = await candidate(tool.id, county, args);
    const marketplace = tool.id !== "compare_medicaid";
    return {
      state,
      county: county.name,
      fips: county.fips,
      ...(marketplace ? { year: args.year, historical: args.year === 2026 } : {}),
      source: "https://benefitpredict.org/" + state.toLowerCase() + "/" + county.slug + "/",
      ...result,
    };
  }
  const tools = schemas.map(({ id, ...schema }) => ({
    ...schema,
    execute: (input) => call(schema.name, input),
  }));
  return {
    legacy,
    states: STATES,
    tools,
    call,
    listSchemas: () => tools.map(({ execute, ...schema }) => schema),
  };
}
