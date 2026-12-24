# Filed rate audit for 73721

December 23, 2026 · Workplace October 2026 and Marketplace care-2026.12.23.4

Both displayed amounts are explicit unmodified negotiated rates in the carrier files. Neither amount came from summing separate entries. The filings establish what was reported. They cannot establish the actual amount paid on a claim or confirm a service location.

## Aetna Choice POS II

In the [October 5 Aetna Life file](https://mrf.healthsparq.com/aetnacvs-egress.nophi.kyruushsq.com/prd/mrf/AETNACVS_I/ALICUNDER100/2026-10-05/inNetworkRates/2026-10-05_pl-4vu-tr25_Aetna-Life-Insurance-Company.json.gz) (957 MB gzip), match the provider reference containing the 12-name billing group and the Bedford registry entry. Follow that reference in CPT 73721. The [Maine file](https://mrf.healthsparq.com/aetnacvs-egress.nophi.kyruushsq.com/prd/mrf/AETNACVS_I/ALICFI/2026-10-05/inNetworkRates/2026-10-05_pl-if-hr23_Aetna-Health-Inc.---Maine.json.gz) (45 MB gzip) reports the same three professional amounts, each with service code CSTM-00 and setting both.

| Modifier | Filed amount |
| --- | ---: |
| None | $29,112.31 |
| 26 | $8,909.20 |
| TC | $20,203.11 |

The components sum exactly to the separately reported amount. RateCommons stored 291123100 in ten-thousandths of a dollar. The compressed record stores 2911231 cents. The selected network label covers many disclosures, so the label alone cannot establish a particular employer contract.

All five professional maximum entries use the same billing-group name. They appear in Bedford, NH and Bar Harbor, Brunswick, Norway and Rockport, ME. The Bedford match comes from one clinician's registry location. Linked groups span 14 states. Counting these as five independent confirmations or assigning the rate to every named practice would overstate the evidence.

### Is there a systematic error?

Both Aetna files have the same 773 distinct unmodified negotiated entries for this group across 561 five-digit CPT codes, matching on amount, billing class, service codes and setting. For 516 codes the workplace data had at least 100 entries. For 399 of those codes even the group's lowest amount exceeded 50 times the workplace median.

For the same group in the Maine file, compare unmodified negotiated five-digit CPT amounts to distinct amounts for other references with the same code, billing class, service code list and setting. For 73721 the other 51 distinct amounts ranged from $176.12 to $1,476.00 with a median of $474.81.

Across 703 comparable entries, the median ratio to the corresponding peer median was 100.30×. The middle half ranged from 87.51× to 107.28×. Only six amounts divided by 100 matched a peer amount within half a cent. A unit error upstream is plausible. There is no verified replacement amount. Preserve the original values.

## Anchorage

The November 5 Aetna Signature Administrators disclosure linked through the Moda Select Marketplace data contains an unmodified professional negotiated rate of **$1,839.04** for Alaska Imaging Associates. Modifier 26 is $647.25 and TC is $1,191.78. Their sum differs from the posted combined price by one cent. Both Marketplace maximum entries trace to the same source. The 24 Anchorage-area entries had a median of $843.75. The disclosure does not explain the price difference.

Archived source SHA-256 is `1a378efe7980aa50911bce19b4615fdfb57ea59723dcb2d6ea962369ca688b5e`.

## National comparison

These figures use the full negotiated distribution underlying the homepage. They count rate observations across billing locations and terms. They are neither patient counts nor independent contracts. Facility-only, fee schedule, derived and daily amounts are separate.

| Source | Entries | Median | 99th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Workplace | 197,407 | $402.86 | $1,562.00 | $29,112.31 |
| Marketplace | 11,895 | $311.66 | $967.78 | $1,839.04 |
| Combined | 209,302 | $399.47 | $1,562.00 | $29,112.31 |

The next distinct combined amount below the maximum was $3,594.42. The national chart samples examples. Adjacent examples can skip intervening prices.

For a broader check, sum the integer frequencies in the private price-pool state runs by code and cents, then compare each amount to its code's weighted median. Among 18,345 codes with at least 100 combined entries, 15,161,238 of 1,459,613,200 entries exceeded five times that median and 836,799 exceeded 50 times it. Different modifiers, settings and units can explain some variation. These are screening counts, not confirmed errors.

The local homepage retains the full distribution. For a single negotiated or facility code it flags amounts above five times or below one fifth of the current median, with a national cross-check on the same price type. Each comparison requires 20 observations. Flagged amounts remain inspectable and do not generate a personal share estimate in the price detail. The screen cannot detect every suspect amount, especially in small groups or across mixed services.
