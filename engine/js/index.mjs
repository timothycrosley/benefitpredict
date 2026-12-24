import { createEngine, ensure } from './wasm.mjs';
import { cents, downloadMarket, localPlans } from './markets.mjs';

export { createEngine, EngineError } from './wasm.mjs';
export { downloadMarket, fromNational, fromWashington, localPlans } from './markets.mjs';

function record(value, name) {
  ensure(value && typeof value === 'object' && !Array.isArray(value), 'Expected ' + name);
  return value;
}

function household(options, zip) {
  const { ages, income, months, size, noFederal, employer, medicareClear, pregnancies, prior, ...other } =
    record(options, 'household');
  ensure(!Object.keys(other).length, 'Unknown household option');
  ensure(prior === undefined || Array.isArray(prior), 'Expected prior balances');
  return {
    ages, income_cents: income == null ? income : cents(income), months, size,
    zip_code: zip, no_federal: noFederal, employer, medicare_clear: medicareClear, pregnancies,
    prior: prior?.map(balance => {
      const { paidCents, deductibleCents, rxDeductibleCents, rxPaidCents, ...rest } = record(balance, 'prior balance');
      ensure(!Object.keys(rest).length, 'Unknown balance option');
      return { paid_cents: paidCents, deductible_cents: deductibleCents, rx_deductible_cents: rxDeductibleCents, rx_paid_cents: rxPaidCents };
    }),
  };
}

function events(care = []) {
  const list = Array.isArray(care) ? care
    : Object.entries(record(care, 'care')).map(([service, count]) => ({ service, count }));
  return list.map(item => {
    const { service, count, days, member, code, allowedCents, insulin, provenance, uncovered, cashCents, facilityCents, ...other } = record(item, 'care event');
    ensure(!Object.keys(other).length, 'Unknown event option');
    return {
      service: service === 'primaryCare' ? 'pcp' : service, member, count, days, code,
      allowed_cents: allowedCents, uncovered, cash_cents: cashCents, facility_cents: facilityCents, insulin, provenance,
    };
  });
}

export class BenefitPredict {
  #engine;
  #market;
  #latest;

  constructor(engine, market) {
    ensure(typeof engine?.run === 'function', 'An initialized engine is required');
    ensure(/^[A-Z]{2}$/.test(market?.state) && (market.state === 'WA' ? market.books :
      market.book?.state === market.state && Array.isArray(market.links)), 'Invalid market');
    this.#engine = engine;
    this.#market = structuredClone(market);
  }

  static async load(state, options = {}) {
    const { market, wasm, ...download } = options;
    ensure(market === undefined || market?.state === state, 'Wrong offline market');
    const engine = await createEngine(wasm);
    return new BenefitPredict(engine, market ?? await downloadMarket(state, download));
  }

  get state() { return this.#market.state; }
  get revision() { return this.#market.revision; }
  snapshot() { return structuredClone(this.#market); }

  #plans(county, year, zip) {
    const last = this.#latest;
    if (last && last.county === county && last.year === year && last.zip === zip) return last.data;
    const data = localPlans(this.#market, { county, year, zip });
    this.#latest = { county, year, zip, data };
    return data;
  }

  #single(options) {
    const { county, year, zip, care, ...people } = record(options, 'comparison options');
    return { ...this.#plans(county, year, zip), care: events(care), household: household(people, zip) };
  }

  rankPlans(options) { return this.#engine.run('rank_plans', this.#single(options)); }

  estimate(options) {
    const { planId, ...rest } = record(options, 'estimate options');
    return this.#engine.run('estimate', { ...this.#single(rest), plan_id: planId });
  }

  *batches(options) {
    const { county, year, zip, care, households, batchSize = 32, ...other } = record(options, 'simulation options');
    ensure(!Object.keys(other).length, 'Unknown simulation option');
    ensure(Number.isInteger(batchSize) && batchSize >= 1 && batchSize <= 256, 'Use a batch size of 1 to 256');
    ensure(households && typeof households[Symbol.iterator] === 'function', 'Supply households');
    const common = { ...this.#plans(county, year, zip), care: events(care) };
    let chunk = [];
    let any = false;
    for (const people of households) {
      any = true;
      chunk.push(household(people, zip));
      if (chunk.length === batchSize) {
        yield this.#engine.run('simulate', { ...common, households: chunk });
        chunk = [];
      }
    }
    ensure(any, 'Supply at least one household');
    if (chunk.length) yield this.#engine.run('simulate', { ...common, households: chunk });
  }

  simulate(options) { return Array.from(this.batches(options)).flat(); }
}
