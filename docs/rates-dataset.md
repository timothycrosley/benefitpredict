# BenefitPredict US health plan data

Compare Marketplace plan terms, look up insurer-disclosed amounts and find Medicaid plan documents. This release covers all 50 states and DC. Available plan years, billing codes and local pricing evidence vary by market.

| Start here | Files | Snapshot |
| --- | --- | --- |
| Washington | [WA](https://huggingface.co/datasets/benefitpredict/rates/tree/main/WA) has its own statewide code lookup and plan tables. The original viewer configurations `prices`, `providers` and `plans` still open these tables. | December 16, 2026 |
| Other 49 states and DC | Open a two-letter directory such as [TX](https://huggingface.co/datasets/benefitpredict/rates/tree/main/TX). In the viewer, choose the state and table together, such as [tx_prices](https://huggingface.co/datasets/benefitpredict/rates/viewer/tx_prices/train), `tx_plans`, `tx_providers` or `tx_catalog`. | December 20, 2026 |
| Medicaid references outside Washington | [JSON directory](https://huggingface.co/datasets/benefitpredict/rates/resolve/main/medicaid/directory.json) and [Parquet directory](https://huggingface.co/datasets/benefitpredict/rates/resolve/main/medicaid/directory.parquet) | December 20, 2026 |

## Marketplace coverage outside Washington

The files cover 3,104 county or equivalent areas across 50 markets. The 2027 catalogs contain 123,693 county and plan combinations. Of those, 57,407 have at least one local price with an accepted network link. That includes inferred links. Another 35,948 lack an accepted network link and 30,338 have a link without a qualifying local price. An absent price is unknown. These counts do not measure enrollment or guarantee a price for a particular service.

- CT, IL, KY, MA, ME, MN, NM and VA have only 2026 catalogs in this release.
- DC, MD and VT have 2027 plan rows but no matching 2027 local price evidence. Their tables include historical evidence.
- The other 39 markets have some 2027 price evidence. Across all available years, the 50 markets range from 114 to 17,249 distinct billing codes. New Jersey has prices in only one county.

### December 23 expansion

All 51 markets together contain 20,742 distinct billing codes and 548,324,303 practice price rows across all available years. Each code is counted once nationwide. A row can contain multiple amounts. The new processing applies Washington’s specialty and setting rules beyond the household estimator examples, keeping the December 20 plan offerings and Washington’s December 16 tables unchanged. Look up individual codes rather than treating different codes in a category as interchangeable.

[View pricing coverage by market](https://github.com/timothycrosley/benefitpredict/blob/main/docs/pricing-breadth.md), including the number of codes linked to at least one 2027 plan. A statewide count does not imply that a particular plan, county or provider has those prices.

### Joining the tables

Keep every join within one market and revision. In the paths below, replace `TX` with another two-letter code outside Washington. County values are five-character FIPS strings. Keep leading zeros in county and billing codes.

| File | Contents |
| --- | --- |
| [TX/plans.parquet](https://huggingface.co/datasets/benefitpredict/rates/resolve/main/TX/plans.parquet) | Plan offerings by county, year and plan ID. The network and evidence fields describe the pricing link. Keep ZIP restrictions from the catalog. |
| [TX/catalog.parquet](https://huggingface.co/datasets/benefitpredict/rates/resolve/main/TX/catalog.parquet) | Use catalog and zero-based ordinal from the plan table to retrieve `plan_json`. Verify plan ID and year. Monthly premiums are in cents and benefit amounts are in dollars. |
| [TX/counties.json](https://huggingface.co/datasets/benefitpredict/rates/resolve/main/TX/counties.json) | County names, rating areas and catalog metadata, including applicable ZIP limits. |
| [TX/prices.parquet](https://huggingface.co/datasets/benefitpredict/rates/resolve/main/TX/prices.parquet) | Individual billing units by code, network, county and provider ID. The `cents` array holds distinct amounts. Keep basis, role and modifier separate. The snapshot is a disclosure date. Sources are file digests. |
| [TX/providers.parquet](https://huggingface.co/datasets/benefitpredict/rates/resolve/main/TX/providers.parquet) | Practice labels and cities. Join on county and provider ID. A provider ID is local to this market and release. |
| [TX/snapshot.json](https://huggingface.co/datasets/benefitpredict/rates/resolve/main/TX/snapshot.json) | Row counts and SHA-256 digests for the state price tables and notes. |

For example, use DuckDB to inspect exact links in Harris County. Remove the evidence filter to include inferred links and keep the evidence column in your results.

```sql
SELECT DISTINCT p.plan_id, p.evidence, v.provider, r.network, r.basis, r.role,
       r.modifier, r.snapshot, unnest(r.cents) / 100.0 AS usd
FROM read_parquet('hf://datasets/benefitpredict/rates/TX/plans.parquet') p
JOIN read_parquet('hf://datasets/benefitpredict/rates/TX/prices.parquet') r
  USING (county, network)
JOIN read_parquet('hf://datasets/benefitpredict/rates/TX/providers.parquet') v
  USING (county, provider_id)
WHERE p.year = 2027 AND p.county = '48201'
  AND p.evidence = 'exact' AND r.code = '99213'
ORDER BY p.plan_id, usd
LIMIT 20
```

An `exact` link identifies a plan in the source inventory. A `network-name match` or `inferred county schedule` is an inference. A shared file may have unverified provider scope. Practice summaries include negotiated rates, fee schedules and derived amounts. They do not establish a complete visit cost, a patient bill or a provider's participation. Confirm terms and availability with the insurer.

The [catalog index](https://huggingface.co/datasets/benefitpredict/rates/resolve/main/marketplace/index.json) records catalog hashes and years. The [website manifest](https://huggingface.co/datasets/benefitpredict/rates/resolve/main/marketplace/bundle.json) identifies the related compressed website files under `https://data.benefitpredict.org/`. Use the state folders here for Parquet downloads. Pin a repository revision to reproduce a result.

## Medicaid document directory

The directory covers the same 50 non-Washington markets. It lists 253 plan entries and 979 document references. During review, 364 references were unresolved. Each Parquet row holds a state code and a JSON directory string. The JSON file includes the review scope. Historical references do not establish current benefits, availability or eligibility. Confirm details with the state program.

## Sources and terms

Sources include insurer Transparency in Coverage disclosures, CMS Marketplace public use files, state exchange catalogs, the December CMS NPPES registry, Census geographic relationships and state Medicaid and plan publications. County assignments are approximate. Ambiguous ZIP areas were excluded from local pricing evidence.

BenefitPredict's own labels and data structure are licensed under CC BY 4.0. Underlying material retains its source terms. CPT is a registered trademark of the American Medical Association.
