# Kentucky 2027 filing evidence

Run `python -m scripts.marketplace_kentucky` offline in the project environment
with the verified data SSD mounted. The script checks pinned archives under
`raw/parity20` and the [Anthem approval](https://insurance.ky.gov/ppc/Ratefil/pdf/2026-010892-R.pdf)
under `raw/national-coverage/ky2027/2026-010892-R.pdf`. It creates a private
`staging/national-coverage/ky-urr-*` directory with evidence, historical
residuals, hashes and summary counts.

All 84 active on-exchange individual [CMS filing](https://www.cms.gov/files/zip/urr-puf-2027.zip)
IDs match the existing catalog and link by SERFF number to approved Kentucky
submissions. [Anthem Exhibit A](https://insurance.ky.gov/ppc/Ratefil/RFDocuments/2026-010892-R_3.pdf)
confirms metal and network for 14 Pathway HMO and 48 Pathway Transition HMO IDs.
[WellCare's approval](https://insurance.ky.gov/ppc/Ratefil/pdf/2026-010890-R.pdf)
covers the other submission. Its 22 IDs match the existing Ambetter base SBCs
by ID, title and issuer URL. Approval covers base changes. The exchange still
needs to confirm plan-level service areas and final premiums.

## Historical calibration check

Join the three URR worksheets by filing template and issuer, checking status,
submission and dates. Compare the calibrated plan base times the issuer area
factor and the age factor against the January [2026 exchange rates](https://www.cms.gov/files/zip/kentuckysbepuf2026.zip).
Use the [2026 URR](https://www.cms.gov/files/zip/py2026-puf-20260327.zip)
and the 51 age factors in Anthem's memorandum, independently checked against
the stored curve. Round once to the nearest cent. Retain signed residuals.

| Issuer | Schedules | Nontobacco rows | Exact | Within two cents | Largest error |
|---|---:|---:|---:|---:|---:|
| 36239 | 184 | 9,384 | 1,008 | 4,071 | $0.33 |
| 72001 | 128 | 6,528 | 2,931 | 4,253 | $0.09 |
| 73891 | 35 | 1,785 | 1,771 | 1,785 | $0.01 |

Seven prior-year IDs lack comparable January schedules and are listed in the
audit. Worksheet 3 contains factors for eight 2027 rating areas per filing.
These factors cannot establish plan availability in each area. Keep the
diagnostic inputs separate from verified premiums. No 2027 offers were added.

## Anthem service area review

Run `python -m scripts.marketplace_kentucky_anthem` offline with the pinned
[CMS October 20 Plan Finder](https://downloads.cms.gov/files/2026-10-20-synthesis.zip)
county and rate extracts on the guarded volume. It writes an isolated
`review.json`. This check adds zero verified offers.

For each of the 62 IDs marked On in [DOI Exhibit A](https://insurance.ky.gov/ppc/Ratefil/RFDocuments/2026-010892-R_3.pdf),
intersect the [KHBE network county map](https://khbe.ky.gov/Plans/Pages/New_Plan_Year_Health_Insurance_Companies.aspx)
transcribed in `scripts/national_carriers.py` with that plan's rating areas
having all 51 positive age rates. Compare with the CMS service area extract.
Cross-check exact HIOS, network, service area and county sets against the
individual medical market in the [2026 state exchange PUF](https://www.cms.gov/files/zip/kentuckysbepuf2026.zip).
All 2,256 pairs agree on both checks.

| Service area | Network | Priced rating areas | IDs | Counties per ID |
|---|---|---|---:|---:|
| KYS003 | Pathway HMO | 1–8 | 14 | 120 |
| KYS004 | Pathway Transition HMO | 3, 5 | 12 | 17 |
| KYS005 | Pathway Transition HMO | 4 | 12 | 12 |
| KYS006 | Pathway Transition HMO | 6 | 12 | 6 |
| KYS007 | Pathway Transition HMO | 7, 8 | 12 | 13 |

Both current CMS extracts share a preliminary submission. A positive schedule
alone cannot establish availability, and historical continuity cannot certify
2027. Exhibit A withholds the county details. The sampled 2027 issuer
[Pathway contract](https://eoc.anthem.com/eocdps/04BKIND01012027)
and [Transition contract](https://eoc.anthem.com/eocdps/04B0IND01012027)
refer to regulator approval without listing the counties. Their exchange
applicability remains unconfirmed. Obtain final exchange geography by HIOS
before promoting the pairs.

## Ambetter variant and rate review

Run `python -m scripts.marketplace_kentucky_ambetter` offline. The pinned
issuer attempts and documents live under SSD
`raw/national-coverage/ky2027-ambetter`. The private review checks the
[issuer grid](https://www.ambetterhealth.com/content/dam/centene/Centene%20Corporate/web-files/Grid/2027-AMB-Grid-Brochure-V3.csv)
against the 22 current exchange filings. It preserves 58 previously parsed
base and Silver variants and adds 44 distinct special cost-sharing variants.
Each new record checks the exact SBC identifier, 2027 dates, full grid name,
variation label and first-page limit terms. For the 22 zero cost-sharing
variants, the out-of-pocket limit is marked not applicable. For the 22
limited variants, store the zero deductible for Indian Health Care Provider
services or referral separately from other deductible amounts. The review
does not infer individual eligibility.

Both [product 002](https://api.centene.com/EOC/2027/72001KY002.pdf) and
[product 003](https://api.centene.com/EOC/2027/72001KY003.pdf) direct readers
to the issuer website for service area boundaries. All 108 counties in the
[issuer list](https://www.ambetterhealth.com/en/ky/health-plans/coverage-map/)
match the KHBE carrier footprint and preliminary CMS counties. The map image
is dated 2026. The [2027 brochures](https://www.ambetterhealth.com/en/ky/2027-brochures/)
warn of county variation and the grid lacks county assignments. Keep 2,376
plan-county pairs preliminary.

The 176 distinct plan-area schedules have 8,976 age rows with separate
nontobacco and tobacco prices. Signed differences in cents are observed
minus modeled. Nontobacco differences span −11 to +2 against the URR model,
and −4 to +3 against the age-21 amount scaled by the filed age curve.
Tobacco prices are equal below 21. For ages 21 and up they differ by at most
two cents from 115% of the nontobacco price. Never substitute these modeled
values for the submitted schedules.
