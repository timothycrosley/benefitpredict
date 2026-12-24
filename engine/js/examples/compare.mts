import { BenefitPredict, type Comparison, type Market, type Quote } from 'benefitpredict';

export async function compare(market?: Market): Promise<Quote[]> {
  // An explicit download unless supplied an offline DC catalog.
  const dc = await BenefitPredict.load('DC', { market });
  const options: Comparison = { county: '11001', year: 2027, ages: [35] };
  const quotes = dc.rankPlans(options);
  const plan = dc.estimate({ ...options, planId: quotes[0].id });
  if (plan.annual_cost_cents !== quotes[0].annual_cost_cents) throw Error('Unexpected estimate');
  const rows = dc.simulate({ ...locationForBatch(options), households: [{ ages: [35] }, { ages: [42] }] });
  if (rows[0][0].id !== quotes[0].id) throw Error('Unexpected batch result');
  return quotes;
}

function locationForBatch({ county, year }: Comparison) { return { county, year }; }
