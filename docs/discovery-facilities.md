# Georgia facility, Iowa network and Nevada plan identity reviews

Review date December 25, 2026. Each CSV uses the five-digit county FIPS and
the 14-character base plan HIOS ID. Keep the year, issuer and state attached.
No output changes enrollment data, confirms 2027 negotiated prices or
establishes that a provider currently performs a service.

## Georgia

The Georgia study checks historical institutional rates in the retained
disclosure against normalized amounts by network, organization tax ID, NPI,
code, POS and cents. Only organizations with a matching current individual
plan directory record are eligible. The comparisons reject conflicting amounts
and ambiguous site matches. They retain aggregate service counts without NPI,
tax ID or patient records. The baseline is the earlier candidate basket.
Reconcile against the latest combined inventory before counting changes.

* CareSource 60224 has 57 previously empty pairs out of 95 possible matches.
  These are **home health agency fee schedules** with a blank place of service.
  The [December directory](https://www.caresource.com/vendor/ga/data/20261212/providers_GA_20261212.json)
  must show PREFERRED and the exact 2027 HIOS ID. Match active NPPES home
  health taxonomy, city and ZIP, then match street including suite and phone
  to one [CMS agency](https://data.cms.gov/provider-data/dataset/6jpm-sxkc)
  explicitly offering the relevant therapy. Keep the agency office county
  separate from the service territory. The [product index](https://www.caresource.com/rest/cs/data/1.0/tic/)
  links two Georgia products. All ten members of the [specific archive](https://www.caresource.com/vendor/tic/data/caresource_HIXGA_specific_in-network-rates.zip)
  carry a single historical 03 variant header dated September 22. Their
  Georgia medical label and 77 source amount matches support investigation.
  Exclude the Ohio-header archive and malformed three-digit code types.
* Alliant 83761 has 17 previously empty pairs among 110 with prior explicit
  exchange IDs. The [index](https://alliantplans.com/json/pt/2026-11-28_alliant-health-plans_index_nlc.json)
  must list the 01 variant and the [November 8 file](https://alliantplans.com/json/pt/2026-11-08_alliant-health-plans_in-network-rates-individual_hoa.json)
  must name Alliant Health Plans. The [December directory](https://www.alliantplans.com/json/ProvidersGA.json)
  must identify a hospital by NPI, address and exact 2027 PREFERRED plan.
  The prior hospital-county review supplies independently matched CMS facility
  addresses. Keep the file’s “both” setting. Only institutional MS-DRGs that
  include POS 21 qualify, including 21,51,61. The source confirms 113 matched
  amounts. Hold 18 rows without exact index IDs and exclude separate Vitruvian
  products. Recheck applicability before any transfer to a 2027 plan.

The private manifests preserve directory URLs, source dates, digests and the
CMS API query for the 105 Georgia home health agency records. Save its response
as `hh.json`. Use the CMS query exactly as supplied in `HH_API`.

## Wellmark Iowa

[CMS plans](https://download.cms.gov/marketplace-puf/2027/plan-attributes-puf.zip),
[networks](https://download.cms.gov/marketplace-puf/2027/network-puf.zip) and
[service areas](https://download.cms.gov/marketplace-puf/2027/service-area-puf.zip)
show one product, 25896IA037, with two networks. Separate statewide IAN001
from IAN002, the 23-county UnityPoint network. The [statewide outline](https://digital-assets.wellmark.com/adobe/assets/urn:aaid:aem:c6592fc3-013c-4550-8b3d-dabdbb4353c8/original/as/m9319149-py27-ooc-wellmark-blue-hmo-A.pdf)
and [UnityPoint outline](https://digital-assets.wellmark.com/adobe/assets/urn:aaid:aem:2ab98957-83e9-4eae-8797-821016e03dbb/original/as/m3822019-py27-ooc-wellmark-blue-hmo-unitypoint-health-A.pdf) are the exact PUF-linked documents.
Save them as `hmo.pdf` and `uph.pdf`. The [December index](https://mrf.healthsparq.com/wmrk-egress.nophi.kyruushsq.com/prd/mrf/WMRK_I/WELLMARK/2026-12-01/tableOfContents/2026-12-01_WELLMARK_index.json.gz)
requires two separate files. Keep only 1,036 provider groups matching the HMO
label in PLAN1 and 454 matching UnityPoint in PLAN9. Drop 2,072 POS or Avesis
groups in PLAN1. Name and product alone cannot separate these rosters.

The reviewed site already had 755 of the 762 plan and county combinations.
The comparison requires both quartile amounts for a service within the same
county, network, code and price basis. It confirms 525 IAN001 and 57 IAN002
pairs at this level. The 7,227 service matches include 444 negotiated and
6,783 fee schedule observations. Remaining summary amounts can reflect group
medians or unresolved county geography. No local file supports Worth County
in this review. Previous directory URL attempts returned HTTP 403.

## Nevada

Use the [Nevada Division of Insurance search](https://di.nv.gov/nv/r/doi/insurance-rates/health-insurance-rates)
for individual, on-exchange SilverSummit Healthplan, Inc. at age 21, plan year
2027, all counties. The 612-row public report contains 102 Battle Born rows.
The collector opens only the 42 detail links corresponding to the disputed
21 pairs. The plan ID appears on the detail page. The search results alone
cannot distinguish same-name plans. Each pair has two separate approved
record numbers. Both IDs, county and age-21 rates must agree. The export
omits signed navigation and session data.

The proper products are 45142NV010 for Clark and Nye, 45142NV011 for Washoe
and 45142NV012 for Carson City, Douglas, Lyon and Storey. Each has one Bronze,
one Silver and one Gold plan. Replacing the prior 013 IDs on these 21 listings
does not add listings. Verify replacement benefit, network and document URLs
independently. The off-exchange 00 summary is unsuitable as exchange evidence.

## Reproduction

Use fresh private output paths. The following commands read the existing
inputs in this discovery worktree and the verified data volume. They use
Python 3.14, DuckDB, ijson and Poppler. Only the Nevada collector needs a
network connection, Playwright and its browser. A saved age-21 file also
works with the offline checker.

```sh
root=/mnt/benefitpredict
cache="$BP_REFERENCE_BUILD"
for issuer in 60224 83761
do
  python3 -B -m scripts.discovery_ga_facilities "$issuer" "$root" \
    "$root/reports/national-discovery/hospital-counties-vsna9bvi" "$root/reports/basket-5nklk3w3" \
    "$cache/pricecheck19/sources.csv" "$cache/parity20/manifest.csv" \
    build/discovery-ga-facilities/hh.json "build/discovery-ga-facilities/$issuer-review"
done
python3 -B -m scripts.discovery_wellmark "$root" site/us build/discovery-wellmark build/discovery-wellmark/check
mkdir -p build/discovery-nvdoi
node scripts/discovery_nvdoi.cjs build/discovery-nvdoi/report.json
python3 -B -m scripts.discovery_nvdoi build/discovery-nvdoi/report.json \
    build/discovery-nv/review/exceptions.json site/us/data build/discovery-nvdoi/check
python3 -B -m unittest discover -s tests -p test_discovery_facilities.py
```
