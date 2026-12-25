# Texas 29418 office rate review

Reviewed December 25, 2026 against the [Centene disclosure](https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-02_centene-management-company-llc_ambetter-tx_in-network.json).
Its filename says December 2. The retained header says December 7.
All typed rows have the same 12/31/9999 sentinel. Neither the filename nor
the sentinel resolves precedence or proves 2027 prices.

With Python 3.14 and DuckDB, use the following modules in sequence with
`python -B -m scripts.MODULE`. Verify storage and coordinate any large
replay first. Reuse matching private outputs in build/discovery-census.
These tools use exclusive creation and fixed inputs.

1. discovery_tx_dac projects 503 NPI, state and ZIP combinations in a
   single pass over the pinned CMS clinician file. The frozen result has
   565 rows covering 394 NPIs.
2. discovery_tx_ranges checks addresses against the public Census files
   described in [the street review](discovery-tiger.md). It requires a
   matching office role, business name and consistent suite. Preserve
   [clinic setting exclusions](discovery-tx-offices.md).
3. discovery_tx_conflicts verifies the typed input hashes and 1,024-byte
   raw prefix. For each professional CPT row without modifiers and with
   place of service 11 or an unspecified place, test for other schedules
   before choosing a unique term. Include codes in mixed groups. Of
   2,290 clinician and code combinations, 1,021 have a competing Exchange
   TX schedule at the same biller and 849 have different amounts.
   Requiring the same NPI as well gives 561 and 322 respectively.
4. discovery_tx_extra vetoes all network labels for the same biller and
   all billers for the same clinician. This holds 1,056 combinations.
   Twelve rows at four more offices pass the street and peer screens.
   No generalization to other practitioners, services or plan years.

All ten 99213 leads share five overlapping schedules. Provider group
3639 and rate group 29279 compete with 608/28944, 2027/28172,
2466/29420 and 3635/29207. Sibling rows include other settings or
modifiers. Discarding their entire groups first creates false uniqueness.
Two further direct conflicts outside the Exchange TX label are already
held within that label. Retain age, setting, clinical capability and
raw condition checks before any price association. No new credit.

For the Kentucky and Georgia comparison, discovery_centene_supplement
uses the existing primary indices 16, 21 and 152 and skips repeated
index 270. Check the original pinned disclosure before replay. Keep
the Boyd and Greenup boundary disagreement unresolved.
