# Portable pricing operations v1

Use the [wire specification](wire.md), [schemas](../schemas/README.md) and [assistance tables](assistance.md) together. Implementations may change internal layout. Compare cents and statuses exactly, ignore object key order, preserve event order and original array indices. No implicit clock or lookup is needed. No input crosses a network during calculation. Do not log household payloads, diagnostic copies of requests or eligibility flags. Conformance logs are for synthetic inputs and approved fixtures only.

## Primitive inputs and outputs

All normalized amounts are integer US cents from 0 to 9007199254740991. Ages are whole years from 0 through 120 and households contain 1 through 99 shoppers. JSON booleans are distinct from numbers. A null band entry is unavailable. Zero is a real rate. An invalid input, overflow or unavailable rate returns an error for a scalar operation. A ranking keeps unpriced plans visible with a null total. A policy year selects an explicit policy independently of the data revision.

* `annual_total` takes monthly_cents, care_cents and months. Multiply the monthly amount by months (1 through 12), then add the entire period's care once. Return total_cents. Do not prorate a claim, deductible or annual out-of-pocket maximum.
* `premium_for` takes premiums_cents, ages and optional tier (zero by default). Return monthly_cents. One rate supports one shopper. A 47-entry band supports one shopper aged at least 18 using index min(age,64) minus 18. A 51-entry band uses index max(14,min(age,64)) minus 14. Sum all ages 21 or older plus the three oldest younger members. Ignore missing prices for unrated children. An eight-entry band uses the explicit tier. In comparisons derive the tier using A = count aged 21 or older and K = min(3, total people minus max(A,1)). Above two adults the tier is unknown. For two adults use index 1 if K is zero, otherwise 4 + K. With fewer adults use 0 if K is zero, otherwise 1 + K. No smoking load is inferred.
* `cost_share` takes allowed_cents L, remaining_cents R, room_cents M, deductible flag and exactly one of copay_cents C or coinsurance fraction F in [0,1]. With a copay, days defaults to 1 and must be positive. Otherwise use days=1. Deductible D is min(L,R,M) if enabled, zero otherwise. Copay is min(L−D,M−D,C × days). For coinsurance use binary64 dollar operations in this order. Let d = D/100, s = (L/100 − d) × F and r = M/100 − d. Compute nearest integer to (d + min(s,r) + 2⁻⁵²) × 100 with positive ties up. Subtract D and clamp the resulting coinsurance to [0,min(M−D,L−D)]. The absent share is zero. Owed equals D plus the two shares. The plan pays L minus owed. Limited is true when room trimmed the deductible or the share before rounding. A plan's additional annual copay cap can also trim a share. See wire.md for ledger posting.

## From raw schedules to terms

The release adapter checks state, year, county and rate area before creating the request. For a ZIP map choose the full five-character key before its first three characters. Plan-specific ZIP lists further restrict inclusion. National variant keys select replacements over the base schedule. A national ded or max array of length one is shared. With two entries the order is medical then pharmacy. Family pairs carry the individual limit within the family before the full household limit. A separate rxSublimit is nested within spending room, with twice the self amount for families. Prior usage reduces applicable balances without going below zero.

| Service key | National benefit row | WA rule |
| --- | --- | --- |
| pcp, specialist | Primary care, Specialist | same key |
| preventive | Eligible preventive care | zero for confirmed preventive care |
| urgent, er | Urgent care, Emergency room | same key |
| lab, imaging, xray | Lab tests, Imaging, X-rays | same key |
| mental, pt | Outpatient mental health, Rehabilitative PT and OT | same key |
| chiro, acupuncture | Chiropractic care, Acupuncture | same key |
| inpatient, dme | Inpatient hospital stay, Medical equipment | same key |
| surgery, facility | Outpatient surgery professional fee, Outpatient facility fee | same key |
| rx_generic | Generic drugs | rx1 |
| rx_preferred, rx_specialty | Preferred brand drugs, Specialty drugs | specify the verified WA rx tier directly |

Additional exact benefit-row keys are accepted when present. A code identifies a price, never the benefit by itself. The caller must verify tier, service and all separately billed components. The wire specification defines WA hospital overrides, combined emergency fees, separate facility amounts and confirmed uncovered care. National rows ending in “ drugs” use pharmacy buckets. Washington rx rows use pharmacy buckets when a separate deductible applies. A WA visit cap is consumed per member and service, then the first available shared first-visit offer matching the row is used. Next apply confirmed insulin or the regular copay or fractional coinsurance from the selected rule. WA prices originate in dollars. A Washington first offer waives deductible. The ordinary rule uses the ded flag.

National terms recognize No Charge, a dollar copay, or a percentage optionally followed by Coinsurance, each optionally after deductible. A combined string with one No Charge part reduces to the other component only if both have the same deductible qualifier. An “up to” share ceiling applies above the deductible. A “total cap” constrains the entire event. Compound charges and ambiguous exclusions can be unresolved.

National visit counters start at zero per member. Quantity limits in visits per year or benefit period share the named pool where supplied. Apply service-specific initialCopays [count, dollars] before freeVisits. Shared free visits or primary visits consume a primary pool, other free visits a mental pool. Also consume the household familyVisitLimit when available. If creditOfficeCopays applies, paid shares may reduce remaining deductible. Otherwise apply the design's early visit rule to the eligible service group. The firstPrimaryCopay and earlyCopay schedules apply to the first three visits. beforeDeductibleVisits or primaryAllowance waives the deductible for the indicated count, optionally crediting early copays. introVisits uses $5 for the first three, Bronze adds the deductible after three and Catastrophic waives the first three common visits. Count in claim order. For annualCopayCaps consume only the share above the deductible for each service and member. Unsupported quantity units, excluded amounts and uncertain limits require confirmation.

## Failure and extension rules

A binding must surface native load failures, traps and malformed responses separately from a domain result. Reject inconsistent schema versions. Preserve monetary nulls and per-plan issues. Treat known prefix claims as explanations only when later events are unresolved. Input validation precedes mutation. No eligibility or price is implied by an empty list.

For a new state, supply the release manifest and county and rating map in the data adapter, update state/FIPS validation and schemas, and verify real single and household filings. For a year add a sourced manifest and tables, validate effective dates and bands, implement explicit year selection and repeat threshold comparisons. For a benefit rule first record a minimal public or synthetic case with hand-calculated components and counter behavior, define its precedence and exceptions, implement it once in the Rust schedule interpreter, then run all adapters. Never reuse a prior year's rates or legal parameters solely to make a fixture pass.
