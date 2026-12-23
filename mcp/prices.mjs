import { guessBenefitRow, parseCodeQuery } from "../site/wa/king/code-lookup.js";
import { medianOf, percentile, round2 } from "./validation.mjs";
import { aliases } from "./catalog-care.mjs";

const trademark_notice = "CPT is a registered trademark of the American Medical Association.";

function parse(value) {
  if (/^D\d{4}$/i.test(value.trim())) throw Error("CDT dental codes are excluded.");
  const code = parseCodeQuery(value);
  if (!code) throw Error("Invalid billing code. Pass a procedure number, HCPCS or MS-DRG.");
  return code;
}

export async function lookup(market, args, filter = () => true) {
  const code = parse(args.code);
  const index = await market.codeIndex();
  const group = index.groups?.[index.codes[code]];
  const info = {
    code,
    plan_id: args.plan_id,
    benefitpredict_group: group?.name,
    suggested_benefit_row: guessBenefitRow(code),
    trademark_notice,
  };
  const missing = (reason) => ({
    ...info,
    found: false,
    reason,
    networks: [],
    lowest_priced_providers: [],
    total_provider_rows: 0,
    plan_oop_estimate: null,
  });
  if (!group) return missing("unknown-code");
  const { rows = [], network, evidence, reason } = await market.units(args, code, index, group);
  if (reason) return missing(reason);
  const pools = new Map();
  const providers = [];
  for (const { cents, ...row } of rows) {
    if (!filter(row)) continue;
    if (!Array.isArray(cents) || !cents.length || cents.some((n) => !Number.isSafeInteger(n) || n <= 0))
      throw Error("Invalid billing unit");
    const prices = cents.map((n) => n / 100);
    const median = medianOf(prices);
    providers.push({
      ...row,
      median_price: median,
      min_price: Math.min(...prices),
      max_price: Math.max(...prices),
    });
    // A rental, purchase, facility component and professional fee must
    // never be pooled into one patient quote.
    const key = JSON.stringify([row.network, row.basis, row.role, row.modifier, row.snapshot, row.scope]);
    if (!pools.has(key))
      pools.set(key, {
        network: row.network,
        basis: row.basis,
        role: row.role,
        modifier: row.modifier,
        snapshot_date: row.snapshot || null,
        scope: row.scope,
        values: [],
      });
    pools.get(key).values.push(median);
  }
  if (!providers.length) return missing("no-prices");
  const networks = [...pools.values()]
    .map(({ values, ...key }) => {
      values.sort((a, b) => a - b);
      return {
        ...key,
        provider_count: values.length,
        median: percentile(values, 0.5),
        p25: percentile(values, 0.25),
        p75: percentile(values, 0.75),
        min: values[0],
        max: values.at(-1),
      };
    })
    .sort((a, b) => a.median - b.median);
  const max = args.limit_providers || 15;
  const direction = args.sort === "highest" ? -1 : 1;
  providers.sort((a, b) => direction * (a.median_price - b.median_price));
  const plan_oop_estimate =
    args.plan_id && networks.length === 1
      ? await market.share(args, code, networks[0].median, args.benefit_row || info.suggested_benefit_row)
      : null;
  return {
    ...info,
    found: true,
    network,
    evidence,
    networks,
    plan_oop_estimate,
    lowest_priced_providers: providers.slice(0, max),
    total_provider_rows: providers.length,
    note: "Individual billing units. Confirm the benefit category, setting and participation. Different billing units and bases are summarized separately.",
  };
}

export async function clinicPrices(market, args) {
  if (market.clinics && !parseCodeQuery(args.service_id)) return market.clinics(args);
  const code = Object.hasOwn(aliases, args.service_id) ? aliases[args.service_id] : args.service_id;
  const result = await lookup(
    market,
    { ...args, code, limit_providers: args.limit || 15 },
    (row) => !args.city || row.city.toLowerCase().includes(args.city.toLowerCase()),
  );
  return {
    found: result.found,
    reason: result.reason,
    code: result.code,
    service_id: args.service_id,
    total_matching: result.total_provider_rows,
    total_matching_clinics: result.total_provider_rows,
    clinics: result.lowest_priced_providers,
    evidence: result.evidence,
    note: result.note,
  };
}

export async function hospitalPrices(market, args) {
  const data = await market.hospitalData();
  const hospitals = data.hospitals || {};
  const codeFilter = args.code ? parse(args.code) : null;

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
          source: entry.url,
          median_price: entry.url ? undefined : medianOf(prices),
          min_price: Math.min(...prices),
          max_price: Math.max(...prices),
        });
      }
    }
  }

  out.sort((a, b) => (a.median_price ?? a.min_price) - (b.median_price ?? b.min_price));
  const limit = Math.min(50, Math.max(1, Number(args.limit) || 20));

  let inpatient;
  if (codeFilter?.startsWith("MS-DRG-") && !args.payer) {
    inpatient = await lookup(
      market,
      { ...args, code: codeFilter, limit_providers: limit },
      (row) => !hospFilter || row.provider.toLowerCase().includes(hospFilter),
    );
  }
  return {
    checked: data.checked || null,
    hospitals_in_county: Object.values(hospitals).map((h) => h.hospital),
    total_matching_rows: out.length,
    rows: out.slice(0, limit),
    inpatient_rates: inpatient,
    available: !!Object.keys(hospitals).length || !!inpatient?.found,
    note: data.note,
    trademark_notice,
  };
}
