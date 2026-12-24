// Adapter for Marketplace catalogs, the same releases and rule engines
// used by the county calculator. Catalog premiums use cents, benefits dollars.
import {
  localPlans,
  federal2027,
  applySavings,
  familyRow,
  attachHistorical,
  attachRetail,
  estimateCare,
  povertyGuideline,
  medicaList,
} from "../site/us/compare.mjs";
import { annualTotal } from "../site/app/engine.js";
import { countyCatalog, joinPrices } from "../site/app/releases.js";
import { loadMedicaid, plansFor, authorizationFor, serviceMatches } from "../site/us/medicaid.mjs";
import { familyGuide } from "../site/us/eligibility.mjs";
import { round2 } from "./validation.mjs";
import { careEvidence, runBasket, benefits } from "./catalog-care.mjs";

const dollars = (n) => (Number.isSafeInteger(n) ? n / 100 : null);
const variant = { 73: "04", 87: "05", 94: "06" };
const schedules = new Set(["IL", "KY", "MN", "NM"]);
const retail = new Set(["AL", "FL", "LA", "MT", "NC", "NH", "OH", "OK", "TX", "WY"]);

function tier(ages) {
  const adults = ages.filter((a) => a >= 21).length;
  const children = Math.min(3, ages.length - Math.max(1, adults));
  if (adults > 2) throw Error("This filing supports at most two adults per policy");
  return adults > 1 ? (children ? 4 + children : 1) : children ? 1 + children : 0;
}

function summary({ plan, premium, ded, max, full, discount, group }) {
  return {
    plan_id: plan.id,
    name: plan.name,
    carrier: plan.issuer,
    metal: plan.metal,
    type: plan.type,
    network_name: plan.network,
    monthly_full_premium: dollars(full),
    monthly_net_premium: dollars(premium),
    monthly_discount: dollars(discount),
    deductible: ded,
    oop_max: max,
    family_limits: group,
    pcp_rule: plan.benefits?.["Primary care"],
    specialist_rule: plan.benefits?.Specialist,
    quote_required: premium == null,
    missing_reduction: plan.missingReduction || undefined,
  };
}

async function publicPrograms(county, args) {
  const doc = (await loadMedicaid(county.state))?.default;
  if (!doc) return { available: false, plans: [], note: "No local public program guide is available." };
  const plans = plansFor(doc, county.fips, args.town);
  const records = plans.map((p) => ({
    ...p,
    matching_authorization: Object.fromEntries(
      [...authorizationFor(p)]
        .filter(([k]) => !args.service || serviceMatches(k, args.service))
        .map(([k, v]) => [k, { rule: v.services[k], url: v.url, checked: v.checked }]),
    ),
  }));
  return {
    available: true,
    title: doc.title,
    reviewed: doc.reviewed,
    program_url: doc.url,
    scope: doc.scope,
    guide: doc.guide,
    town_required: !!doc.towns && !args.town,
    plans: records,
    drug_note: args.drug ? "Check the program drug list directly. A handbook is not a formulary." : undefined,
    note: records.length ? undefined : "No local managed-care roster matched. Check the state program.",
  };
}

async function hospitalData(json, county) {
  const hospitals = Object.create(null);
  // Vermont hospital disclosures lack verified Marketplace plan IDs.
  if (county.state === "VT") {
    for (const [issuer, data] of Object.entries(await json("prices/hospitals/VT"))) {
      for (const [service, fees] of Object.entries(data.services)) {
        const code = service.match(/\b(?:[0-9]{5}|[A-CE-Z][0-9]{4})\b/)?.[0];
        if (!code) continue;
        for (const [id, setting, contract, lo, hi] of fees) {
          const h = data.hospitals[id];
          if (h?.county !== county.fips) continue;
          const row = (hospitals[issuer + "-" + id] ??= {
            hospital: h.name,
            sites: [h.address],
            updated: h.updated,
            rows: {},
          });
          (row.rows[code] ??= []).push({
            kind: "unverified commercial contract",
            payer: contract || issuer,
            setting,
            cents: [lo, hi].filter(Number.isFinite),
            url: h.url,
          });
        }
      }
    }
  }
  return {
    hospitals,
    note:
      county.state === "VT"
        ? "Commercial contracts with unverified plan links. Ranges are reported endpoints."
        : "No separately verified hospital price file for this county. Use a specific inpatient code to check plan-linked rates.",
  };
}

export function catalogMarket(store, county, args) {
  const { state, fips } = county;
  if (
    args.allow_substitutions ||
    args.video ||
    args.hospital ||
    (args.setting && args.setting !== "office") ||
    (args.level && args.level !== "mid")
  ) {
    throw Error(
      "This catalog has no automatic substitution, setting or range adjustment. Pass the exact service and confirmed allowed price.",
    );
  }
  if (args.cascade_only) throw Error("Cascade Care is available in Washington only.");
  const { year, zip = "", ages = [args.age ?? 40] } = args;
  const release = store.release(state);
  const size = args.household_size || ages.length;
  let pending;
  async function prepare() {
    const book = await release.catalog();
    const { catalog, key } = countyCatalog(book, state, fips, year);
    const area = catalog.areas || book.counties[fips][1];
    const needsZip = typeof area !== "string" || catalog.plans.some((p) => p.zips);
    if (needsZip && !zip)
      throw Error("A five-digit ZIP is required for rating areas or local plan availability.");
    const plans = structuredClone(catalog.plans);
    const historical =
      year === 2026 && schedules.has(state) ? await store.json("standards/" + state + "2026") : null;
    const pharmacies =
      year === 2027 && retail.has(state) ? await store.json("rx/retail/" + state + "2027") : null;
    for (const p of plans) {
      if (historical) attachHistorical(p, historical, year);
      if (pharmacies) attachRetail(p, pharmacies);
      const list = medicaList(p);
      if (list) p.links = { ...p.links, "Drug list": list };
      if (["Bronze", "Expanded Bronze", "Catastrophic"].includes(p.metal)) p.hsa = true;
    }
    const local = localPlans(plans, area, zip, ages, -1, ["VT", "NY"].includes(state) ? tier(ages) : 0);
    if (!local.length) throw Error("No plans matched. Confirm the county, ZIP and plan year.");
    const allowed =
      year === 2027 && !["CO", "NY", "DC", "OR"].includes(state) && !args.no_federal && !args.employer_offer;
    const aid = allowed && args.income != null ? federal2027(local, state, size, args.income, ages) : null;
    const silver = local
      .filter((r) => r.plan.metal === "Silver" && r.premium != null && Number.isFinite(r.plan.ehb))
      .map((r) => Math.round(r.premium * r.plan.ehb))
      .sort((a, b) => a - b);
    const info = {
      fpl_percent:
        year === 2027 && args.income != null
          ? round2((100 * args.income) / povertyGuideline(state, size))
          : null,
      monthly_federal_tax_credit: dollars(aid?.credit),
      monthly_state_credit: dollars(aid?.stateCredit),
      silver_csr_level: aid?.variant ? Object.keys(variant).find((k) => variant[k] === aid.variant) : null,
      benchmark_silver_monthly_premium: dollars(silver[1]),
      public_program_guidelines: familyGuide(
        state,
        size,
        // The public-program guide compares monthly dollars. Marketplace
        // inputs and the premium calculation above use annual dollars.
        args.income == null ? null : args.income / 12,
        args.pregnant_age != null && !args.pregnancy_ended ? 1 : 0,
      ),
    };
    const note = [
      year === 2026 ? "Historical 2026 catalog." : null,
      args.pregnancy_ended || args.medicare_clear
        ? "No postpartum or Medicare adjustment applied. Confirm Marketplace shoppers."
        : null,
      !aid ? "Full premiums shown. No savings estimate applied." : null,
      "Public program guidelines are screening information only. Monthly income is estimated from annual income divided by 12. Include only Marketplace shoppers in ages.",
    ]
      .filter(Boolean)
      .join(" ");
    const rows = local.map((row) => {
      const change =
        args.csr && row.plan.metal === "Silver" ? { credit: 0, variant: variant[args.csr] } : aid;
      if (
        args.csr &&
        args.plan_id === row.plan.id &&
        (!row.plan.variants?.[variant[args.csr]] || row.plan.metal !== "Silver")
      )
        throw Error("Requested Silver reduction is unavailable for this plan.");
      const adjusted = change ? applySavings(row, change, -1) : row;
      return { ...(ages.length > 1 ? familyRow(adjusted) : adjusted), full: row.premium };
    });
    const selected = args.plan_id ? rows.filter((r) => r.plan.id === args.plan_id) : rows;
    return {
      rows,
      selected,
      key,
      help: { financial_help: info, financial_help_note: note },
      care: careEvidence(
        store.json,
        county,
        selected.map((r) => r.plan),
        year,
      ),
    };
  }

  async function context(allowMissing = false) {
    const data = await (pending ??= prepare());
    if (!allowMissing && !data.selected.length) throw Error("Plan unavailable in this county, ZIP or year.");
    return data;
  }

  return {
    codeIndex: release.index,
    medicaid: () => publicPrograms(county, args),
    hospitalData: () => hospitalData(store.json, county),
    async aid() {
      const { help } = await context();
      return { ...help.financial_help, household_size: size, note: help.financial_help_note };
    },
    async offers() {
      const { rows, help } = await context();
      return { ...help, plans: rows.map(summary) };
    },
    async details() {
      const {
        selected: [row],
        help,
      } = await context();
      const p = row.plan;
      return {
        ...summary(row),
        ...help,
        cost_sharing_rules: p.benefits,
        limits: p.limits,
        links: p.links,
        details: p.details,
        rating: p.rating,
        referral: p.referral,
        hsa: p.hsa,
        deductibles: p.ded,
        out_of_pocket_limits: p.max,
        family: p.family,
        available_variants: Object.keys(p.variants || {}),
      };
    },
    async simulation() {
      const { rows, help, care } = await context();
      const basket = await care.basket(args.care || []);
      const months = args.months || 12;
      const ranked = [];
      for (const row of rows) {
        if (row.premium == null) continue;
        const run = runBasket(row.plan, basket, args);
        if (!run) continue;
        const premium = dollars(row.premium * months);
        ranked.push({
          ...summary(row),
          annual_net_premium: premium,
          estimated_care_oop: run.owe,
          total_estimated_yearly_cost: dollars(annualTotal(row.premium, run.owe, months)),
          worst_case_yearly_cost: row.max == null ? null : round2(premium + row.max),
          care_breakdown: run.lines,
        });
      }
      return {
        ...help,
        months,
        care_basket: args.care || [],
        top_plans: ranked,
        unpriced_plans: rows.length - ranked.length,
        price_note:
          "Missing premiums or unsupported care terms exclude a plan from ranking. Examples can be benchmarks. Verify the actual allowed amount.",
      };
    },
    async estimate() {
      const {
        selected: [row],
        care,
      } = await context();
      const basket = await care.basket(args.items);
      const result = runBasket(row.plan, basket, args);
      return {
        plan: summary(row),
        items: result?.lines || [],
        total_estimated_oop: result?.owe ?? null,
        note: result
          ? "Based on the selected billing units and published plan terms."
          : "The filing does not support an estimate for this basket.",
      };
    },
    async formulary() {
      return (await context()).care.formulary(args);
    },
    async services() {
      return (await context()).care.services(args);
    },
    async units(_, code, index) {
      const { selected, key } = await context(true);
      if (!selected.length) return { reason: "no-plan" };
      const plans = await release.table("plans");
      const accepted = new Map(selected.map((r) => [r.plan.id, r.plan]));
      const networks = new Map();
      for (const p of plans) {
        const offer = accepted.get(p.plan_id);
        if (p.county !== fips || p.year !== year || p.catalog !== key || !offer || !p.network) continue;
        if (args.carrier && !offer.issuer.toLowerCase().includes(args.carrier.toLowerCase())) continue;
        if (!networks.has(p.network)) networks.set(p.network, p);
      }
      if (!networks.size) return { reason: "no-network" };
      const [providers, rows] = await Promise.all([release.table("providers"), release.rows(index, code)]);
      const results = [];
      for (const [network, plan] of networks) {
        const result = joinPrices({
          plans,
          providers,
          rows,
          county: fips,
          planId: plan.plan_id,
          year,
          code,
          catalogKey: key,
        });
        for (const row of result.rows)
          results.push({
            provider: row.name,
            city: row.city,
            network,
            basis: row.basis,
            role: row.role,
            modifier: row.modifier,
            scope: row.scope,
            snapshot: row.snapshot,
            evidence: args.plan_id ? result.evidence : undefined,
            cents: row.prices.map((price) => Math.round(price * 100)),
          });
      }
      const target = args.plan_id ? [...networks.values()][0] : null;
      return { rows: results, network: target?.network, evidence: target?.evidence };
    },
    async share(_, code, amount, key) {
      const {
        selected: [{ plan }],
      } = await context();
      const service = Object.hasOwn(benefits, key) ? benefits[key] : key;
      if (!Object.hasOwn(plan.benefits, service)) return null;
      const run = estimateCare(
        plan,
        [{ service, allowed: amount }],
        args.deductible_met ?? args.paid_so_far ?? 0,
        args.paid_so_far || 0,
      );
      if (!run) return null;
      return {
        plan_id: plan.id,
        plan_name: plan.name,
        benefit_row_used: service,
        median_negotiated_rate: amount,
        estimated_you_owe: run.owe,
        toward_deductible: run.parts[0].deductible,
        estimated_plan_pays: round2(amount - run.owe),
      };
    },
  };
}
