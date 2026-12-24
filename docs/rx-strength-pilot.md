# Pricing pills across strengths

Using the December 9, 2026 catalog, generic pantoprazole 20 mg and 40 mg move from $11.28 and $11.13 to $11.20 for 30 tablets. The original estimates use $0.04262 and $0.03760 per tablet. The pilot uses their midpoint, $0.04011, then adds the same $10 dispensing fee.

The pilot takes the median unit price across available strengths, weighting each RxNorm product equally. Only single-ingredient tablets and capsules with multiple matching strengths qualify. Brand, release, form and measurement unit stay separate. Exact product selection still determines formulary rules and cash offers. Washington keeps its configured quantities and only uses the pilot when the survey date and original fill price match. Missing catalog or identity data leaves Washington prices unchanged.

## Hybrid pilot with a 10% cutoff

For each eligible family, compare the highest and lowest displayed prices for 30 pills, including the $10 fee. Compare in cents so a gap of exactly 10% of the lower price qualifies. The threshold stays fixed when the user edits quantity. “All strengths” uses the median unit cost. At or above the cutoff the user can also select individual listed strengths at their original prices.

Of 669 groups, 444 keep individual choices and 225 combine. Across the 646 products in the combined groups, the median absolute change for 30 pills is $0.26. A percentage cutoff can still hide large dollar differences. Ingrezza 40 mg moves from $8,127.59 to $8,764.46.

The King County comparison covers 62 eligible products across 52 plans, with a median absolute annual change of $0.24. None of those 3,224 comparisons changed by $100 or more. These figures only measure the combined groups. Choosing the median for a high-spread group can still change the estimate substantially.

National search uses the original product names as aliases. Shared listings show common tiers where available and flag possible restrictions. The Washington picker combines matching local entries with equal quantities. It marks conflicting coverage as uncertain and omits strength-specific cash offers for the combined entry. The coverage directory and existing exact records remain available. Products without comparable prices retain their existing behavior.

## Original experiment without a cutoff

The following results are from commit `c99e0cb3d` before the hybrid rule.

### National comparison

For 30 units of each of 2,115 products in 669 groups, 925 prices rose, 924 fell and 266 stayed the same. The median absolute change was $1.07. Of 152 changes of at least $100, 102 involved branded products and 50 involved unbranded products. The fixed quantity is for comparison only. Results are unweighted by prescription volume.

### King County comparison

For each of 140 matching products on each of 52 plans in 2027, simulate 12 fills alone with no substitution, no other spending and the engine's default coverage assumptions. Of 7,280 annual estimates, 2,622 rose, 1,224 fell and 3,434 were unchanged. The median absolute change was $0.36, but 679 changed by at least $100. For generic pantoprazole, 30 estimates fell $0.96, 30 rose $0.84 and 44 stayed the same.

Pooling removes small reversals but can also hide large differences. For example, the estimated pre-insurance price of the configured Cialis 5 mg fill rises from $286.63 to $1,620.62. This comparison measures sensitivity to price assumptions. It cannot establish accuracy without actual pharmacy quotes or claims.

## Reproduce

Run `node scripts/rx-strength-pilot.mjs` for national hybrid results. Append the path to a hydrated King County data directory (typically `build/wa-site-r2/WA/king/data`) for the annual simulation. Run `node --test tests/rx-strength-pilot.test.mjs tests/national.test.mjs` for the targeted checks.
