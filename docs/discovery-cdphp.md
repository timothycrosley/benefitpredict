# CDPHP New York 94788, 2027 scope, December 25, 2026

Hold 378 county links from the older footprint pending independent validation.
Keep 265 current adult plan-county links for review. The four child-only plans
with 48 links need separate premium and eligibility checks before counting.
Nothing has been changed in an integrated release.

## Scope

The [preliminary CMS 2027 Plan Finder](https://downloads.cms.gov/files/2026-10-20-synthesis.zip)
lists 27 individual medical plans for January 1 through December 31,
available both on and off exchange. All use product 94788NY028, HMO network
NYN002. Compare the carrier's [2027 individual contracts](https://www.cdphp.com/contracts/individual-contracts-2027).
Each of the ten PDFs identifies the CDPHP HMO Network on page 1 and
enumerates service-area counties on page 9. The 2027 designation comes from
the carrier index and document paths. The contracts cover design families.
Nine PDF titles name one matching ID each. The standard HDHMO 60 PDF title
instead references 94788NY0280059, plan 40. Keep this title conflict explicit.
Use the CMS plan roster, design number and adult/child scope for the links.

* NYS002 has Albany, Columbia, Dutchess, Greene, Orange, Rensselaer, Saratoga,
  Schenectady, Schoharie, Ulster, Warren and Washington. All nine ordinary and
  child contracts agree. Remove from consideration 17 older counties on each
  of 22 non-child IDs. The eight adult-only IDs link to separate child-only
  options 0080, 0081, 0082 and 0153 within the same product.
* NYS003 covers only Schoharie for [catastrophic 94788NY0280047](https://www.cdphp.com/-/media/files/exchange/contracts/individual-2027/catastrophic/catastrophic-hdhmo-50.pdf).
  Hold Clinton, Herkimer, Montgomery and Otsego. Apply catastrophic eligibility.
* No partial counties. The carrier's [shopping page](https://www.cdphp.com/members/health-plan/individual-insurance-plans/how-to-buy)
  still lists additional regions in the body, in conflict with the 2027
  contracts and linked [Albany](https://www.cdphp.com/-/media/files/members/individual-plans/2027/individual-commercial-rate-sheets-albany.pdf)
  and [Mid-Hudson](https://www.cdphp.com/-/media/files/members/individual-plans/2027/individual-commercial-rate-sheets-mid-hudson.pdf)
  rate sheets. Both rate sheets carry a pending approval warning. Their 11
  designs per region each have four ordinary and two extended dependent rates.
  All 132 values agree with the earlier DFS-derived local rate set. Treat them
  only as independent controls. No extrapolation to child or catastrophic rates.

## Pricing leads only

The [company overview](https://www.cdphp.com/about-us/cdphp-company-overview)
associates HMO with CDPHP, PPO and EPO with UBI and self-insured administration
with CDPHN. The [December disclosure page](https://www.cdphp.com/interoperability/machine-readable-pricing-data-files)
links three schedules, all internally dated November 1. The 8 KiB header
checks establish three distinct plan names but no HIOS or market identifier.
Only the CDPHP schedule merits further individual HMO review. Other CDPHP lines
still share the legal entity. No exact schedule attribution is supported.

From the existing office reference lookup in the 12 qualifying counties,
10 contain records, with 129 county-code combinations with at least one
organization name showing a single fee and 56 with at least three such names.
This file has no billing IDs. Organization names are counts for prioritizing
checks, not authenticated provider matches. Require exact provider identity,
HMO participation, 2027 dates and schedule scope before any assignment.
No new fee amounts or plan-specific coverage are counted.

## Reproduction

Use the ignored `build/discovery-cdphp` folder, the exact retained archive
and local inputs, the downloaded resources named by the scripts' source keys,
Python 3.14 and Poppler. The outputs embed links and digests. Prior checksum
verification of archived rates is reused without rehashing multi-GB files.
The proof validates the two uncompressed CMS member digests. The national
archive digest is from the shared Plan Finder manifest.

```sh
python -B -m unittest tests.test_discovery_cdphp
python -B -m scripts.discovery_cdphp > build/discovery-cdphp/proof.json
python -B -m scripts.discovery_cdphp_rates > build/discovery-cdphp/rates.json
```

Proof arrays `retained`, `held` and `child_only` use (plan_id, county).
Read `plans[plan_id]`, `areas[area]` and `contracts[contract]`.
Rates use (region, base) for controls with a separate extended ID.
`held_office_names` is an independent county to code to count map.
