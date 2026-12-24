# Pricing pills across strengths

Using the December 9, 2026 catalog, generic pantoprazole 20 mg and 40 mg move from $11.28 and $11.13 to $11.20 for 30 tablets. The original estimates use $0.04262 and $0.03760 per tablet. The pilot uses their midpoint, $0.04011, then adds the same $10 dispensing fee.

## Hybrid pricing

For each eligible family, compare the lowest and highest displayed prices for 30 pills, including the $10 fee. Offer separate strengths for a difference of **at least 10% of the lower price or at least $10**. Both boundaries are inclusive. The test stays fixed when the user edits quantity. Brand, formulation, release and measurement unit stay separate. Only single-ingredient tablets and capsules qualify.

“All strengths” comes first and uses the median unit cost. Exact selections use the original product price. Keep exact options when coverage differs, a list is incomplete, or Washington has strength-specific cash offers. A shared tier can include different quantity limits. Users can check the exact restrictions by selecting their strength.

Of 669 national groups, 456 qualify for separate prices and 213 fall below both cutoffs. Across the 609 products in those 213 groups the median absolute change for 30 pills is $0.24. Local formulary differences can expose additional choices. Ingrezza and Absorica now qualify for separate prices.

Washington preserves its exact entries and only offers an aggregate for multiple comparable local listings. The King County catalog contains two such groups, generic pantoprazole and branded Protonix. The four products across 52 plans give 208 comparisons of 12 fills alone with no substitution. The median absolute annual difference is $10.20 overall and $0.84 for the generic. These simulations compare the combined estimate with exact selections, without claims or pharmacy quotes to determine accuracy.

The Pages build pins the national release on Washington county pages. The offline download includes its catalog and module dependencies. If the catalog is unavailable, matching local entries can still supply the combined ID and a median of their rounded fill prices. This fallback may differ by a cent from the median calculated before rounding.

## Original experiment without a cutoff

The following results are from commit `c99e0cb3d` before the hybrid rule.

### National comparison

For 30 units of each of 2,115 products in 669 groups, 925 prices rose, 924 fell and 266 stayed the same. The median absolute change was $1.07. Of 152 changes of at least $100, 102 involved branded products and 50 involved unbranded products. The fixed quantity is for comparison only. Results are unweighted by prescription volume.

### King County comparison

For each of 140 matching products on each of 52 plans in 2027, simulate 12 fills alone with no substitution, no other spending and the engine's default coverage assumptions. Of 7,280 annual estimates, 2,622 rose, 1,224 fell and 3,434 were unchanged. The median absolute change was $0.36, but 679 changed by at least $100. For generic pantoprazole, 30 estimates fell $0.96, 30 rose $0.84 and 44 stayed the same.

Pooling removes small reversals but can also hide large differences. For example, the estimated pre-insurance price of the configured Cialis 5 mg fill rises from $286.63 to $1,620.62. This comparison measures sensitivity to price assumptions. It cannot establish accuracy without actual pharmacy quotes or claims.

## Reproduce

Run `node scripts/rx-strength-pilot.mjs` for national hybrid results. Append the path to a hydrated King County data directory (typically `build/wa-site-r2/WA/king/data`) for the annual simulation. Run `node --test tests/rx-strength-pilot.test.mjs tests/national.test.mjs` for the targeted checks.
