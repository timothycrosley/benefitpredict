# Virginia 2027 research and Oscar plan designs

Checked December 25, 2026. The scripts operate offline. Use the isolated discovery
checkout with retained documents and the project Python environment. `pdftotext`,
`zstdcat`, DuckDB and pdfplumber are required. Choose fresh output paths under
ignored `build/`. No script updates an enrollment catalog or publishes prices.

## Oscar exchange designs in Virginia and Illinois

The [Oscar broker page](https://www.hioscar.com/brokers/plans) links the 2027
plan grids and network summaries. Save that page as `oscar.html`, and the
[December medical index](https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/20261201_oscar_index.json)
as `index.json`. For each state, save the linked 2027 Plan Grid (+CSRs) and
Network Overview as `grid.pdf` and `network.pdf`. Save the [Virginia forms](https://www.hioscar.com/forms/2027/va)
or [Illinois forms](https://www.hioscar.com/forms/2027/il) as `forms.html` and
the linked on-exchange evidence of coverage as `eoc.pdf`. Put Virginia inputs
in the root of the ignored input directory and Illinois inputs in its `il/`
subdirectory. The review checks document hashes, exact summary link IDs and
the state-specific network. The stated retrieval date pertains to these files.

| Issuer | Product | Area | Base plans | Plan and county rows |
| --- | --- | --- | ---: | ---: |
| 25922 | 25922VA001 | Virginia | 13 | 481 |
| 11574 | 11574IL001 | Chicago Choice | 11 | 66 |
| 11574 | 11574IL002 | Chicago Select | 11 | 11 |

Page 36 of the [Virginia contract](https://d3ul0st9g52g6o.cloudfront.net/2027/VA/eoc/VA_IVLStandard_OnEx_2027.pdf)
lists 37 Virginia counties and independent cities. The Illinois review used only
the initial filing's rating areas and the regulator's six-county issuer footprint.
The price revision precludes copying the initial rates. All 558 HIOS and FIPS
pairs agree with the [preliminary CMS Plan Finder extract](https://downloads.cms.gov/files/2026-10-20-synthesis.zip).
The carrier and CMS names match ignoring case, including the seven Illinois
names that differ from the first filing. Count the county rows once. The 28
Virginia and 52 Illinois designs have separate variant IDs. Variants 04, 05
and 06 represent reduced cost sharing for Silver plans. Plan-level eligibility
and ZIP boundaries come from the separate area review.

## Virginia rate audit

The [Virginia SCC approval](https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/ratedataandmap2027.pdf)
gives filing identifiers, areas and average changes. Save it as `approval.pdf`.
The [CMS URR archive](https://www.cms.gov/files/zip/urr-puf-2027.zip) covers 85
plans in scope. Plan Finder contains 73 of those and 4,986 plan and county
pairs. There are 709 additional pairs beyond the earlier Virginia review.
Retain the 106 partial-county restrictions. The 497 plan and rating area
schedules include 25,347 monthly age cells. Dollar estimates reconstructed
from rounded URR terms disagree with the schedules by up to 65 cents.
Rely on the recorded provenance of each source when interpreting those amounts.

For the remaining 12 plans, the [CareFirst directory](https://individual.carefirst.com/carefirst-resources/machine-readable/Plans.json)
links benefit summaries by ID. Save the four documents listed by `CF_LINKS`
in `cf/` using the exact filenames in `discovery_va_audit.py`. Two summary
links returned HTTP 412 and the pricing page required a CAPTCHA. The
[Virginia plan page](https://individual.carefirst.com/individuals-families/plans-coverage/medical/individual-family-medical-plans-va.page)
restricts parts of Fairfax and Prince William to the east of Route 123.
It omits Loudoun and Falls Church. Hold these geography questions, the four
Silver rates missing from the carrier guide and the maximum out-of-pocket
difference on 40308VA0240007 ($8,500 online versus $8,550 in the guide).

## Local historical prices

Each row of `opportunities.csv` uses a 2027 base HIOS ID and five-digit county
FIPS. Network and area codes are local to the issuer. The manifest records
index dates separately from rate dates and retains hashes and exact source URLs.
These are historical leads. No 2027 provider participation is verified.

* [Sentara](https://mrfproddestinationdata.blob.core.windows.net/sentara-mrf-output/2026-12-01_Sentara-INN_index.json)
  has 1,164 possible continuing rows. December prices are fee schedules.
  The issuer also uses alternate labels for some IDs. Check those manually.
* [Kaiser Mid-Atlantic](https://healthy.kaiserpermanente.org/pricing/innetwork/ma/2026-12-01_KFHP-MA_index.json)
  has 156 possible continuing rows including 48 partial counties. The index
  dates to November 17 and the rates to November 1. Hold 95185VA0530025.
* Oscar has a product-level link for 56 continuing and 126 new rows.
* [Optimum Choice](https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_Optimum-Choice-Inc-_index.json)
  has 140 possible rows limited to inpatient admissions. Retain the trailing
  hyphen before the underscore. The other filename points to Maryland. The
  December URL has January 1 index metadata. Use only the Virginia provider
  network entry for products 24251VA006 and 24251VA007.

The second review excludes ambiguous organization names in both practice
samples and the local release. This removed 21 candidate comparisons, including
two organizations with the same displayed name in county 51087 and different
amounts for code 20610. All remaining 18,033 matched sample amounts agree.
The separate 147 hospital amounts match by DRG, organization identifier and
NPI. Neither comparison establishes new participation.

## Reproduce

The Virginia and Illinois staging directories belong to the primary team.
Use them read-only. The CMS area and rate extracts must be from the same
vintage. The commands below assume those inputs are already in place.

```sh
root=/mnt/benefitpredict
input=build/discovery-va
old="$root/staging/national-coverage"
areas=build/discovery-ky/rbis
prices=$BP_REFERENCE_BUILD/pricecheck19/sources.csv
hospital="$root/reports/national-discovery/admission-links-3i9iwul7/hospitals/9900642365c259e8031c3c367c324f094c6d05af8bcbca92670ed5eddb5ff185.parquet"
python3 -B -m scripts.discovery_va VA "$input" "$old/va2027-kicuioo2" "$input/va-review.json" --retrieved 2026-12-25
python3 -B -m scripts.discovery_va IL "$input" "$old/il2027-c4nqcpak" "$input/il-review.json" --retrieved 2026-12-25
python3 -B -m scripts.discovery_va_audit "$input" "$areas" build/discovery-rates "$old/va2027-kicuioo2" \
    "$root/raw/parity20/urr2027.zip" "$input/rate-review.json"
python3 -B -m scripts.discovery_va_routes "$root" "$input/optimum-_index.json" "$prices" "$areas" \
    "$hospital" "$input/routes-review"
python3 -B -m unittest discover -s tests -p test_discovery_va.py
```
