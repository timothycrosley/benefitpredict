# Pricing pills across strengths

Using the December 9, 2026 catalog, generic pantoprazole 20 mg and 40 mg move from $11.28 and $11.13 to $11.20 for 30 tablets. The original estimates use $0.04262 and $0.03760 per tablet. The pilot uses their midpoint, $0.04011, then adds the same $10 dispensing fee.

The pilot takes the median unit price across available strengths, weighting each RxNorm product equally. Only single-ingredient tablets and capsules with multiple matching strengths qualify. Brand, release, form and measurement unit stay separate. Exact product selection still determines formulary rules and cash offers. Washington keeps its configured quantities and only uses the pilot when the survey date and original fill price match. Missing catalog or identity data leaves Washington prices unchanged.

## National comparison

For 30 units of each of 2,115 products in 669 groups, 925 prices rose, 924 fell and 266 stayed the same. The median absolute change was $1.07. Of 152 changes of at least $100, 102 involved branded products and 50 involved unbranded products. The fixed quantity is for comparison only. Results are unweighted by prescription volume.

## King County comparison

For each of 140 matching products on each of 52 plans in 2027, simulate 12 fills alone with no substitution, no other spending and the engine's default coverage assumptions. Of 7,280 annual estimates, 2,622 rose, 1,224 fell and 3,434 were unchanged. The median absolute change was $0.36, but 679 changed by at least $100. For generic pantoprazole, 30 estimates fell $0.96, 30 rose $0.84 and 44 stayed the same.

Pooling removes small reversals but can also hide large differences. For example, the estimated pre-insurance price of the configured Cialis 5 mg fill rises from $286.63 to $1,620.62. This comparison measures sensitivity to price assumptions. It cannot establish accuracy without actual pharmacy quotes or claims.

## Reproduce

Run `node scripts/rx-strength-pilot.mjs` for national results. Append the path to a hydrated King County data directory (typically `build/wa-site-r2/WA/king/data`) for the annual simulation. Run `node --test tests/rx-strength-pilot.test.mjs tests/national.test.mjs` for the targeted checks.
