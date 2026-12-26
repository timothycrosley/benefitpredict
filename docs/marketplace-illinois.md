# Illinois 2027 private validation

Run these commands in the project environment with the verified data SSD mounted.
Use a previously validated `scripts.marketplace_illinois` output as `$prior`.
The scripts verify pinned source and prior output hashes and write new directories
under SSD `staging/national-coverage`. The first command reads the cache by
default. Add `--download` for missing BCBSIL documents only.

```sh
python -m scripts.marketplace_illinois_bcbs "$prior"
python -m scripts.marketplace_illinois_calibration "$prior"
```

## Design benefits and geography

The [BCBSIL index](https://www.bcbsil.com/il/documents/individual/summary-plan-il-2027.pdf)
identifies 110 on-exchange summaries. The private audit retains participating
individual and family limits and office visit cost shares for 30 base designs
and 24 cost-sharing reduction designs. The 56 American Indian and Alaska Native
documents are indexed only. For 28 non-catastrophic base designs the
[comparison chart](https://www.bcbsil.com/il/documents/individual/var/2027/comparison-chart-combined-plan-il-2027.pdf)
independently checks 112 limits and 56 office visit terms. Keep the source
documents for conditions, exceptions and coverage details.

All 194 HCSC filings match base designs by issuer and exact filed title after
the documented index corrections. The documents do not establish HIOS identity
on their own. The [issuer brochure](https://www.bcbsil.com/il/documents/individual/brochure-il-2027.pdf)
and [state analysis](https://idoi.illinois.gov/content/dam/soi/en/web/insurance/consumers/documents/2027-analysis-of-illinois-on-exchange.pdf)
support a worklist of 816 PPO and 30 POS plan-county leads. Of these, 135
have unique initial age-21 matches to state-published metal minima.
Kankakee is listed for the POS product but lacks a matching area schedule.
HMO service areas remain unresolved. Verify each plan's service area, ZIP
eligibility and final rates before treating any lead as an offer.

## Pricing diagnostic

The second command compares 517 initial age-21 schedules with the
[CMS annual rate review](https://www.cms.gov/files/zip/urr-puf-2027.zip)
calibrated bases times issuer area factors. It uses only HIOS and area pairs
found in the original schedules. For 454 schedules differences are at most
two cents. Eight MercyCare schedules differ by up to six cents. All 55 Oscar
schedules differ by more than two cents, up to $13.26. For nine unmatched
state minimum observations on pages 14, 16 and 20, exactly one Oscar candidate
per observation falls within one cent after applying the CMS factors. These
remain unresolved. Page 18 tax-credit benchmarks are excluded. Neither script
adds confirmed final premiums or verified county offers.

## County reconciliation and private inventory

Run `python -m scripts.marketplace_illinois_areas` with the pinned IDOI,
CMS and issuer caches. The private review contains 2,270 preliminary
plan-county pairs across 263 IDs. Intersect the 2027 IDOI issuer list on
page 7 with the rating areas for each exact HIOS ID in the initial state
filing. Apply BCBSIL's five-county POS restriction separately. Compare the
result against each issuer-scoped CMS service area and retain the 80
extra combinations excluded by CMS for diagnostics.

The [2027 Ambetter county map](https://www.ambetterhealth.com/en/il/health-plans/coverage-map/)
agrees with the state's 46 counties. Both [Celtic 014](https://api.centene.com/EOC/2027/27833IL014.pdf)
and [Celtic 015](https://api.centene.com/EOC/2027/27833IL015.pdf) direct
members to the issuer website. The [plan directory](https://www.ambetterhealth.com/en/il/2027-brochures/)
warns that plans can vary by county. The 12 Cook IDs and 13 regional IDs
each have both a specific rating-area footprint and a matching preliminary
CMS service area. Unique initial schedule matches to 63 state price examples
are diagnostic. The CMS preliminary rate handoff lacks Celtic schedules.

Call `scripts.marketplace_il_areas.apply(db, folder)` after the existing
filing, issuer grid, design, preliminary area and verified issuer imports.
Use the newly reviewed directory only after pinning its digest. A null
folder resumes the previously pinned review. The admission scope is private
county listings. ZIPs remain unverified. No rates, provider matches or
negotiated prices are admitted by this import.

| Issuer and scope | Additional county listings | Plan-specific benefit links |
|---|---:|---:|
| Celtic, exact -01 issuer summaries | 597 | 597 |
| BCBSIL PPO and POS | 846 | 0 |
| Oscar, exact unconflicted grid and county matches | 50 | 50 |
| Total | 1,493 | 647 |

Preserve the earlier 574 United and MercyCare listings. The hold table
retains 176 BCBSIL HMO pairs because issuer-level geography does not
establish specific HMO network boundaries, and 27 Oscar pairs with
conflicting names. The historical state PUF is a continuity check only.

## Historical HCSC prices on continuing plans

Run `marketplace_il_routes.apply` after the Illinois county review in the private
inventory. It checks the 2026 medical exchange PUF, the retained product index
and local file digests against the prior network and county. The index identifies
products, so these routes remain **inferred**. They establish neither 2027 prices
nor current participation. The prior service counts are independently rebuilt
by county, network, code, role and modifier before excluding Cook County provider
1499 under the retained [CMS termination notice](https://www.cms.gov/files/document/illinois-west-suburban-medical-center-9-15-2026-pdf.pdf).
Provider IDs are county-local. The exclusion changes 37 service counts.

The reviewed scope includes 704 Blue Choice Preferred PPO and 25 MyBlue Plus
POS plan-county pairs across 119 plans. These produce 99,396 historical basket
observations, including 58,965 with at least three provider IDs for a common
role and modifier. Exclude 112 pairs without local evidence and five new-plan
pairs. HMO areas remain on hold. No premium, direct scope or participation
credit is assigned.
