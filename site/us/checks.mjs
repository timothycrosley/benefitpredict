// All money inputs and outputs are integer cents. The rate is in basis points.
// IRS Publication 969 and IRB 2026-25, full-year base limits.
const limits = { 2026: [440000, 875000], 2027: [450000, 900000] };
export function hsaProjection(year, members, { deposit, employer, balance, rate }) {
  if (
    !limits[year] ||
    !Number.isInteger(members) ||
    members < 1 ||
    ![deposit, employer, balance].every((n) => Number.isSafeInteger(n) && n >= 0 && n <= 1000000000) ||
    (rate !== null && (!Number.isInteger(rate) || rate < 0 || rate > 10000))
  )
    return null;
  const limit = limits[year][members > 1 ? 1 : 0];
  const room = Math.max(0, limit - employer);
  const eligible = Math.min(room, deposit);
  return {
    limit,
    room,
    eligible,
    excess: Math.max(0, employer + deposit - limit),
    available: balance + employer + eligible,
    savings: rate === null ? null : Math.round((eligible * rate) / 10000),
  };
}

// One in-network service, after final claim processing. An absent figure is
// unknown. Never substitute zero for a missing insurer payment or patient share.
export function checkLine(
  { allowed, planPaid, share, deductible, balance, paid = 0, code },
  { estimate, quoted, expectedCode },
) {
  const notes = [];
  const money = (n) => '$' + (Math.abs(n) / 100).toFixed(2);
  if (code && expectedCode && code.toUpperCase() !== expectedCode)
    notes.push(
      'The code differs from ' +
        expectedCode +
        '. Ask the billing office to verify the service, units and modifiers.',
    );
  if (quoted != null && allowed != null && allowed !== quoted)
    notes.push(
      'The allowed amount differs from the original price by ' +
        money(allowed - quoted) +
        '. Check the network tier and service date.',
    );
  if (allowed != null && planPaid != null && share != null && planPaid + share !== allowed)
    notes.push(
      'The plan payment and your share differ from the allowed amount by ' +
        money(planPaid + share - allowed) +
        '. Ask the insurer about adjustments, noncovered charges or other insurance.',
    );
  if (deductible != null && share != null && deductible > share)
    notes.push('The deductible amount exceeds your share. Ask how much was credited to your deductible.');
  if (share != null && estimate != null && share !== estimate)
    notes.push(
      'Your share is ' +
        money(share - estimate) +
        (share > estimate ? ' above' : ' below') +
        ' the estimate at the insurer’s allowed amount. Check your benefit terms and balances before this service.',
    );
  const remaining = share == null ? null : Math.max(0, share - paid);
  if (share != null && paid > share)
    notes.push(
      'You already paid ' +
        money(paid - share) +
        ' more than your share. Ask the billing office about a credit or refund.',
    );
  if (remaining != null && balance != null && balance > remaining)
    notes.push(
      'The bill is ' +
        money(balance - remaining) +
        ' above the remaining share. Ask for an itemized bill and check that payments and discounts were applied.',
    );
  return { remaining, notes };
}
