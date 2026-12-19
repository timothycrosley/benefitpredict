/**
 * Washington-only LLM tool suite for BenefitPredict (MCP + JSON Tool API).
 * Covers both plan picking (Marketplace subsidies, Cascade Care, benefits, drugs, Apple Health)
 * and care cost estimation (services, CPT/HCPCS/MS-DRG billing codes, local clinics, hospitals).
 *
 * Uses BenefitPredict's exact browser benefits engine (site/wa/king/engine.js).
 * Publishes CPT code numbers only — never AMA (CPT) or ADA (CDT) descriptor text. Excludes CDT D-codes.
 */

import * as E from "../site/wa/king/engine.js";
import { guessBenefitRow, parseCodeQuery, searchIndex } from "../site/wa/king/code-lookup.js";
import { WA_COUNTIES } from "./wa-data.mjs";

const round2 = (n) => (Number.isFinite(n) ? Math.round((n + Number.EPSILON) * 100) / 100 : null);

function medianOf(nums) {
  if (!nums.length) return null;
  const s = [...nums].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : round2((s[mid - 1] + s[mid]) / 2);
}

function percentile(sorted, p) {
  if (!sorted.length) return null;
  const idx = (sorted.length - 1) * p;
  const lo = Math.floor(idx);
  const hi = Math.ceil(idx);
  if (lo === hi) return sorted[lo];
  return round2(sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo));
}

function pickYearData(plansBook, year) {
  const years = Object.keys(plansBook).filter((k) => /^\d{4}$/.test(k)).sort();
  if (!years.length) throw new Error("No plan years available in county data.");
  const chosen = year ? String(year) : years.at(-1);
  if (!plansBook[chosen]) {
    throw new Error(`Plan year "${chosen}" not available. Available years: ${years.join(", ")}.`);
  }
  return { year: Number(chosen), availableYears: years.map(Number), data: plansBook[chosen] };
}

function parseAges(ages, fallbackAge = 40) {
  if (ages == null) return [fallbackAge];
  if (!Array.isArray(ages) || !ages.length) {
    throw new Error("ages must be a non-empty array of integer ages (0-120).");
  }
  const clean = ages.map((a) => Math.round(Number(a)));
  if (clean.some((a) => !Number.isInteger(a) || a < 0 || a > 120)) {
    throw new Error("Each age in ages must be an integer between 0 and 120.");
  }
  return clean;
}

function carrierNameMap(meta) {
  const map = {};
  for (const c of meta?.carriers || []) {
    map[c.id] = c.full || c.name || c.id;
  }
  return map;
}

function formatRule(rule) {
  if (!rule) return null;
  if ("copay" in rule) {
    return {
      type: "copay",
      copay: rule.copay,
      after_deductible: Boolean(rule.ded),
      summary: rule.ded ? `$${rule.copay} copay after deductible` : `$${rule.copay} copay`,
    };
  }
  if ("coins" in rule) {
    const pct = Math.round(rule.coins * 100);
    return {
      type: "coinsurance",
      coinsurance_percent: pct,
      after_deductible: Boolean(rule.ded),
      summary: rule.ded ? `${pct}% coinsurance after deductible` : `${pct}% coinsurance`,
    };
  }
  return rule;
}

function buildItemMap(servicesData) {
  const map = new Map();
  for (const s of servicesData.services || []) map.set(s.id, s);
  for (const d of servicesData.drugs || []) map.set(d.id, d);
  // Link brand/generic twins the same way the browser app does
  for (const item of map.values()) {
    if (item.twin && map.has(item.twin)) {
      item.twinItem = map.get(item.twin);
    }
  }
  return map;
}

function resolveCareItem(itemMap, servicesData, idOrQuery) {
  if (!idOrQuery) return null;
  const raw = String(idOrQuery).trim();
  if (itemMap.has(raw)) return itemMap.get(raw);
  const lower = raw.toLowerCase();
  for (const item of itemMap.values()) {
    if (item.id.toLowerCase() === lower || item.name.toLowerCase() === lower) return item;
  }
  // Fall back to keyword search
  const words = lower.split(/[^a-z0-9]+/).filter(Boolean);
  if (!words.length) return null;
  const candidates = [...(servicesData.services || []), ...(servicesData.drugs || [])];
  for (const item of candidates) {
    const hay = `${item.id} ${item.name} ${item.words || ""} ${(item.codes || []).join(" ")}`.toLowerCase();
    if (words.every((w) => hay.includes(w))) return item;
  }
  return null;
}

function summarizeHelp(help) {
  return {
    fpl_percent: help.fpl != null ? round2(help.fpl) : null,
    monthly_federal_tax_credit: help.credit || 0,
    monthly_cascade_care_savings: help.stateAid || 0,
    silver_csr_level: help.csr || null,
    apple_health_eligible: Boolean(help.medicaid),
    apple_health_kids_count: help.kids || 0,
    apple_health_pregnant: Boolean(help.pregnant),
    nobody_left_for_marketplace: Boolean(help.nobodyLeft),
    medicare_check_needed: Boolean(help.medicareCheck),
    senior_medicaid_check_needed: Boolean(help.seniorCheck),
    marketplace_ages: help.ages,
  };
}

function summarizePlanBrief(plan, design, ages, help, carriers) {
  const full = E.fullPremium(plan, ages);
  const net = E.netPremium(plan, ages, help);
  const credit = plan.metal === "Catastrophic" || plan.offExchange ? 0 : round2(Math.min(full, help.credit || 0));
  const stateAid = round2(Math.max(0, full - credit - net));
  return {
    plan_id: plan.id,
    name: plan.name,
    carrier_id: plan.carrier,
    carrier: carriers[plan.carrier] || plan.carrier,
    metal: plan.metal,
    cascade_standard: Boolean(plan.standard),
    off_exchange: Boolean(plan.offExchange),
    monthly_full_premium: full,
    monthly_net_premium: net,
    monthly_federal_credit: credit,
    monthly_cascade_savings: stateAid,
    deductible: design?.deductible ?? null,
    rx_deductible: design?.rx_deductible || 0,
    oop_max: design?.oop_max ?? null,
    pcp_rule: formatRule(design?.rules?.pcp)?.summary || null,
    specialist_rule: formatRule(design?.rules?.specialist)?.summary || null,
    er_rule: formatRule(design?.rules?.er)?.summary || null,
    rx_generic_rule: formatRule(design?.rules?.rx1)?.summary || null,
    virtual_care: plan.virtual || null,
  };
}

export function createWaTools(store) {
  const tools = [
    // 1. list_wa_counties
    {
      name: "list_wa_counties",
      description:
        "List all 39 Washington State counties supported by BenefitPredict, or resolve a Washington ZIP code to its county and cities. Start here if the user gives a ZIP code or city instead of a county.",
      inputSchema: {
        type: "object",
        properties: {
          zip: {
            type: "string",
            description: "Optional 5-digit Washington ZIP code (e.g. '98101' or '99201') to map to its county.",
          },
        },
        additionalProperties: false,
      },
      async execute(args = {}) {
        if (args.zip) {
          const cleanZip = String(args.zip).trim().slice(0, 5);
          if (!/^\d{5}$/.test(cleanZip)) {
            throw new Error("zip must be a 5-digit ZIP code.");
          }
          const [zipCounties, zipCities] = await Promise.all([
            store.zipCounties(),
            store.zipCities().catch(() => ({})),
          ]);
          const primaryCounty = zipCounties[cleanZip] || null;
          const cityMap = zipCities[cleanZip] || null;
          const counties = new Set();
          if (primaryCounty) counties.add(primaryCounty);
          if (cityMap) {
            for (const c of Object.values(cityMap)) counties.add(c);
          }
          if (!counties.size) {
            return {
              zip: cleanZip,
              found: false,
              note: "ZIP code not found in Washington State mapping.",
            };
          }
          return {
            zip: cleanZip,
            found: true,
            primary_county: primaryCounty,
            counties: [...counties].map((name) => ({
              county: name,
              slug: name.toLowerCase().replaceAll(" ", "-"),
            })),
            cities: cityMap || undefined,
          };
        }

        return {
          state: "WA",
          count: WA_COUNTIES.length,
          counties: WA_COUNTIES.map((name) => ({
            county: name,
            slug: name.toLowerCase().replaceAll(" ", "-"),
          })),
        };
      },
    },

    // 2. check_financial_help
    {
      name: "check_financial_help",
      description:
        "Calculate estimated Washington Marketplace financial help for a household in a WA county: Federal Poverty Level (FPL) %, benchmark Silver plan premium, monthly federal APTC tax credit, Silver Cost-Sharing Reduction (CSR 73/87/94), Cascade Care Savings, and Apple Health (Medicaid / Kids / Pregnancy) eligibility notes.",
      inputSchema: {
        type: "object",
        required: ["county", "ages", "income"],
        properties: {
          county: { type: "string", description: "Washington county name (e.g. 'King', 'Pierce', 'Spokane')." },
          ages: {
            type: "array",
            items: { type: "integer", minimum: 0, maximum: 120 },
            description: "Ages of people shopping for coverage (e.g. [35] or [40, 38, 8]).",
          },
          income: { type: "number", minimum: 0, description: "Expected annual household MAGI in USD." },
          household_size: {
            type: "integer",
            minimum: 1,
            maximum: 12,
            description: "Total people on the tax return (defaults to ages.length).",
          },
          year: { type: "integer", enum: [2026, 2027], description: "Plan year (default 2027)." },
          employer_offer: {
            type: "boolean",
            description: "True if everyone shopping has an affordable employer plan offer.",
          },
          no_federal: {
            type: "boolean",
            description: "True if household cannot receive federal tax credits (state Cascade Care Savings may still apply).",
          },
          pregnant_age: {
            type: "integer",
            description: "Optional age of an adult who is pregnant or gave birth in the last 12 months.",
          },
          pregnancy_ended: {
            type: "boolean",
            description: "True if the baby is already born and counted in household_size.",
          },
          medicare_clear: {
            type: "boolean",
            description: "Set true if someone is 65+ and confirmed NOT eligible for Medicare Part A.",
          },
        },
        additionalProperties: false,
      },
      async execute(args) {
        const county = store.resolveCounty(args.county);
        const ages = parseAges(args.ages);
        const plansBook = await store.countyPlans(county.slug);
        const { year, data } = pickYearData(plansBook, args.year);
        const household = {
          ages,
          income: Number(args.income),
          size: args.household_size || ages.length,
          employer: Boolean(args.employer_offer),
          noFederal: Boolean(args.no_federal),
          pregnantAge: args.pregnant_age != null ? Number(args.pregnant_age) : null,
          pregnancyEnded: Boolean(args.pregnancy_ended),
          medicareClear: Boolean(args.medicare_clear),
        };
        const help = E.financialHelp(data.plans, household);
        const silver = data.plans
          .filter((p) => p.metal === "Silver" && !p.offExchange)
          .map((p) => E.fullPremium(p, help.ages))
          .sort((a, b) => a - b);
        const benchmark = silver.length ? silver[Math.min(1, silver.length - 1)] : null;
        return {
          county: county.name,
          year,
          household_size: Math.max(household.size, ages.length),
          income: household.income,
          benchmark_silver_monthly_premium: benchmark,
          ...summarizeHelp(help),
          disclaimer:
            "Estimates only. Confirm eligibility and savings with Washington Healthplanfinder (wahealthplanfinder.org).",
        };
      },
    },

    // 3. list_wa_plans
    {
      name: "list_wa_plans",
      description:
        "List Washington health plans available in a county for 2027 (or 2026) with monthly premiums (full and net after estimated tax credits & Cascade Care Savings), deductibles, OOP max, and key copays/coinsurance.",
      inputSchema: {
        type: "object",
        required: ["county"],
        properties: {
          county: { type: "string", description: "Washington county name (e.g. 'King', 'Clark')." },
          year: { type: "integer", enum: [2026, 2027], description: "Plan year (default 2027)." },
          ages: {
            type: "array",
            items: { type: "integer", minimum: 0, maximum: 120 },
            description: "Ages of people shopping (default [40]).",
          },
          income: { type: "number", minimum: 0, description: "Optional annual household MAGI in USD for subsidy calculation." },
          household_size: { type: "integer", minimum: 1, maximum: 12, description: "Tax household size (defaults to ages.length)." },
          metal: {
            type: "string",
            enum: ["Bronze", "Silver", "Gold", "Catastrophic"],
            description: "Optional metal tier filter.",
          },
          carrier: { type: "string", description: "Optional insurer/carrier filter (e.g. 'kaiser', 'premera', 'molina', 'ambetter')." },
          cascade_only: { type: "boolean", description: "If true, only return Washington Cascade Care standard plans." },
          include_off_exchange: { type: "boolean", description: "Include off-exchange plans (default true)." },
          limit: { type: "integer", minimum: 1, maximum: 100, description: "Maximum plans to return (default 25)." },
        },
        additionalProperties: false,
      },
      async execute(args) {
        const county = store.resolveCounty(args.county);
        const ages = parseAges(args.ages, 40);
        const [plansBook, meta] = await Promise.all([
          store.countyPlans(county.slug),
          store.countyMeta(county.slug).catch(() => ({})),
        ]);
        const { year, data } = pickYearData(plansBook, args.year);
        const carriers = carrierNameMap(meta);
        const help = E.financialHelp(data.plans, {
          ages,
          income: args.income != null ? Number(args.income) : null,
          size: args.household_size || ages.length,
        });

        let plans = data.plans.filter((p) => E.canBuy(p, help.ages));
        if (args.metal) plans = plans.filter((p) => p.metal.toLowerCase() === args.metal.toLowerCase());
        if (args.carrier) {
          const q = args.carrier.toLowerCase();
          plans = plans.filter(
            (p) =>
              p.carrier.toLowerCase().includes(q) ||
              (carriers[p.carrier] || "").toLowerCase().includes(q),
          );
        }
        if (args.cascade_only) plans = plans.filter((p) => p.standard);
        if (args.include_off_exchange === false) plans = plans.filter((p) => !p.offExchange);

        const rows = plans
          .map((p) => summarizePlanBrief(p, E.designFor(p, data.designs, help.csr), help.ages, help, carriers))
          .sort((a, b) => a.monthly_net_premium - b.monthly_net_premium || a.deductible - b.deductible);

        const limit = Math.min(100, Math.max(1, Number(args.limit) || 25));
        return {
          county: county.name,
          year,
          total_matching: rows.length,
          financial_help: summarizeHelp(help),
          plans: rows.slice(0, limit),
          disclaimer:
            "Estimates only. Verify plans, networks, and premiums at wahealthplanfinder.org.",
        };
      },
    },

    // 4. rank_wa_plans
    {
      name: "rank_wa_plans",
      description:
        "Rank Washington health plans in a county by total estimated yearly cost (net premiums + out-of-pocket medical & prescription costs) for a household and expected annual care basket. Use search_care_and_drugs first to find service/drug IDs if needed.",
      inputSchema: {
        type: "object",
        required: ["county", "ages"],
        properties: {
          county: { type: "string", description: "Washington county name (e.g. 'King', 'Snohomish')." },
          ages: {
            type: "array",
            items: { type: "integer", minimum: 0, maximum: 120 },
            description: "Ages of people shopping for coverage (e.g. [35] or [42, 40, 10]).",
          },
          income: { type: "number", minimum: 0, description: "Optional annual household MAGI in USD." },
          household_size: { type: "integer", minimum: 1, maximum: 12, description: "Tax household size (defaults to ages.length)." },
          year: { type: "integer", enum: [2026, 2027], description: "Plan year (default 2027)." },
          months: { type: "integer", minimum: 1, maximum: 12, description: "Months of coverage remaining in the year (default 12)." },
          care: {
            type: "array",
            description:
              "Expected care items during coverage. Each entry has an `id` (service or drug ID from search_care_and_drugs, e.g. 'pcp', 'therapy', 'mri_knee', 'rx_generic') and `qty` (count per year, default 1).",
            items: {
              type: "object",
              required: ["id"],
              properties: {
                id: { type: "string", description: "Service or drug ID (or exact name)." },
                qty: { type: "integer", minimum: 1, maximum: 365, description: "Number of visits or 30-day fills (default 1)." },
                person: { type: "integer", minimum: 0, description: "0-based index into ages array (default 0)." },
              },
              additionalProperties: false,
            },
          },
          video: { type: "boolean", description: "True if willing to use video visits when cheaper (default false)." },
          hospital: { type: "boolean", description: "True to model hospital outpatient facility fees where applicable (default false)." },
          employer_offer: { type: "boolean", description: "True if everyone shopping has an affordable job-based offer." },
          no_federal: { type: "boolean", description: "True if unable to get federal tax credits." },
          pregnant_age: { type: "integer", description: "Optional age of pregnant/postpartum adult." },
          metal: {
            type: "string",
            enum: ["Bronze", "Silver", "Gold", "Catastrophic"],
            description: "Optional metal tier filter.",
          },
          carrier: { type: "string", description: "Optional carrier filter." },
          limit: { type: "integer", minimum: 1, maximum: 30, description: "Number of top ranked plans to return (default 10)." },
        },
        additionalProperties: false,
      },
      async execute(args) {
        const county = store.resolveCounty(args.county);
        const ages = parseAges(args.ages);
        const [plansBook, servicesData, meta] = await Promise.all([
          store.countyPlans(county.slug),
          store.countyServices(county.slug),
          store.countyMeta(county.slug).catch(() => ({})),
        ]);
        const { year, data } = pickYearData(plansBook, args.year);
        const carriers = carrierNameMap(meta);
        const itemMap = buildItemMap(servicesData);

        const resolvedCare = [];
        const unresolved = [];
        for (const entry of args.care || []) {
          const item = resolveCareItem(itemMap, servicesData, entry.id);
          if (!item) {
            unresolved.push(entry.id);
            continue;
          }
          resolvedCare.push({
            item,
            qty: Math.max(1, Math.round(Number(entry.qty) || 1)),
            person: Math.max(0, Math.round(Number(entry.person) || 0)),
          });
        }

        const household = {
          ages,
          income: args.income != null ? Number(args.income) : null,
          size: args.household_size || ages.length,
          employer: Boolean(args.employer_offer),
          noFederal: Boolean(args.no_federal),
          pregnantAge: args.pregnant_age != null ? Number(args.pregnant_age) : null,
        };

        const ranked = E.rankPlans(data, resolvedCare, household, {
          fees: servicesData.facility || {},
          months: args.months || 12,
          video: Boolean(args.video),
          hospital: Boolean(args.hospital),
        });

        let rows = ranked.rows;
        if (args.metal) {
          rows = rows.filter((r) => r.plan.metal.toLowerCase() === args.metal.toLowerCase());
        }
        if (args.carrier) {
          const q = args.carrier.toLowerCase();
          rows = rows.filter(
            (r) =>
              r.plan.carrier.toLowerCase().includes(q) ||
              (carriers[r.plan.carrier] || "").toLowerCase().includes(q),
          );
        }

        const limit = Math.min(30, Math.max(1, Number(args.limit) || 10));
        return {
          county: county.name,
          year,
          months: Math.min(12, Math.max(1, Math.round(args.months || 12))),
          financial_help: summarizeHelp(ranked.help),
          care_basket: resolvedCare.map((c) => ({ id: c.item.id, name: c.item.name, qty: c.qty, person: c.person })),
          unresolved_care_ids: unresolved.length ? unresolved : undefined,
          total_plans_ranked: rows.length,
          top_plans: rows.slice(0, limit).map((r, idx) => ({
            rank: idx + 1,
            plan_id: r.plan.id,
            name: r.plan.name,
            carrier: carriers[r.plan.carrier] || r.plan.carrier,
            carrier_id: r.plan.carrier,
            metal: r.plan.metal,
            cascade_standard: Boolean(r.plan.standard),
            off_exchange: Boolean(r.plan.offExchange),
            monthly_net_premium: r.monthly,
            monthly_full_premium: r.savings.full,
            annual_net_premium: r.premium,
            estimated_care_oop: r.care,
            total_estimated_yearly_cost: r.total,
            best_case_yearly_cost: r.best,
            high_price_yearly_cost: r.high,
            worst_case_yearly_cost: r.worst,
            deductible: r.design.deductible,
            oop_max: r.design.oop_max,
            uncovered_care_cost: r.run.uncovered,
            video_savings: r.videoSaves,
            prior_auth_drugs: E.preapprovals(r).map((d) => d.name),
            care_breakdown: r.run.lines.map((l) => ({
              id: l.item.id,
              name: l.item.name,
              qty: l.qty,
              estimated_oop: l.owe,
              estimated_allowed: l.allowed,
              uncovered: Boolean(l.item.uncovered),
              substituted_from: l.item.insteadOf?.name || undefined,
            })),
          })),
          disclaimer:
            "Estimates only, based on published insurer negotiated rates and filed benefit designs. Verify plan details at wahealthplanfinder.org.",
        };
      },
    },

    // 5. get_plan_details
    {
      name: "get_plan_details",
      description:
        "Get complete benefit rules for a specific Washington plan ID in a county: deductibles, OOP max, family limits, every cost-sharing rule (PCP, specialist, ER, urgent care, imaging, lab, mental health, PT, surgery, inpatient, Rx tiers 1-4), virtual care offers, CMS star ratings, member survey scores, and 2026 coverage examples.",
      inputSchema: {
        type: "object",
        required: ["county", "plan_id"],
        properties: {
          county: { type: "string", description: "Washington county name (e.g. 'King')." },
          plan_id: { type: "string", description: "14-character WA HIOS plan ID (e.g. '12435WA0010001')." },
          year: { type: "integer", enum: [2026, 2027], description: "Plan year (default 2027)." },
          csr: {
            type: "string",
            enum: ["73", "87", "94"],
            description: "Optional Silver Cost-Sharing Reduction tier to view reduced deductibles/copays.",
          },
          ages: {
            type: "array",
            items: { type: "integer", minimum: 0, maximum: 120 },
            description: "Optional household ages to compute monthly premium.",
          },
        },
        additionalProperties: false,
      },
      async execute(args) {
        const county = store.resolveCounty(args.county);
        const [plansBook, meta, marketplace] = await Promise.all([
          store.countyPlans(county.slug),
          store.countyMeta(county.slug).catch(() => ({})),
          store.countyMarketplace(county.slug).catch(() => null),
        ]);
        const { year, data } = pickYearData(plansBook, args.year);
        const plan = data.plans.find((p) => p.id.toUpperCase() === String(args.plan_id).trim().toUpperCase());
        if (!plan) {
          throw new Error(`Plan "${args.plan_id}" not found in ${county.name} County for ${year}.`);
        }
        const carriers = carrierNameMap(meta);
        const design = E.designFor(plan, data.designs, args.csr || null);
        const rules = {};
        for (const [k, v] of Object.entries(design.rules || {})) {
          rules[k] = formatRule(v);
        }

        // CMS quality & survey from marketplace.json
        let cmsQuality = null;
        const match = marketplace?.plans?.[String(year)]?.[plan.id];
        const unit = marketplace?.units?.[String(year)]?.[match?.unit];
        if (unit) {
          cmsQuality = {
            reporting_unit: match.unit,
            plan_type_matched: match.type || null,
            stars: {
              overall: unit.ratings?.[0] ?? null,
              medical_care: unit.ratings?.[1] ?? null,
              member_experience: unit.ratings?.[2] ?? null,
              plan_administration: unit.ratings?.[3] ?? null,
            },
            survey: unit.survey || null,
          };
        }

        const ages = args.ages ? parseAges(args.ages) : null;
        return {
          county: county.name,
          year,
          plan_id: plan.id,
          name: plan.name,
          carrier_id: plan.carrier,
          carrier: carriers[plan.carrier] || plan.carrier,
          metal: plan.metal,
          cascade_standard: Boolean(plan.standard),
          off_exchange: Boolean(plan.offExchange),
          csr_applied: args.csr || null,
          monthly_full_premium: ages ? E.fullPremium(plan, ages) : undefined,
          deductible: design.deductible,
          rx_deductible: design.rx_deductible || 0,
          oop_max: design.oop_max,
          family_limits: E.familyLimits(design, 2),
          first_visit_offers: design.first || [],
          visit_limits: design.visits || {},
          virtual_care: plan.virtual || null,
          cost_sharing_rules: rules,
          cms_quality: cmsQuality,
        };
      },
    },

    // 6. check_drug_coverage
    {
      name: "check_drug_coverage",
      description:
        "Check how a specific prescription drug is covered across Washington marketplace plans (or a specific plan) in a county: formulary tier, prior authorization (PA), step therapy (ST), quantity limits (QL), $0 preventive rules, and typical 30-day fill price.",
      inputSchema: {
        type: "object",
        required: ["county", "drug"],
        properties: {
          county: { type: "string", description: "Washington county name (e.g. 'King')." },
          drug: { type: "string", description: "Drug name or ID (e.g. 'metformin', 'ozempic', 'atorvastatin', 'adderall')." },
          year: { type: "integer", enum: [2026, 2027], description: "Plan year (default 2027)." },
          plan_id: { type: "string", description: "Optional WA plan ID to inspect one plan in detail." },
        },
        additionalProperties: false,
      },
      async execute(args) {
        const county = store.resolveCounty(args.county);
        const [plansBook, servicesData, meta] = await Promise.all([
          store.countyPlans(county.slug),
          store.countyServices(county.slug),
          store.countyMeta(county.slug).catch(() => ({})),
        ]);
        const { year, data } = pickYearData(plansBook, args.year);
        const carriers = carrierNameMap(meta);
        const q = String(args.drug).trim().toLowerCase();
        const drugs = servicesData.drugs || [];
        const matches = drugs.filter(
          (d) =>
            d.id.toLowerCase() === q ||
            d.name.toLowerCase().includes(q) ||
            (d.words || "").toLowerCase().includes(q),
        );
        if (!matches.length) {
          return {
            county: county.name,
            year,
            query: args.drug,
            found: false,
            note: "No matching drug found in BenefitPredict's curated WA drug list. Try the generic name or use search_care_and_drugs.",
          };
        }
        const drug = matches[0];
        let plans = data.plans;
        if (args.plan_id) {
          const pid = String(args.plan_id).trim().toUpperCase();
          plans = plans.filter((p) => p.id.toUpperCase() === pid);
          if (!plans.length) throw new Error(`Plan "${args.plan_id}" not found in ${county.name} County for ${year}.`);
        }

        const groups = E.formularyGroups(plans, drug).map((g) => {
          const samplePlan = g.plans[0];
          const rule = g.rule;
          return {
            formulary_key: samplePlan.drugs,
            carriers: [...new Set(g.plans.map((p) => carriers[p.carrier] || p.carrier))],
            plan_count: g.plans.length,
            sample_plan_ids: g.plans.slice(0, 5).map((p) => p.id),
            covered: Boolean(rule && rule.tier != null),
            tier: rule?.tier ?? null,
            not_listed: Boolean(rule?.out),
            prior_auth: Boolean(rule?.pa),
            step_therapy: Boolean(rule?.st),
            quantity_limit: Boolean(rule?.ql),
            limit_detail: rule?.limit || null,
            age_limit: Boolean(rule?.ageLimit),
            conditional_free: rule?.conditional || null,
            medical_benefit_only: Boolean(rule?.medical),
            other_strength_only: Boolean(rule?.other),
          };
        });

        return {
          county: county.name,
          year,
          found: true,
          drug: {
            id: drug.id,
            name: drug.name,
            typical_30_day_price: typeof drug.price === "number" ? drug.price : null,
            cash_price: drug.cash ?? null,
            insulin_cap_applies: Boolean(drug.insulin),
            twin_id: drug.twin || null,
          },
          other_matches: matches.slice(1, 6).map((d) => ({ id: d.id, name: d.name })),
          formulary_groups: groups,
        };
      },
    },

    // 7. compare_apple_health
    {
      name: "compare_apple_health",
      description:
        "Compare Washington Apple Health (Medicaid) managed care plans available in a county: participating plans, value-added extra benefits, prior authorization rules by service, and optional Apple Health Preferred Drug List (PDL) lookup.",
      inputSchema: {
        type: "object",
        required: ["county"],
        properties: {
          county: { type: "string", description: "Washington county name (e.g. 'King', 'Yakima')." },
          drug: { type: "string", description: "Optional drug name to check on the WA Apple Health Preferred Drug List (PDL)." },
          service: {
            type: "string",
            description: "Optional service category for prior authorization rules (e.g. 'office', 'imaging', 'mental', 'therapy', 'surgery').",
          },
        },
        additionalProperties: false,
      },
      async execute(args) {
        const county = store.resolveCounty(args.county);
        const ah = await store.appleHealthPlans();
        const regionId = ah.counties?.[county.name];
        const region = (ah.regions || []).find((r) => r.id === regionId);
        const planIds = region?.plans || (ah.plans || []).map((p) => p.id);
        const planById = new Map((ah.plans || []).map((p) => [p.id, p]));

        const plans = planIds
          .map((id) => planById.get(id))
          .filter(Boolean)
          .map((p) => ({
            id: p.id,
            name: p.name,
            legal_name: p.legal,
            phone: p.phone,
            provider_directory: p.directory,
            extra_benefits: (ah.extras?.[p.id] || []).map((e) => ({
              category: e.cat,
              name: e.name,
              detail: e.detail,
            })),
          }));

        let priorAuth = {};
        if (args.service) {
          const q = args.service.toLowerCase();
          for (const [k, v] of Object.entries(ah.priorAuth || {})) {
            if (k.toLowerCase().includes(q)) {
              priorAuth[k] = Object.fromEntries(
                Object.entries(v).filter(([pid]) => planIds.includes(pid)),
              );
            }
          }
        } else {
          priorAuth = Object.fromEntries(
            Object.entries(ah.priorAuth || {}).map(([k, v]) => [
              k,
              Object.fromEntries(Object.entries(v).filter(([pid]) => planIds.includes(pid))),
            ]),
          );
        }

        let pdlMatches = undefined;
        if (args.drug) {
          const pdl = await store.appleHealthPdl();
          const q = args.drug.trim().toLowerCase();
          const statuses = pdl.statuses || {};
          const classes = pdl.classes || [];
          const generics = pdl.generics || [];
          pdlMatches = (pdl.items || [])
            .filter((row) => {
              const name = String(row[0] || "").toLowerCase();
              const gen = String(generics[row[2]] || "").toLowerCase();
              return name.includes(q) || gen.includes(q);
            })
            .slice(0, 20)
            .map((row) => ({
              drug: row[0],
              drug_class: classes[row[1]] || null,
              generic: generics[row[2]] || null,
              status: statuses[row[3]] || row[3],
              note: row[5] || null,
            }));
        }

        return {
          county: county.name,
          region: region ? { id: region.id, name: region.name } : null,
          reviewed: ah.reviewed || null,
          plans,
          prior_authorization: priorAuth,
          pdl_matches: pdlMatches,
        };
      },
    },

    // 8. search_care_and_drugs
    {
      name: "search_care_and_drugs",
      description:
        "Search BenefitPredict's Washington catalog of medical services, prescription drugs, and (optionally) the full WA billing code index (CPT, HCPCS excluding CDT, MS-DRG). Returns IDs to pass into rank_wa_plans, estimate_care_cost, or find_clinic_prices. Publishes CPT code numbers only (never AMA descriptor text).",
      inputSchema: {
        type: "object",
        required: ["query"],
        properties: {
          query: { type: "string", description: "Search term or billing code (e.g. 'MRI', 'therapy', '99214', 'ozempic', 'colonoscopy')." },
          county: { type: "string", description: "Washington county name (default 'King')." },
          include_codes_index: {
            type: "boolean",
            description: "Also search the full WA R2 billing code index (default true).",
          },
          limit: { type: "integer", minimum: 1, maximum: 40, description: "Max results per category (default 12)." },
        },
        additionalProperties: false,
      },
      async execute(args) {
        const county = store.resolveCounty(args.county || "King");
        const servicesData = await store.countyServices(county.slug);
        const q = String(args.query || "").trim();
        const words = q.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
        const limit = Math.min(40, Math.max(1, Number(args.limit) || 12));

        const matchItem = (item) => {
          const hay = `${item.id} ${item.name} ${item.words || ""} ${(item.codes || []).join(" ")}`.toLowerCase();
          return words.every((w) => hay.includes(w));
        };

        const services = (servicesData.services || [])
          .filter(matchItem)
          .slice(0, limit)
          .map((s) => {
            const mids = typeof s.price === "object" && s.price
              ? Object.values(s.price).map((p) => p?.mid).filter((v) => typeof v === "number")
              : [];
            return {
              id: s.id,
              name: s.name,
              group: s.group,
              benefit: s.benefit,
              codes: s.codes || [],
              typical_wa_median_price: medianOf(mids),
              cash_price: s.cash ?? null,
            };
          });

        const drugs = (servicesData.drugs || [])
          .filter(matchItem)
          .slice(0, limit)
          .map((d) => ({
            id: d.id,
            name: d.name,
            typical_30_day_price: typeof d.price === "number" ? d.price : null,
            cash_price: d.cash ?? null,
          }));

        let codeMatches = [];
        if (args.include_codes_index !== false) {
          try {
            const idx = await store.codeIndex();
            codeMatches = searchIndex(idx, q, { limit }).map((m) => ({
              code: m.code,
              benefitpredict_group: m.name,
              suggested_benefit_row: guessBenefitRow(m.code),
            }));
          } catch {
            // Optional when running fully offline without the R2 code index
          }
        }

        return {
          county: county.name,
          query: q,
          services,
          drugs,
          billing_codes: codeMatches,
          trademark_notice: "CPT is a registered trademark of the American Medical Association.",
        };
      },
    },

    // 9. estimate_care_cost
    {
      name: "estimate_care_cost",
      description:
        "Estimate what you would pay out of pocket ('before your EOB') for one or more medical services or prescriptions under a specific Washington plan ID (or compare across multiple plans), accounting for how much you've already paid toward your deductible and out-of-pocket max this year.",
      inputSchema: {
        type: "object",
        required: ["county", "plan_id", "items"],
        properties: {
          county: { type: "string", description: "Washington county name (e.g. 'King')." },
          plan_id: { type: "string", description: "WA plan ID (e.g. '12435WA0010001')." },
          year: { type: "integer", enum: [2026, 2027], description: "Plan year (default 2027)." },
          csr: { type: "string", enum: ["73", "87", "94"], description: "Optional Silver CSR level." },
          items: {
            type: "array",
            minItems: 1,
            description: "Services or drugs to estimate (use IDs from search_care_and_drugs).",
            items: {
              type: "object",
              required: ["id"],
              properties: {
                id: { type: "string", description: "Service or drug ID (e.g. 'mri_knee', 'pcp', 'er', 'birth')." },
                qty: { type: "integer", minimum: 1, maximum: 365, description: "Number of visits/fills (default 1)." },
              },
              additionalProperties: false,
            },
          },
          paid_so_far: { type: "number", minimum: 0, description: "Total covered out-of-pocket amount already paid this year (default 0)." },
          deductible_met: { type: "number", minimum: 0, description: "Optional amount already applied toward deductible (defaults to paid_so_far)." },
          setting: {
            type: "string",
            enum: ["office", "hospital", "video"],
            description: "Care setting: 'office' (freestanding/office, default), 'hospital' (adds hospital outpatient facility fee where applicable), or 'video' (telehealth).",
          },
          level: {
            type: "string",
            enum: ["low", "mid", "high"],
            description: "Negotiated rate percentile level (default 'mid').",
          },
          age: { type: "integer", minimum: 0, maximum: 120, description: "Patient age (for age-specific preventive drug rules, default 40)." },
        },
        additionalProperties: false,
      },
      async execute(args) {
        const county = store.resolveCounty(args.county);
        const [plansBook, servicesData, meta] = await Promise.all([
          store.countyPlans(county.slug),
          store.countyServices(county.slug),
          store.countyMeta(county.slug).catch(() => ({})),
        ]);
        const { year, data } = pickYearData(plansBook, args.year);
        const plan = data.plans.find((p) => p.id.toUpperCase() === String(args.plan_id).trim().toUpperCase());
        if (!plan) throw new Error(`Plan "${args.plan_id}" not found in ${county.name} County for ${year}.`);

        const carriers = carrierNameMap(meta);
        const design = E.designFor(plan, data.designs, args.csr || null);
        const itemMap = buildItemMap(servicesData);

        const care = [];
        const unresolved = [];
        for (const entry of args.items || []) {
          const item = resolveCareItem(itemMap, servicesData, entry.id);
          if (!item) {
            unresolved.push(entry.id);
            continue;
          }
          care.push({ item, qty: Math.max(1, Math.round(Number(entry.qty) || 1)), person: 0 });
        }
        if (!care.length) {
          throw new Error(`Could not resolve any requested care items: ${unresolved.join(", ")}. Use search_care_and_drugs first.`);
        }

        const start = {
          paid: Math.max(0, Number(args.paid_so_far) || 0),
          met: args.deductible_met != null ? Math.max(0, Number(args.deductible_met)) : null,
        };
        const setting = args.setting || "office";
        const level = args.level || "mid";
        const run = E.simulate(plan, design, care, {
          level,
          fees: servicesData.facility || {},
          video: setting === "video",
          hospital: setting === "hospital",
          start,
          ages: [args.age != null ? Number(args.age) : 40],
        });

        return {
          county: county.name,
          year,
          plan: {
            plan_id: plan.id,
            name: plan.name,
            carrier: carriers[plan.carrier] || plan.carrier,
            metal: plan.metal,
            deductible: design.deductible,
            oop_max: design.oop_max,
          },
          setting,
          price_level: level,
          starting_progress: {
            paid_so_far: start.paid,
            deductible_met: start.met ?? Math.min(start.paid, design.deductible),
          },
          ending_progress: {
            deductible_met: run.year.deductible,
            oop_met: run.year.oop,
          },
          total_estimated_oop: run.owe,
          total_uncovered: run.uncovered,
          items: run.lines.map((l) => ({
            id: l.item.id,
            name: l.item.name,
            qty: l.qty,
            estimated_negotiated_allowed: l.allowed,
            estimated_you_owe: l.owe,
            estimated_plan_pays: round2(Math.max(0, l.allowed - l.owe)),
            uncovered: Boolean(l.item.uncovered),
            beyond_visit_limit_count: l.beyondLimit || 0,
            codes: l.item.codes || [],
          })),
          unresolved_ids: unresolved.length ? unresolved : undefined,
          disclaimer:
            "Estimates only, not a guarantee of benefits or final bill. Confirm network status and benefits with your insurer.",
        };
      },
    },

    // 10. lookup_billing_code
    {
      name: "lookup_billing_code",
      description:
        "Look up negotiated prices in a Washington county for any CPT, HCPCS (excluding CDT D-codes), or MS-DRG billing code from BenefitPredict's published WA code-price dataset. Optionally pass a plan_id to estimate your out-of-pocket share under that plan.",
      inputSchema: {
        type: "object",
        required: ["county", "code"],
        properties: {
          county: { type: "string", description: "Washington county name (e.g. 'King', 'Pierce')." },
          code: { type: "string", description: "Billing code: 5-digit CPT/HCPCS (e.g. '99214', '73721', 'J0585') or 3-digit MS-DRG (e.g. '470' or 'MS-DRG-470'). CDT D-codes are excluded." },
          plan_id: { type: "string", description: "Optional WA plan ID to filter to that plan's network and estimate out-of-pocket cost." },
          year: { type: "integer", enum: [2026, 2027], description: "Plan year (default 2027)." },
          benefit_row: {
            type: "string",
            description: "Optional benefit category override for OOP calculation (e.g. 'pcp', 'specialist', 'imaging', 'lab', 'surgery', 'er', 'inpatient'). Auto-inferred from code if omitted.",
          },
          paid_so_far: { type: "number", minimum: 0, description: "Amount already paid toward OOP max this year (default 0)." },
          deductible_met: { type: "number", minimum: 0, description: "Optional amount already applied toward deductible." },
          limit_providers: { type: "integer", minimum: 1, maximum: 50, description: "Max provider rows to return (default 15)." },
        },
        additionalProperties: false,
      },
      async execute(args) {
        const county = store.resolveCounty(args.county);
        const rawCode = String(args.code || "").trim().toUpperCase();
        if (/^D\d{4}$/.test(rawCode)) {
          throw new Error("CDT dental codes (D-codes) are currently excluded from BenefitPredict.");
        }
        const code = parseCodeQuery(rawCode);
        if (!code) {
          throw new Error(`Invalid billing code "${args.code}". Provide a 5-character CPT/HCPCS code or 3-digit MS-DRG.`);
        }

        const index = await store.codeIndex();
        const groupKey = index.codes?.[code];
        if (!groupKey) {
          return {
            county: county.name,
            code,
            found: false,
            note: `Billing code ${code} is not in the published WA code-price dataset.`,
            trademark_notice: "CPT is a registered trademark of the American Medical Association.",
          };
        }

        const group = index.groups[groupKey];
        const [countyCodePlans, partData] = await Promise.all([
          store.loadCodeJson(`${county.slug}/plans`),
          store.loadCodeJson(`${county.slug}/${group.part}`),
        ]);

        const providers = countyCodePlans.providers || countyCodePlans["2026"]?.providers || [];
        const rows = partData[code] || [];
        const yearStr = String(args.year || 2027);

        let targetNetwork = null;
        if (args.plan_id) {
          const pid = String(args.plan_id).trim().toUpperCase();
          const yearBook = countyCodePlans[yearStr] || countyCodePlans["2027"] || countyCodePlans["2026"];
          const foundPlan = (yearBook?.plans || []).find((p) => p.id.toUpperCase() === pid);
          if (foundPlan) targetNetwork = foundPlan.network;
        }

        const byNet = new Map();
        const providerRows = [];
        for (const [provIdx, net, basis, role, modifier, centsArr] of rows) {
          if (targetNetwork && net !== targetNetwork) continue;
          const prices = centsArr.map((c) => round2(c / 100)).filter((v) => v > 0);
          if (!prices.length) continue;
          const med = medianOf(prices);
          if (!byNet.has(net)) byNet.set(net, []);
          byNet.get(net).push(med);
          const [name, city] = providers[provIdx] || ["Unknown provider", ""];
          providerRows.push({
            provider: name,
            city,
            network: net,
            basis,
            role,
            modifier,
            median_price: med,
            min_price: Math.min(...prices),
            max_price: Math.max(...prices),
          });
        }

        const networkSummaries = [...byNet.entries()]
          .map(([net, vals]) => {
            const s = [...vals].sort((a, b) => a - b);
            return {
              network: net,
              snapshot_date: index.networks?.[net]?.date || null,
              provider_count: s.length,
              median: percentile(s, 0.5),
              p25: percentile(s, 0.25),
              p75: percentile(s, 0.75),
              min: s[0],
              max: s.at(-1),
            };
          })
          .sort((a, b) => (a.median ?? Infinity) - (b.median ?? Infinity));

        let planEstimate = null;
        if (args.plan_id && networkSummaries.length) {
          try {
            const plansBook = await store.countyPlans(county.slug);
            const { data } = pickYearData(plansBook, args.year);
            const plan = data.plans.find((p) => p.id.toUpperCase() === String(args.plan_id).trim().toUpperCase());
            if (plan) {
              const design = E.designFor(plan, data.designs, null);
              const rowKey = args.benefit_row || guessBenefitRow(code);
              const effectiveRow = design.rules?.[rowKey] ? rowKey : "specialist";
              const yearState = E.newYear(design, {
                paid: Math.max(0, Number(args.paid_so_far) || 0),
                met: args.deductible_met != null ? Math.max(0, Number(args.deductible_met)) : null,
              });
              const medPrice = networkSummaries[0].median;
              const claimResult = E.claim(design, yearState, effectiveRow, medPrice);
              planEstimate = {
                plan_id: plan.id,
                plan_name: plan.name,
                benefit_row_used: effectiveRow,
                median_negotiated_rate: medPrice,
                estimated_you_owe: claimResult.owe,
                toward_deductible: claimResult.deductible,
                copay: claimResult.copay,
                coinsurance: claimResult.coinsurance,
                estimated_plan_pays: claimResult.planPays,
              };
            }
          } catch {
            // Non-fatal if plan isn't in site plans.json
          }
        }

        providerRows.sort((a, b) => a.median_price - b.median_price);
        const limit = Math.min(50, Math.max(1, Number(args.limit_providers) || 15));

        return {
          county: county.name,
          code,
          benefitpredict_group: group.name,
          suggested_benefit_row: guessBenefitRow(code),
          found: networkSummaries.length > 0,
          networks: networkSummaries,
          plan_oop_estimate: planEstimate,
          lowest_priced_providers: providerRows.slice(0, limit),
          total_provider_rows: providerRows.length,
          trademark_notice: "CPT is a registered trademark of the American Medical Association.",
        };
      },
    },

    // 11. find_clinic_prices
    {
      name: "find_clinic_prices",
      description:
        "Find local clinics and billing groups in a Washington county with published negotiated prices for a service (e.g. 'mri_knee', 'pcp', 'therapy', 'colonoscopy'). Filter by plan_id, carrier, city, or ZIP code, sorted by lowest price.",
      inputSchema: {
        type: "object",
        required: ["county", "service_id"],
        properties: {
          county: { type: "string", description: "Washington county name (e.g. 'King')." },
          service_id: { type: "string", description: "Service ID from search_care_and_drugs (e.g. 'pcp', 'mri_knee', 'therapy')." },
          plan_id: { type: "string", description: "Optional WA plan ID to automatically select the carrier and estimate out-of-pocket cost." },
          carrier: { type: "string", description: "Optional carrier ID or name (e.g. 'premera', 'regence', 'kaiser', 'molina', 'ambetter')." },
          city: { type: "string", description: "Optional city name filter (e.g. 'Seattle', 'Bellevue', 'Spokane')." },
          zip: { type: "string", description: "Optional 5-digit ZIP code filter." },
          sort: { type: "string", enum: ["cheapest", "highest"], description: "Sort order (default 'cheapest')." },
          limit: { type: "integer", minimum: 1, maximum: 50, description: "Max clinics to return (default 15)." },
        },
        additionalProperties: false,
      },
      async execute(args) {
        const county = store.resolveCounty(args.county);
        const [meta, servicesData, clinics, clinicPrices, plansBook] = await Promise.all([
          store.countyMeta(county.slug),
          store.countyServices(county.slug),
          store.countyClinics(county.slug),
          store.countyClinicPrices(county.slug),
          args.plan_id ? store.countyPlans(county.slug) : Promise.resolve(null),
        ]);

        const itemMap = buildItemMap(servicesData);
        const service = resolveCareItem(itemMap, servicesData, args.service_id);
        if (!service) {
          throw new Error(`Unknown service "${args.service_id}". Use search_care_and_drugs to find valid service IDs.`);
        }

        const carriers = meta.carriers || [];
        let targetCarrierId = null;
        let selectedPlan = null;
        let selectedDesign = null;

        if (args.plan_id && plansBook) {
          const { data } = pickYearData(plansBook, null);
          selectedPlan = data.plans.find((p) => p.id.toUpperCase() === String(args.plan_id).trim().toUpperCase());
          if (!selectedPlan) throw new Error(`Plan "${args.plan_id}" not found in ${county.name} County.`);
          targetCarrierId = selectedPlan.net || selectedPlan.carrier;
          selectedDesign = E.designFor(selectedPlan, data.designs, null);
        } else if (args.carrier) {
          const q = args.carrier.toLowerCase();
          const found = carriers.find(
            (c) =>
              c.id.toLowerCase() === q ||
              (c.name || "").toLowerCase().includes(q) ||
              (c.full || "").toLowerCase().includes(q),
          );
          if (!found) {
            throw new Error(`Carrier "${args.carrier}" not found in ${county.name} County. Available: ${carriers.map((c) => c.id).join(", ")}.`);
          }
          targetCarrierId = found.id;
        }

        const table = clinicPrices[service.id] || [];
        const cityFilter = args.city ? args.city.trim().toLowerCase() : null;
        const zipFilter = args.zip ? String(args.zip).trim().slice(0, 5) : null;
        const carrierIdx = targetCarrierId ? carriers.findIndex((c) => c.id === targetCarrierId) : -1;

        const results = [];
        for (const row of table) {
          const [clinicIdx, ...amounts] = row;
          const clinic = clinics[clinicIdx];
          if (!clinic) continue;
          const zips = clinic.z && typeof clinic.z === "object" && !Array.isArray(clinic.z)
            ? Object.keys(clinic.z)
            : Array.isArray(clinic.z)
              ? clinic.z
              : [];
          if (cityFilter && !(clinic.c || "").toLowerCase().includes(cityFilter)) continue;
          if (zipFilter && !zips.includes(zipFilter)) continue;

          if (carrierIdx >= 0) {
            const price = amounts[carrierIdx];
            if (!price || price <= 0) continue;
            let estOop = null;
            if (selectedPlan && selectedDesign) {
              const yearState = E.newYear(selectedDesign);
              const claims = E.visit(selectedDesign, yearState, service, price);
              estOop = E.sum(claims, "owe");
            }
            results.push({
              clinic: clinic.n,
              city: clinic.c || null,
              zips: zips.slice(0, 6),
              phone: clinic.p || null,
              carrier: carriers[carrierIdx].full || carriers[carrierIdx].name,
              negotiated_price: price,
              estimated_oop_fresh_year: estOop,
            });
          } else {
            // Return per-carrier prices for this clinic
            const byCarrier = {};
            const vals = [];
            for (let i = 0; i < carriers.length; i++) {
              if (amounts[i] > 0) {
                byCarrier[carriers[i].id] = amounts[i];
                vals.push(amounts[i]);
              }
            }
            if (!vals.length) continue;
            results.push({
              clinic: clinic.n,
              city: clinic.c || null,
              zips: zips.slice(0, 6),
              phone: clinic.p || null,
              median_across_carriers: medianOf(vals),
              min_price: Math.min(...vals),
              max_price: Math.max(...vals),
              prices_by_carrier: byCarrier,
            });
          }
        }

        const key = carrierIdx >= 0 ? "negotiated_price" : "median_across_carriers";
        results.sort((a, b) => (args.sort === "highest" ? b[key] - a[key] : a[key] - b[key]));
        const limit = Math.min(50, Math.max(1, Number(args.limit) || 15));

        return {
          county: county.name,
          service: { id: service.id, name: service.name, codes: service.codes || [] },
          carrier_filter: targetCarrierId,
          total_matching_clinics: results.length,
          clinics: results.slice(0, limit),
          note: "Negotiated prices come from insurer Transparency in Coverage files. Confirm in-network status directly with your plan and clinic.",
        };
      },
    },

    // 12. compare_hospital_prices
    {
      name: "compare_hospital_prices",
      description:
        "Search published hospital price transparency files in a Washington county (cash / discounted self-pay and payer-specific negotiated hospital charges) by billing code, hospital name, or payer.",
      inputSchema: {
        type: "object",
        required: ["county"],
        properties: {
          county: { type: "string", description: "Washington county name (e.g. 'King', 'Spokane')." },
          code: { type: "string", description: "Optional CPT/HCPCS/MS-DRG billing code (e.g. '73721', '45378', '99284')." },
          hospital: { type: "string", description: "Optional hospital name filter (e.g. 'Swedish', 'UW', 'Overlake', 'MultiCare')." },
          payer: { type: "string", description: "Optional payer/insurer or 'cash' filter." },
          limit: { type: "integer", minimum: 1, maximum: 50, description: "Max rows to return (default 20)." },
        },
        additionalProperties: false,
      },
      async execute(args) {
        const county = store.resolveCounty(args.county);
        const data = await store.countyHospitalPrices(county.slug);
        const hospitals = data.hospitals || {};
        const codeFilter = args.code ? parseCodeQuery(args.code) || String(args.code).trim().toUpperCase() : null;
        if (args.code && /^D\d{4}$/i.test(String(args.code).trim())) {
          throw new Error("CDT dental codes (D-codes) are excluded.");
        }
        const hospFilter = args.hospital ? args.hospital.trim().toLowerCase() : null;
        const payerFilter = args.payer ? args.payer.trim().toLowerCase() : null;

        const out = [];
        for (const [id, h] of Object.entries(hospitals)) {
          if (hospFilter) {
            const hay = `${id} ${h.hospital || ""} ${(h.sites || []).join(" ")}`.toLowerCase();
            if (!hay.includes(hospFilter)) continue;
          }
          const rowsByCode = h.rows || {};
          const codes = codeFilter ? (rowsByCode[codeFilter] ? [codeFilter] : []) : Object.keys(rowsByCode);
          for (const c of codes) {
            for (const entry of rowsByCode[c] || []) {
              if (payerFilter) {
                const phay = `${entry.kind || ""} ${entry.payer || ""} ${entry.label || ""}`.toLowerCase();
                if (!phay.includes(payerFilter)) continue;
              }
              const prices = (entry.cents || []).map((v) => round2(v / 100)).filter((v) => v > 0);
              if (!prices.length) continue;
              out.push({
                hospital: h.hospital,
                sites: h.sites || [],
                updated: h.updated || null,
                code: c,
                kind: entry.kind,
                setting: entry.setting,
                payer: entry.payer || (entry.kind === "cash" ? "Cash / self-pay" : ""),
                label: entry.label || "",
                median_price: medianOf(prices),
                min_price: Math.min(...prices),
                max_price: Math.max(...prices),
              });
            }
          }
        }

        out.sort((a, b) => a.median_price - b.median_price);
        const limit = Math.min(50, Math.max(1, Number(args.limit) || 20));
        return {
          county: county.name,
          checked: data.checked || null,
          hospitals_in_county: Object.values(hospitals).map((h) => h.hospital),
          total_matching_rows: out.length,
          rows: out.slice(0, limit),
          trademark_notice: "CPT is a registered trademark of the American Medical Association.",
        };
      },
    },
  ];

  const byName = new Map(tools.map((t) => [t.name, t]));

  return {
    tools,
    listSchemas: () =>
      tools.map(({ name, description, inputSchema }) => ({
        name,
        description,
        inputSchema,
      })),
    async call(name, args = {}) {
      const tool = byName.get(name);
      if (!tool) {
        throw new Error(`Unknown tool "${name}". Available tools: ${tools.map((t) => t.name).join(", ")}`);
      }
      return tool.execute(args || {});
    },
  };
}
