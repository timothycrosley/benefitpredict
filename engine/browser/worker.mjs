import { BenefitPredict, createEngine, fromNational, fromWashington } from './index.mjs';

async function revisionFor(book) {
  const bytes = new TextEncoder().encode(JSON.stringify(book));
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return 'site-' + Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('');
}

let ready;
self.onmessage = async ({ data: { id, input, visits } }) => {
  try {
    ready ??= createEngine();
    const engine = await ready;
    const { state, county, year, ages, zip, book, services, revision } = input;
    const market = state === 'WA'
      ? fromWashington({ county, book, services, revision })
      : fromNational({ book, revision: await revisionFor(book) });
    const api = new BenefitPredict(engine, market);
    const care = visits ? { primaryCare: 4, specialist: 2 } : [];
    const quotes = api.rankPlans({ county, year, ages, zip, care });
    self.postMessage({ id, quotes });
  } catch {
    ready = undefined;
    self.postMessage({ id, failed: true });
  }
};
