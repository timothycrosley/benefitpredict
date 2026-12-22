// Age bands use the currency unit supplied by the source. The common credit
// calculation always receives and returns integer cents, with income in dollars.
export function premiumFor(band, ages, tier = 0) {
  if (!band) return null;
  if (band.length === 8) return band[tier] ?? null;
  if (band.length === 1) return ages.length === 1 ? band[0] : null;
  if (band.length === 47) return ages.length === 1 ? (band[Math.min(64, ages[0]) - 18] ?? null) : null;
  const rated = [...ages].sort((a, b) => b - a);
  let children = 0;
  return rated.reduce((sum, age) => {
    if (age < 21 && ++children > 3) return sum;
    const rate = band[Math.min(64, Math.max(14, age)) - 14];
    return sum == null || rate == null ? null : sum + rate;
  }, 0);
}

export function povertyGuideline(state, size) {
  const [base, extra] = state === 'AK' ? [19950, 7100] : state === 'HI' ? [18360, 6530] : [15960, 5680];
  return base + (Math.max(1, size) - 1) * extra;
}

/** IRS Rev. Proc. 2026-26: share of income you're expected to pay for the benchmark plan. */
const EXPECTED_SHARE = [
  [0, 133, 2.15, 2.15],
  [133, 150, 3.23, 4.3],
  [150, 200, 4.3, 6.78],
  [200, 250, 6.78, 8.66],
  [250, 300, 8.66, 10.22],
  [300, 400, 10.22, 10.22],
];

export function expectedShare(fpl) {
  if (fpl > 400) return null;
  const [lo, hi, from, to] = EXPECTED_SHARE.find(([, top]) => fpl < top) || EXPECTED_SHARE.at(-1);
  return (from + ((to - from) * (fpl - lo)) / (hi - lo)) / 100;
}

export function benchmarkCredit(benchmark, income, percent) {
  if (!Number.isSafeInteger(benchmark) || benchmark < 0 || !Number.isFinite(income) ||
      income < 0 || !Number.isFinite(percent) || percent < 100) return null;
  const share = expectedShare(percent);
  return share == null ? null : Math.max(0, Math.round(benchmark - income * share * 100 / 12));
}

// One billing event in dollars, after the adapter resolves first-visit,
// pharmacy, statutory and other source-specific exceptions. Accumulators
// remain with the policy so split and embedded limits stay independent.
export function costShare({ allowed, remaining, room, deductible = false, copay, coins, days = 1 }) {
  if (![allowed, remaining, room, days].every(v => Number.isFinite(v) && v >= 0) ||
      (copay == null && (!Number.isFinite(coins) || coins < 0 || coins > 1)) ||
      (copay != null && (!Number.isFinite(copay) || copay < 0))) return null;
  const toward = deductible ? Math.min(remaining, room, allowed) : 0;
  const rest = allowed - toward;
  const share = copay != null ? Math.min(rest, copay * days) : rest * coins;
  const charge = Math.min(share, room - toward);
  return {
    deductible: toward,
    copay: copay == null ? 0 : charge,
    coinsurance: copay == null ? charge : 0,
    owe: Math.round((toward + charge + Number.EPSILON) * 100) / 100,
    limited: (deductible && Math.min(remaining, allowed) > room) || charge < share,
  };
}

export function annualTotal(monthlyCents, careDollars, months = 12) {
  if (!Number.isSafeInteger(monthlyCents) || monthlyCents < 0 ||
      !Number.isFinite(careDollars) || careDollars < 0 || !Number.isInteger(months) ||
      months < 1 || months > 12) return null;
  return monthlyCents * months + Math.round(careDollars * 100);
}
