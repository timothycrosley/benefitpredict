# Marketplace price lookup coverage

On December 23, 2026, BenefitPredict reprocessed retained disclosures using Washington’s billing code rules for the other 49 states and DC. The [public tables](https://huggingface.co/datasets/benefitpredict/rates) contain 20,742 distinct codes across all markets and years. Of these, 20,620 link to at least one 2027 plan. The 17,330 Washington codes are the published December 16 baseline.

Across the other 50 markets, 43 have at least 10,000 codes. The median rose to 14,655. The expanded tables retain all 4,509,018 earlier practice price rows outside Washington and now contain 528,074,028. A row can include multiple amounts for one provider, code, network, county, price basis, role and modifier.

## How to read the counts

Each code counts once per market. The overlap column counts exact code matches to Washington, regardless of the number of prices. Counties include county equivalents. The 2027 column requires at least one matching network and county for a 2027 plan, including inferred links. A dash indicates a 2026-only catalog. A zero indicates 2027 plan rows with no qualifying local prices.

Nationwide, 3,474 of 5,384 listed 2027 plan IDs have at least one price in at least one county. Counting each county offering separately, 58,569 of 124,887 have a local price. Outside Washington that figure rose from 54,720 to 57,407 of 123,693. These figures measure availability of any price. They do not measure enrollment, the share of claims covered, the price of a full visit or eligibility for benefits.

| Market | Prior codes | Expanded codes | Also in WA | Codes linked to 2027 plans | Counties with prices | Price rows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| AK | 85 | 14,528 | 14,511 | 14,528 | 27 | 2,044,732 |
| AL | 83 | 15,383 | 15,296 | 15,383 | 53 | 2,750,119 |
| AR | 83 | 9,470 | 9,465 | 9,470 | 51 | 1,149,428 |
| AZ | 85 | 14,701 | 14,447 | 14,701 | 13 | 1,187,665 |
| CA | 85 | 15,392 | 15,158 | 14,586 | 58 | 224,882,819 |
| CO | 85 | 14,652 | 14,617 | 14,652 | 48 | 7,930,637 |
| CT | 84 | 14,315 | 14,216 | — | 8 | 13,145,360 |
| DC | 80 | 12,920 | 12,920 | 0 | 1 | 204,627 |
| DE | 63 | 2,391 | 2,365 | 2,391 | 3 | 5,427 |
| FL | 85 | 15,961 | 15,697 | 15,961 | 58 | 16,498,230 |
| GA | 85 | 15,311 | 15,167 | 15,311 | 93 | 13,205,777 |
| HI | 85 | 14,330 | 14,208 | 14,330 | 4 | 3,969,383 |
| IA | 83 | 8,374 | 8,374 | 8,374 | 68 | 270,959 |
| ID | 85 | 17,054 | 15,320 | 14,288 | 38 | 15,124,189 |
| IL | 81 | 15,421 | 15,171 | — | 88 | 7,838,547 |
| IN | 85 | 14,823 | 14,789 | 14,823 | 67 | 8,521,025 |
| KS | 85 | 15,213 | 15,171 | 15,213 | 72 | 3,862,244 |
| KY | 85 | 14,599 | 14,573 | — | 68 | 9,268,974 |
| LA | 85 | 15,701 | 15,559 | 15,701 | 61 | 29,798,125 |
| MA | 85 | 14,878 | 14,637 | — | 14 | 5,149,351 |
| MD | 83 | 13,700 | 13,695 | 0 | 21 | 1,919,167 |
| ME | 84 | 14,264 | 14,189 | — | 16 | 6,414,919 |
| MI | 85 | 15,369 | 14,908 | 15,369 | 77 | 21,496,153 |
| MN | 85 | 15,600 | 15,381 | — | 68 | 12,684,547 |
| MO | 85 | 14,990 | 14,941 | 14,990 | 84 | 5,636,910 |
| MS | 83 | 12,430 | 12,407 | 12,430 | 51 | 359,920 |
| MT | 85 | 16,542 | 14,713 | 16,542 | 41 | 3,780,473 |
| NC | 85 | 14,807 | 14,708 | 14,807 | 82 | 1,471,670 |
| ND | 72 | 11,823 | 11,821 | 11,823 | 12 | 100,281 |
| NE | 85 | 14,611 | 14,419 | 14,611 | 61 | 4,372,678 |
| NH | 85 | 15,001 | 14,904 | 15,001 | 10 | 5,105,133 |
| NJ | 4 | 114 | 114 | 114 | 1 | 134 |
| NM | 81 | 13,907 | 13,883 | — | 32 | 804,569 |
| NV | 85 | 14,658 | 14,617 | 13,542 | 10 | 2,597,060 |
| NY | 84 | 15,119 | 14,828 | 15,119 | 28 | 2,456,962 |
| OH | 85 | 15,192 | 15,125 | 15,192 | 80 | 14,809,096 |
| OK | 85 | 13,580 | 13,552 | 13,580 | 67 | 1,636,851 |
| OR | 85 | 14,694 | 14,568 | 14,694 | 34 | 8,052,762 |
| PA | 85 | 14,198 | 14,160 | 14,197 | 49 | 6,249,513 |
| RI | 84 | 13,318 | 13,035 | 13,318 | 5 | 1,647,846 |
| SC | 79 | 8,036 | 8,034 | 8,036 | 36 | 724,072 |
| SD | 62 | 12,370 | 12,364 | 12,370 | 29 | 439,338 |
| TN | 83 | 14,600 | 14,562 | 14,600 | 69 | 6,872,877 |
| TX | 85 | 14,942 | 14,776 | 14,942 | 176 | 25,359,221 |
| UT | 85 | 17,249 | 16,217 | 17,249 | 26 | 7,698,077 |
| VA | 85 | 15,193 | 15,062 | — | 99 | 13,374,457 |
| VT | 12 | 1,847 | 1,847 | 0 | 1 | 24,011 |
| WA | 17,330 | 17,330 | 17,330 | 17,330 | 39 | 20,250,275 |
| WI | 85 | 15,939 | 15,594 | 15,939 | 52 | 3,954,188 |
| WV | 65 | 2,842 | 2,779 | 2,842 | 46 | 9,523 |
| WY | 83 | 13,463 | 13,461 | 13,463 | 21 | 1,214,002 |

## Evidence and limits

The comparison uses the [prior public release](https://huggingface.co/datasets/benefitpredict/rates/tree/2877ba590e1c6fde083f5aea45184802f3109763). Each published amount comes from a practice with qualifying local evidence. The expansion uses the same underlying plan catalogs, source dates and network decisions. Insurers can disclose a file shared across networks. Match confidence, provider scope and date remain important. Confirm participation and billing units with the plan.

The lookup supports eligible numeric procedure codes, selected HCPCS families, laboratory codes ending in U and MS-DRG inpatient groups. Dental codes and licensed descriptions are excluded. Group labels support discovery. The calculator’s curated examples and automatic care scenarios remain separate from a price explicitly selected for a single billing unit. The [processing notes](national-processing.md) describe the checks and the reproducible coverage query.
