// Project the same editable examples, formulary matches and cost-sharing
// rules as the catalog calculator. Prices are in dollars here.
import { exampleSources } from "../site/app/benchmarks.js";
import { buildServices, withSurgeryCenters } from "../site/us/examples.mjs";
import {
  estimateCare,
  planDrugRules,
  formularyRows,
  hasSupplement,
  displayDrugTier,
} from "../site/us/compare.mjs";
import { fillPrice } from "../site/us/fill-price.mjs";
import { guessBenefitRow, parseCodeQuery } from "../site/wa/king/code-lookup.js";
import { round2 } from "./validation.mjs";

export const benefits = {
  pcp: "Primary care",
  specialist: "Specialist",
  lab: "Lab tests",
  imaging: "Imaging",
  mental: "Outpatient mental health",
  er: "Emergency room",
  xray: "X-rays",
  inpatient: "Inpatient hospital stay",
  dme: "Medical equipment",
  pt: "Rehabilitative PT and OT",
  chiro: "Chiropractic care",
  acupuncture: "Acupuncture",
  surgery: "Outpatient surgery professional fee",
  rx_generic: "Generic drugs",
};
export const aliases = {
  pcp: "99213",
  specialist: "99214",
  therapy: "90834",
  mri_knee: "73721",
  lab: "80053",
};

async function examples(json, county, plans, year) {
  const raw = await json("prices/index");
  const index = { ...raw, ...withSurgeryCenters(raw) };
  const files = (
    await Promise.all(
      Array.from(exampleSources(index, county.fips), async ([key, convert]) =>
        convert(await json("prices/" + key)),
      ),
    )
  ).flat();
  const sample = { ...files.find((f) => f.sample)?.sample, ...index.samples };
  const local =
    year !== 2027
      ? []
      : files.filter(
          (d) =>
            d.prices &&
            !d.zips &&
            (!d.facilityOnly ||
              Object.keys(d.prices).every((c) =>
                c.startsWith("MS-DRG-") ? d.inpatientVerified : d.outpatientVerified,
              )),
        );
  const choices = buildServices(plans, local, sample, index.codes, true);
  const rows = new Map();
  for (const [, entries] of choices) {
    const item = entries[0];
    const code = item.reference.split(" · ").at(-1);
    if (index.codes[code]) rows.set(code, item);
  }
  return rows;
}

const norm = (v) => String(v).toLowerCase().trim();
const terms = (query) => norm(query).split(/\s+/);
const matches = (tokens, str) => tokens.every((v) => norm(str).includes(v));
const flag = (v) => (v === "1" ? true : v === "0" ? false : null);

export function careEvidence(json, county, plans, year) {
  let samples, products;
  function prices() {
    return (samples ??= examples(json, county, plans, year));
  }

  async function drugs(query, limit) {
    const prefix = "rx/" + (hasSupplement(county.state) && year === 2027 ? "2027/" : "");
    const mapping = await json(prefix + county.state);
    const keys = new Set(plans.map((p) => mapping[p.id]).filter(Boolean));
    const catalog = await (products ??= json("rx/products"));
    const words = terms(query);
    const items = new Map();
    // Read only county formularies, independently of the requested medicine.
    // Keep rules separated by both formulation and formulary.
    for (const hash of keys) {
      if (!/^[a-f0-9]{16}$/.test(hash)) throw Error("Unexpected drug list identifier");
      const data = await json(prefix + hash);
      if (data.year !== year) throw Error("Drug list year mismatch");
      for (const [raw, i, code, legacy] of formularyRows(data)) {
        const product = catalog.products[code];
        const name = product?.[0] || raw;
        const id = "rx:" + (code || raw);
        if (!matches(words, name + " " + raw + " " + id)) continue;
        const exact = norm(query) === norm(id) || norm(query) === norm(name) || norm(query) === norm(raw);
        if (legacy && !exact) continue;
        const key = id + " " + name;
        if (!items.has(key)) {
          if (items.size >= limit && !exact) continue;
          items.set(key, { name, id, product, exact, groups: new Map() });
        }
        const item = items.get(key);
        if (!item.groups.has(hash))
          item.groups.set(hash, { rules: [], partial: data.partial, sources: data.sources });
        const group = item.groups.get(hash);
        if (!group.rules.includes(data.rules[i])) group.rules.push(data.rules[i]);
      }
    }
    return {
      mapping,
      items: [...items.values()].sort((a, b) => Number(b.exact) - Number(a.exact)).slice(0, limit),
    };
  }

  async function formulary(args) {
    const { items, mapping } = await drugs(args.drug, 6);
    const [drug, ...rest] = items;
    const rows = [];
    for (const plan of plans) {
      const g = drug?.groups.get(mapping[plan.id]);
      const rules = g && planDrugRules(plan, g.rules, drug.name);
      rows.push({
        plan_id: plan.id,
        carrier: plan.issuer,
        formulary_key: mapping[plan.id] || null,
        status: !mapping[plan.id]
          ? "no-formulary"
          : !rules?.length
            ? "unknown"
            : rules.every(([t]) => t === "Not covered")
              ? "excluded"
              : "listed",
        partial: g?.partial,
        sources: g?.sources,
        rules:
          rules?.map(([tier, flags = "", note]) => ({
            tier: displayDrugTier(tier),
            prior_auth: flag(flags[0]),
            step_therapy: flag(flags[1]),
            quantity_limit: flag(flags[2]),
            note,
          })) || [],
      });
    }
    const brief = ({ name, id }) => ({ name, id });
    return {
      found: !!drug,
      drug: drug ? brief(drug) : null,
      other_matches: rest.map(brief),
      formulary_groups: rows,
      note: "Check the exact product and strength. A missing listing leaves coverage unknown.",
    };
  }

  async function services(args) {
    const limit = args.limit || 12;
    const rows = await prices();
    const services = [...rows]
      .filter(([code, item]) =>
        matches(
          terms(args.query),
          [code, item.label, item.service, ...Object.keys(aliases).filter((k) => aliases[k] === code)].join(
            " ",
          ),
        ),
      )
      .slice(0, limit)
      .map(([id, item]) => ({
        id,
        name: item.label,
        benefit: item.service,
        codes: [id],
        example_price: item.allowed,
        source: item.reference,
      }));
    const list =
      parseCodeQuery(args.query) || args.include_drugs === false
        ? []
        : (await drugs(args.query, limit)).items;
    return { services, drugs: list.map(({ id, name, product }) => ({ id, name, unit: product?.[2] })) };
  }

  async function basket(entries) {
    const result = [];
    for (const entry of entries) {
      const { id, person = 0, qty = 1 } = entry;
      if (id.startsWith("rx:")) {
        const { items, mapping } = await drugs(id, 2);
        const drug = items.find((item) => item.id === id);
        const allowed = entry.allowed ?? Number(fillPrice(drug?.product, entry.units));
        if (!drug || !(allowed > 0))
          throw Error("Specify the exact drug ID and units per fill or an allowed dollar amount");
        const rules = new Map();
        for (const plan of plans) {
          const group = drug.groups.get(mapping[plan.id]);
          if (group) rules.set(plan.id, planDrugRules(plan, group.rules, drug.name));
        }
        result.push({
          rules,
          member: person,
          allowed,
          qty,
          id,
          label: drug.name,
          reference: entry.allowed == null ? "Fill price example" : "User quote",
        });
        continue;
      }
      const code = Object.hasOwn(aliases, id) ? aliases[id] : id;
      const item = (await prices()).get(code);
      if (!item && entry.allowed == null)
        throw Error(
          "No editable price for " + id + ". Use lookup_billing_code and provide a confirmed allowed amount.",
        );
      const row = entry.benefit_row || (parseCodeQuery(code) ? guessBenefitRow(parseCodeQuery(code)) : code);
      const service =
        entry.benefit_row || !item ? (Object.hasOwn(benefits, row) ? benefits[row] : row) : item.service;
      if (
        entry.benefit_row &&
        !Object.hasOwn(benefits, row) &&
        !plans.some((p) => Object.hasOwn(p.benefits, service))
      )
        throw Error("Unknown benefit category for this plan or county.");
      const quote =
        entry.allowed == null
          ? item
          : { allowed: entry.allowed, reference: "User quote", label: item?.label || code };
      result.push({ ...quote, id, member: person, qty, service });
    }
    return result;
  }
  return { basket, services, formulary };
}

export function runBasket(plan, basket, args) {
  const items = basket.flatMap((item) =>
    Array(item.qty).fill({ ...item, memberAge: args.ages?.[item.member] ?? args.age ?? 40 }),
  );
  const result = estimateCare(
    plan,
    items,
    args.deductible_met ?? args.paid_so_far ?? 0,
    args.paid_so_far || 0,
    args.ages?.length || 1,
  );
  if (!result) return null;
  let start = 0;
  const lines = basket.map((item) => {
    const local = item.localRates?.get(plan.id);
    const parts = result.parts.slice(start, (start += item.qty));
    return {
      id: item.id,
      name: item.label,
      person: item.member,
      qty: item.qty,
      benefit: item.service,
      estimated_allowed: round2((local?.amount ?? item.allowed) * item.qty),
      estimated_oop: round2(parts.reduce((s, r) => s + r.owe, 0)),
      toward_deductible: round2(parts.reduce((s, r) => s + r.deductible, 0)),
      source: local?.carrier || item.reference,
    };
  });
  return { lines, owe: result.owe };
}
