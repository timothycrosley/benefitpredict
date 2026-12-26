# Highmark Pennsylvania network and premium review

Reviewed December 25, 2026 against the private discovery checkout. Nothing was published or integrated.

## Filing evidence

The [Highmark Inc. filing, HGHM-134819642](https://www.pa.gov/content/dam/copapwp-pagov/en/insurance/documents/posted-filings-reports-orders/aca-health-rate-filings/plan-year-2027/individual-market/highmark-rate-change-decision-indv-mkt.pdf) and
[Highmark Benefits Group filing, HGHM-134819409](https://www.pa.gov/content/dam/copapwp-pagov/en/insurance/documents/posted-filings-reports-orders/aca-health-rate-filings/plan-year-2027/individual-market/hbg-rate-change-decision-indv-mkt.pdf) contain the 2027
network factors, plan design summaries, county premiums and age schedules.
The importer requires the full on/off-exchange plan ID and matching county cell.
It verifies every age-21 cell against its full schedule and compares all retained
gross non-tobacco rates to the baseline.
All 120 plans and 1,458 plan-county records also match the
[preliminary CMS Plan Finder](https://downloads.cms.gov/files/2026-10-20-synthesis.zip) keys.

The only 30 omissions are in Perry County, FIPS 42099, area 9.
On page 144 of the Highmark Inc. filing, the final column uses plain numbers.
For example the 33709PA1450001 entry is 689.9, matching $689.90 in Lebanon.
Accept these plain numbers in the Perry column only and verify the corresponding age schedule.
Check the printed plan ID on pages 136–137 and [the carrier catalog, page 31](https://www.highmark.com/content/dam/digital-marketing/en/highmark/highmarkdotcom/plans/individuals-and-families/2027-pdfs/cpa-2027-aca-product-brochure.pdf#page=31).
Six off-exchange-only plans in that column stay excluded.
Use the filed name for 33709PA0870014. Plan Finder repeats the HSA suffix.
Keep both Centre County ZIP lists separate (10 western and 27 central). Carrier participation and catastrophic eligibility need independent confirmation.

## Price links for review

Use the network letters on pages 135–137 and 79 of the two filings, the corresponding
network factors on pages 84 and 63, and issuer-specific network IDs from
[the 2026 CMS PUF](https://www.cms.gov/files/zip/pennsylvaniasbepuf2026.zip).
The [Highmark provider manual](https://providers.highmark.com/resources-and-education/highmark-provider-manual/chapter-2-product-information/unit-1-product-overview.html) corroborates regional PPO network names.
Index entries alone cannot disambiguate the two local PPO schedules.

| Issuer | Filed zone | CMS network | Local code | Pairs | Decision |
| --- | --- | --- | --- | ---: | --- |
| 33709 | AC, AD | PAN004 | 328 | 406 | Keystone Health Plan West professional lead |
| 33709 | F | PAN003 | 8010 | 294 | PremierBlue Shield professional lead |
| 79962 | Z | PAN003 | 8010 | 70 | PremierBlue Shield professional lead under Highmark Inc. index |
| 33709 | I, O | PAN002, PAN005 | 8016 | 384 | ACA Select, including 352 previously derived schedule links |
| 33709 | L | PAN006 | none | 96 | Together Blue products absent from the individual local links |
| 79962 | U | PAN007 | 637 | 208 | FPLIC PPO differs from filed FPLIC Custom PPO. Enhanced and Standard tiers unresolved |

The [two HMHS indexes](https://mrfdata.hmhs.com/) posted for December 1 carry November 25 dates.
In each matched group the market, HIOS product, direct-pay label, suffix and complete local part sequence agree.
These are historical product-level disclosures. Every provider reference in the retained parts has the expected network.
Their own date is November 16 and the first amount in each part is derived.
Keep professional and facility reimbursement separate. No provider or county has been validated for new prices.
The 770 PPO leads include 550 continuing ID/county records with changed service-area IDs and 220 new-ID records.
Among the 352 prior ACA Select links, Forest County has 16 with no related specialty metadata.

The 363 and 378 mirrors differ only in gzip modification times. Use one complete set.
Both raw digests and a comparison hash with just those four bytes zeroed are provided.
Scope provider and rate group IDs by part before any joins. Recheck basis, billing class, service setting, geography and current provider location.
Never transfer these amounts to unrelated products, even within one carrier.
For New York, the two HMHS indexes list only group products for 40064.
Hold eight child-only CMS plan IDs and the conflicting regional service areas for separate review.

## Offline reproduction

Keep the two filings as `pa.pdf` and `hbg.pdf`, and the provider manual webpage as
`networks.html` in ignored `build/discovery-highmark`.
Use the same approved retained archive inputs and Plan Finder extracts as the Illinois audit.
The script reads cached indexes from the project's ignored `build/highrates`, verifies
source bytes from the retained archive, and checks state tables from the private checkout.
Run with Python 3.14, project dependencies and Poppler.

```sh
python -B -m unittest discover -s tests -p test_discovery_highmark.py
python -B -m scripts.discovery_highmark > build/discovery-highmark/audit.json
```

Join `links` by `hios_id` and `county` to `plans[hios_id]`.
Read `rates[rating_area]` in cents using `age_bands` for both gross and tobacco charges.
The 298 age schedules provide 15,198 age-band rows. Do not multiply by county when counting rate records.
Use `missing_in_baseline` to identify Perry additions. For pricing review use
`local_schedule` to inspect `parts`, and check each index in `indexes`.
