# Preliminary 2027 Plan Finder service areas

The [CMS Plan Finder page](https://www.cms.gov/marketplace/resources/data/healthcaregov-plan-finder-data)
links the [Q1 preliminary archive](https://downloads.cms.gov/files/2026-10-20-synthesis.zip).
The December 25, 2026 retrieval has SHA-256
`6852b4888639f26b078af712da05c22c9527eddc25dfe416fa5fbb13d1925887`.
This is an October submission snapshot. Later withdrawals and state exchange
evidence take precedence. An RBIS published indicator can coexist with issuer
or system validation. Keep these records private and preliminary.

Run offline from this discovery checkout, using the shared verified archive.
Use a fresh ignored output directory. Omit both Kentucky flags to reproduce
the 11-state metadata handoff alone. The optional county and premium checks
use the other coordinator's read-only filing review and our own rate extract.

```sh
python3 -B -m scripts.discovery_ky \
  /mnt/benefitpredict/raw/national-discovery/2026-10-20-synthesis.zip \
  build/discovery-ky/rbis-review \
  --kentucky-filings /mnt/benefitpredict/staging/national-coverage/ky-urr-phzhqn0g/filings.json \
  --kentucky-rates build/discovery-rates/rates.csv
python3 -B -m unittest discover -s tests -p test_discovery_ky.py
```

Inside `2026-10-20-RBIS.zip` the importer reads the dated INSURANCE_PLAN,
ISSUER_SERVICE_AREA and STATE_RATING_AREA members. Select individual medical
plans, full calendar year, on-exchange or both, explicit published indicator
and recognized lifecycle. Match the plan's service area **within its issuer**
and preserve the issuer with its network ID. Use the rating table to resolve
county names and check rating IDs against local geography. Exclude former
Bedford city from Virginia statewide expansion. Massachusetts uses the
separate ZIP3 rating table. Never infer a premium area from its county alone.

* `plans.csv` keys on state, year and 14-character HIOS ID.
* `offerings.csv` adds five-digit county FIPS. A partial county requires a
  matching ZIP from its space-separated list. RBIS repeats an area-wide ZIP
  list on every county, including full counties. For Virginia, match the exact
  ZIP multiset to the county splits in the [state participation guide](https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/carrier-and-area-list-2027.pdf).
  Pennsylvania's two affected areas each have only one partial county.
* `held.csv` separates 15 [withdrawn Maine CHO plans](https://www.coverme.gov/cho)
  and two unpublished New Jersey plans. `manifest.json` records hashes and counts.
  Reconcile all IDs against filings and subsequent state evidence before use.

| Market | Preliminary plans | Plan and county pairs | ZIP-limited pairs |
| --- | ---: | ---: | ---: |
| Kentucky | 84 | 4,632 | 0 |
| Illinois | 263 | 2,270 | 0 |
| Virginia | 73 | 4,986 | 106 |
| Maine | 24 | 128 | 0 |

The seven comparison states add 552 plans and 7,103 county pairs to this
audit only. They overlap existing work. None of these counts measure prices
for medical services, provider participation or integration.

## Kentucky checks

The 84 IDs exactly match the [CMS filings](https://www.cms.gov/files/zip/urr-puf-2027.zip).
The [Anthem exhibit](https://insurance.ky.gov/ppc/Ratefil/RFDocuments/2026-010892-R_3.pdf)
corroborates Pathway and Transition. [WellCare's SBCs](https://www.ambetterhealth.com/en/ky/2027-brochures/)
confirm the other 22. The [exchange maps](https://khbe.ky.gov/Plans/Pages/New_Plan_Year_Health_Insurance_Companies.aspx)
agree on the carrier and network footprint in all 120 counties. The 48 Anthem
Transition IDs fall into four distinct service areas with 12 designs per
county. Crossing all 48 IDs with every Transition county would overstate
availability by 1,728 pairs. Anthem and WellCare both use KYN001.

The [Anthem](https://insurance.ky.gov/ppc/Ratefil/pdf/2026-010892-R.pdf) and
[WellCare](https://insurance.ky.gov/ppc/Ratefil/pdf/2026-010890-R.pdf) approvals
describe base rate changes. Neither certifies the individual age schedules.
All 360 plan and area combinations have 51 nontobacco age bands. The largest
monthly differences from modeling the rounded URR factors are $0.26 and
$0.11 respectively. All Anthem rows reproduce exactly from age 21 using the
filed age curve. Keep WellCare's explicit tobacco rates separate.

For age 40 the existing KFF-based site reference has just eight price pairs.
RBIS yields 19 when restricted to actual plan counties. No county matches
the lowest Bronze within one cent per month and ten match second-lowest
Silver within that tolerance. These are gross sticker-price diagnostics.
They do not establish tax-credit benchmark amounts. As a secondary check,
all 30 prices rounded to whole dollars matched [an independent agency's December 10 kynect sample](https://www.forhealthinsurance.com/kentucky-health-insurance/)
across ten counties. Obtain final exchange confirmation before replacing
published references.
