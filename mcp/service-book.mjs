// Adapter for the service books and their plan-design engine. Transport,
// validation, code pricing, limits and output selection live in tools.mjs.
import * as E from "../site/wa/king/engine.js";
import { medianOf, round2 } from "./validation.mjs";

const MAX_TOTAL_SIMULATED_EVENTS = 1000;
/**
 * Determine which original household member indices remain in Marketplace coverage
 * after financialHelp() removes children (<19 at <=317% FPL) or pregnant adults (<=215% FPL)
 * for Apple Health. Mirrors site/wa/king/engine.js financialHelp() exactly.
 */
function mapMarketplaceMemberIndices(everyone, household, help) {
  const allIndices = everyone.map((_, i) => i);
  if (help.nobodyLeft || household.income == null || help.medicareCheck) {
    return { marketplaceOrigIndices: allIndices, appleHealthOrigIndices: [] };
  }
  const baseSize = Math.max(household.size || 1, everyone.length);
  const fpl = (household.income / E.povertyLine(baseSize)) * 100;
  const remaining = allIndices.filter((i) => everyone[i] >= 19 || fpl > 317);
  if (household.pregnantAge != null && household.pregnantAge >= 19) {
    const unborn = household.pregnancyEnded ? 0 : 1;
    if ((household.income / E.povertyLine(baseSize + unborn)) * 100 <= 215) {
      const pos = remaining.findIndex((i) => everyone[i] === household.pregnantAge && everyone[i] >= 19);
      if (pos >= 0) remaining.splice(pos, 1);
    }
  }
  const remSet = new Set(remaining);
  return {
    marketplaceOrigIndices: remaining,
    appleHealthOrigIndices: allIndices.filter((i) => !remSet.has(i)),
  };
}

function pickYearData(plansBook, year) {
  const years = Object.keys(plansBook)
    .filter((k) => /^\d{4}$/.test(k))
    .sort();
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

function rankCareMatches(candidates, idOrQuery) {
  if (!idOrQuery) return [];
  const raw = String(idOrQuery).trim();
  if (!raw) return [];
  const lower = raw.toLowerCase();
  const words = lower.split(/[^a-z0-9]+/).filter(Boolean);

  const exactId = [];
  const exactName = [];
  const namePrefix = [];
  const keyword = [];
  for (const item of candidates) {
    const idLow = item.id.toLowerCase();
    const nameLow = item.name.toLowerCase();
    if (idLow === lower) {
      exactId.push(item);
    } else if (nameLow === lower) {
      exactName.push(item);
    } else if (nameLow.startsWith(lower)) {
      namePrefix.push(item);
    } else if (words.length) {
      const hay = `${idLow} ${nameLow} ${item.words || ""} ${(item.codes || []).join(" ")}`.toLowerCase();
      if (words.every((w) => hay.includes(w))) keyword.push(item);
    }
  }
  return [...exactId, ...exactName, ...namePrefix, ...keyword];
}

function resolveCareItem(itemMap, servicesData, idOrQuery) {
  if (!idOrQuery) return null;
  const raw = String(idOrQuery).trim();
  if (itemMap.has(raw)) return itemMap.get(raw);
  const candidates = [...(servicesData.services || []), ...(servicesData.drugs || [])];
  return rankCareMatches(candidates, raw)[0] || null;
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
  const credit =
    plan.metal === "Catastrophic" || plan.offExchange ? 0 : round2(Math.min(full, help.credit || 0));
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

export function serviceBook(store, county, legacy) {
  return {
    codeIndex: store.codeIndex,
    hospitalData: () => store.countyHospitalPrices(county.slug),
    async aid(args) {
      const ages = parseAges(args.ages);
      const plansBook = await store.countyPlans(county.slug);
      const { year, data } = pickYearData(plansBook, args.year || 2027);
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
    async offers(args) {
      const ages = parseAges(args.ages, 40);
      const [plansBook, meta] = await Promise.all([
        store.countyPlans(county.slug),
        store.countyMeta(county.slug).catch(() => ({})),
      ]);
      const { year, data } = pickYearData(plansBook, args.year);
      const carriers = carrierNameMap(meta);
      const subsidiesSupported = year === 2027;
      const help = E.financialHelp(data.plans, {
        ages,
        income: subsidiesSupported && args.income != null ? Number(args.income) : null,
        size: args.household_size || ages.length,
        employer: Boolean(args.employer_offer),
        noFederal: Boolean(args.no_federal),
        pregnantAge: args.pregnant_age ?? null,
        pregnancyEnded: Boolean(args.pregnancy_ended),
        medicareClear: Boolean(args.medicare_clear),
      });

      let plans = data.plans.filter((p) => E.canBuy(p, help.ages));
      if (args.cascade_only) plans = plans.filter((p) => p.standard);
      if (args.include_off_exchange === false) plans = plans.filter((p) => !p.offExchange);

      const rows = plans
        .map((p) => summarizePlanBrief(p, E.designFor(p, data.designs, help.csr), help.ages, help, carriers))
        .sort((a, b) => a.monthly_net_premium - b.monthly_net_premium || a.deductible - b.deductible);

      return {
        county: county.name,
        year,
        total_matching: rows.length,
        financial_help: summarizeHelp(help),
        financial_help_note: subsidiesSupported
          ? undefined
          : "Subsidy, CSR, and Cascade Care Savings estimates are modeled for 2027 coverage only. Showing 2026 plans at full unsubsidized premiums.",
        plans: rows,
        disclaimer: "Estimates only. Verify plans, networks, and premiums at wahealthplanfinder.org.",
      };
    },
    async simulation(args) {
      const ages = parseAges(args.ages);
      const [plansBook, servicesData, meta] = await Promise.all([
        store.countyPlans(county.slug),
        store.countyServices(county.slug),
        store.countyMeta(county.slug).catch(() => ({})),
      ]);
      const { year, data } = pickYearData(plansBook, args.year);
      const carriers = carrierNameMap(meta);
      const itemMap = buildItemMap(servicesData);
      const subsidiesSupported = year === 2027;

      const household = {
        ages,
        income: subsidiesSupported && args.income != null ? Number(args.income) : null,
        size: args.household_size || ages.length,
        employer: Boolean(args.employer_offer),
        noFederal: Boolean(args.no_federal),
        pregnantAge: args.pregnant_age != null ? Number(args.pregnant_age) : null,
        pregnancyEnded: Boolean(args.pregnancy_ended),
        medicareClear: Boolean(args.medicare_clear),
      };
      const help = E.financialHelp(data.plans, household);
      const { marketplaceOrigIndices, appleHealthOrigIndices } = mapMarketplaceMemberIndices(
        ages,
        household,
        help,
      );
      const origToMarketplace = new Map(marketplaceOrigIndices.map((origIdx, mIdx) => [origIdx, mIdx]));

      const marketplaceCare = [];
      const appleHealthCare = [];
      const unresolved = [];
      let totalEvents = 0;
      for (const entry of args.care || []) {
        const origPerson = entry.person != null ? entry.person : 0;
        if (origPerson < 0 || origPerson >= ages.length) {
          throw new Error(
            `care person index ${origPerson} is out of range for ages (length ${ages.length}).`,
          );
        }
        let item = resolveCareItem(itemMap, servicesData, entry.id);
        if (
          entry.benefit_row &&
          !Object.values(data.designs).some((d) => Object.hasOwn(d.rules || {}, entry.benefit_row))
        )
          throw Error("Unknown benefit category.");
        if (entry.allowed != null && (item || entry.benefit_row)) {
          item = {
            ...item,
            id: entry.id,
            name: item?.name || entry.id,
            benefit: entry.benefit_row || item.benefit,
            price: entry.allowed,
          };
        }
        if (!item) {
          if (!legacy) throw Error("Unknown care ID. Use search_care_and_drugs for this county.");
          unresolved.push(entry.id);
          continue;
        }
        const qty = entry.qty != null ? entry.qty : 1;
        totalEvents += qty;
        if (totalEvents > MAX_TOTAL_SIMULATED_EVENTS) {
          throw new Error(
            `Total simulated care events (${totalEvents}) exceeds maximum allowed (${MAX_TOTAL_SIMULATED_EVENTS}).`,
          );
        }
        if (origToMarketplace.has(origPerson)) {
          marketplaceCare.push({
            item,
            qty,
            person: origToMarketplace.get(origPerson),
            original_person: origPerson,
          });
        } else {
          appleHealthCare.push({
            id: item.id,
            name: item.name,
            qty,
            person: origPerson,
            person_age: ages[origPerson],
          });
        }
      }

      const ranked = E.rankPlans(data, marketplaceCare, household, {
        help,
        fees: servicesData.facility || {},
        months: args.months || 12,
        video: Boolean(args.video),
        hospital: Boolean(args.hospital),
        swap: Boolean(args.allow_substitutions),
      });

      let rows = ranked.rows;
      return {
        county: county.name,
        year,
        months: Math.min(12, Math.max(1, Math.round(args.months || 12))),
        financial_help: summarizeHelp(ranked.help),
        financial_help_note: subsidiesSupported
          ? undefined
          : "Subsidy, CSR, and Cascade Care Savings estimates are modeled for 2027 coverage only. Showing 2026 plans at full unsubsidized premiums.",
        care_basket: marketplaceCare.map((c) => ({
          id: c.item.id,
          name: c.item.name,
          qty: c.qty,
          person: c.original_person,
        })),
        apple_health_member_care: appleHealthCare.length
          ? {
              note: "Excluded from Marketplace plan cost estimates because these household member(s) were screened as potentially eligible for Apple Health (Medicaid). Use compare_apple_health to review Apple Health options.",
              member_indices: appleHealthOrigIndices,
              items: appleHealthCare,
            }
          : undefined,
        unresolved_care_ids: unresolved.length ? unresolved : undefined,
        total_plans_ranked: rows.length,
        top_plans: rows.map((r, idx) => ({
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
            requested_id: l.item.insteadOf?.id || undefined,
            requested_name: l.item.insteadOf?.name || undefined,
            substituted_from: l.item.insteadOf?.name || undefined,
          })),
        })),
        disclaimer:
          "Estimates only, based on published insurer negotiated rates and filed benefit designs. Verify plan details at wahealthplanfinder.org.",
      };
    },
    async details(args) {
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
    async formulary(args) {
      const [plansBook, servicesData, meta] = await Promise.all([
        store.countyPlans(county.slug),
        store.countyServices(county.slug),
        store.countyMeta(county.slug).catch(() => ({})),
      ]);
      const { year, data } = pickYearData(plansBook, args.year);
      const carriers = carrierNameMap(meta);
      const matches = rankCareMatches(servicesData.drugs || [], args.drug);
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
        if (!plans.length)
          throw new Error(`Plan "${args.plan_id}" not found in ${county.name} County for ${year}.`);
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
    async medicaid(args) {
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
            priorAuth[k] = Object.fromEntries(Object.entries(v).filter(([pid]) => planIds.includes(pid)));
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
    async services(args) {
      const servicesData = await store.countyServices(county.slug);
      const q = String(args.query || "").trim();
      const words = q
        .toLowerCase()
        .split(/[^a-z0-9]+/)
        .filter(Boolean);
      const limit = Math.min(40, Math.max(1, Number(args.limit) || 12));

      const matchItem = (item) => {
        const hay =
          `${item.id} ${item.name} ${item.words || ""} ${(item.codes || []).join(" ")}`.toLowerCase();
        return words.every((w) => hay.includes(w));
      };

      const services = (servicesData.services || [])
        .filter(matchItem)
        .slice(0, limit)
        .map((s) => {
          const mids =
            typeof s.price === "object" && s.price
              ? Object.values(s.price)
                  .map((p) => p?.mid)
                  .filter((v) => typeof v === "number")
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

      return { services, drugs };
    },
    async estimate(args) {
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
      let totalEvents = 0;
      for (const entry of args.items || []) {
        let item = resolveCareItem(itemMap, servicesData, entry.id);
        if (
          entry.benefit_row &&
          !Object.values(data.designs).some((d) => Object.hasOwn(d.rules || {}, entry.benefit_row))
        )
          throw Error("Unknown benefit category.");
        if (entry.allowed != null && (item || entry.benefit_row)) {
          item = {
            ...item,
            id: entry.id,
            name: item?.name || entry.id,
            benefit: entry.benefit_row || item.benefit,
            price: entry.allowed,
          };
        }
        if (!item) {
          if (!legacy) throw Error("Unknown care ID. Use search_care_and_drugs for this county.");
          unresolved.push(entry.id);
          continue;
        }
        const qty = entry.qty != null ? entry.qty : 1;
        totalEvents += qty;
        if (totalEvents > MAX_TOTAL_SIMULATED_EVENTS) {
          throw new Error(
            `Total simulated care events (${totalEvents}) exceeds maximum allowed (${MAX_TOTAL_SIMULATED_EVENTS}).`,
          );
        }
        care.push({ item, qty, person: 0 });
      }
      if (!care.length) {
        throw new Error(
          `Could not resolve any requested care items: ${unresolved.join(", ")}. Use search_care_and_drugs first.`,
        );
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
        swap: Boolean(args.allow_substitutions),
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
          requested_id: l.item.insteadOf?.id || undefined,
          requested_name: l.item.insteadOf?.name || undefined,
          substituted_from: l.item.insteadOf?.name || undefined,
          beyond_visit_limit_count: l.beyondLimit || 0,
          codes: l.item.codes || [],
        })),
        unresolved_ids: unresolved.length ? unresolved : undefined,
        disclaimer:
          "Estimates only, not a guarantee of benefits or final bill. Confirm network status and benefits with your insurer.",
      };
    },
    async clinics(args) {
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
        throw new Error(
          `Unknown service "${args.service_id}". Use search_care_and_drugs to find valid service IDs.`,
        );
      }

      const carriers = meta.carriers || [];
      let targetCarrierId = null;
      let selectedPlan = null;
      let selectedDesign = null;

      if (args.plan_id && plansBook) {
        const { data } = pickYearData(plansBook, args.year);
        selectedPlan = data.plans.find(
          (p) => p.id.toUpperCase() === String(args.plan_id).trim().toUpperCase(),
        );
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
          throw new Error(
            `Carrier "${args.carrier}" not found in ${county.name} County. Available: ${carriers.map((c) => c.id).join(", ")}.`,
          );
        }
        targetCarrierId = found.id;
      }

      const table = clinicPrices[service.id] || [];
      const cityFilter = args.city ? args.city.trim().toLowerCase() : null;
      const zipFilter = args.zip ? String(args.zip).trim().slice(0, 5) : null;
      const carrierIdx = targetCarrierId ? carriers.findIndex((c) => c.id === targetCarrierId) : -1;
      if (targetCarrierId && carrierIdx < 0)
        return {
          found: false,
          reason: "no-network",
          clinics: [],
          total_matching: 0,
          total_matching_clinics: 0,
        };

      const results = [];
      for (const row of table) {
        const [clinicIdx, ...amounts] = row;
        const clinic = clinics[clinicIdx];
        if (!clinic) continue;
        const zips =
          clinic.z && typeof clinic.z === "object" && !Array.isArray(clinic.z)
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
        found: results.length > 0,
        total_matching: results.length,
        clinics: results.slice(0, limit),
        note: "Negotiated prices come from insurer Transparency in Coverage files. Confirm in-network status directly with your plan and clinic.",
      };
    },
    async units(args, code, index, group) {
      const [plans, part] = await Promise.all([
        store.loadCodeJson(county.slug + "/plans"),
        store.loadCodeJson(county.slug + "/" + group.part),
      ]);
      const providers = plans.providers || plans[args.year]?.providers || [];
      const yearPlans = plans[args.year]?.plans || [];
      const network = yearPlans.find((p) => p.id.toUpperCase() === args.plan_id)?.network;
      if (args.plan_id && (!network || !index.networks?.[network])) return { reason: "no-network" };
      const allowed = new Set(
        yearPlans
          .filter((p) => !args.carrier || p.carrier?.toLowerCase().includes(args.carrier.toLowerCase()))
          .map((p) => p.network)
          .filter(Boolean),
      );
      const rows = [];
      for (const [id, net, basis, role, modifier, cents] of part[code] || []) {
        if ((args.plan_id && net !== network) || !allowed.has(net)) continue;
        const [provider, city] = providers[id] || ["Unknown provider", ""];
        rows.push({
          provider,
          city,
          network: net,
          basis,
          role,
          modifier,
          cents,
          snapshot: index.networks?.[net]?.date,
        });
      }
      return { network: args.plan_id ? network : undefined, rows };
    },
    async share(args, code, medPrice, rowKey) {
      const { data } = pickYearData(await store.countyPlans(county.slug), args.year);
      const plan = data.plans.find((p) => p.id.toUpperCase() === args.plan_id);
      if (!plan) return null;
      const design = E.designFor(plan, data.designs, null);
      if (!Object.hasOwn(design.rules || {}, rowKey)) return null;
      const yearState = E.newYear(design, { paid: args.paid_so_far || 0, met: args.deductible_met ?? null });
      const result = E.claim(design, yearState, rowKey, medPrice);
      return {
        plan_id: plan.id,
        plan_name: plan.name,
        benefit_row_used: rowKey,
        median_negotiated_rate: medPrice,
        estimated_you_owe: result.owe,
        toward_deductible: result.deductible,
        copay: result.copay,
        coinsurance: result.coinsurance,
        estimated_plan_pays: result.planPays,
      };
    },
  };
}
