# Kershaw full hospital disclosure

This December 25 review supersedes the Kershaw sampling counts in [the initial report](discovery-musc.md). Chester remains held. The [MUSC declaration](https://muschealth.org/cms-hpt.txt) and [full Kershaw hospital file](https://d3crna64wemw02.cloudfront.net/asset/339713052848/document_c8jlgsg81d3fj04cb157bqnf7k/571098556_MUSC-Health-Kershaw-Medical-Center_standardcharges.csv) establish a single site at 1315 Roberts Street, Camden SC 29020. The hospital file is dated April 1, 2026. The [MUSC network page](https://muschealth.org/patients-visitors/billing/insurance) lists Blue Essentials among marketplace plans. This is system-level participation evidence only.

## Findings

The 40,191,533-byte file contains 181,845 data records. Of these, 9,478 match BCBS and BlueEssentials Exchange after trimming and case normalization. BlueChoice, Lowcountry and Preferred Blue remain separate.

| Scope | Records | Decision |
| --- | ---: | --- |
| Numeric HCPCS outpatient facility fee schedules | 6,604 | Dated hospital-only observations with missing utilization |
| Other HCPCS fee schedules | 1,136 | Hold all, including four basket J codes lacking drug unit details |
| MS-DRG inpatient fee schedules | 749 | Hold all because every code also has a conditional record |
| MS-DRG conditional rows | 889 | Hold 840 with zero use and 49 with suppressed positive use |
| APC conditional rows | 99 | Hold 39 with zero use, 35 with suppressed positive use, 25 with numeric positive use |
| Uncoded TC row | 1 | Hold |

All 159 sampled Kershaw observations reconcile to their physical source lines and amounts. A total of 195 basket codes have a single numeric outpatient hospital fee schedule. None reports utilization. Missing utilization cannot establish whether services occurred. Zero-use exclusions are disjoint from missing counts. All 109 positive or suppressed positive rows are conditional. The four held basket drug codes are J0585, J0897, J1745 and J1756.

Eleven BlueEssentials designs in county 45055 include one catastrophic plan with separate eligibility. Their maximum potential is 2,145 historical design-code associations. No BlueConnect assignment follows from a shared network. No contract dates, 2027 prices or patient liability were established. No direct additions. CMS links the main hospital to NPI 1487220307 and CCN 420048. The psychiatric unit 1306416680 is excluded. The file identifies both NPIs at header level only. Never label an individual row as an independently proven NPI price.

## Replay

After required volume checks use a fresh private output directory. The verifier rechecks the earlier audit and every byte range before reading the entire CSV. Only local reads are required.

```sh
OPENBLAS_NUM_THREADS=1 python -B -m scripts.discovery_musc_full /mnt/benefitpredict/raw/national-discovery/sc-musc/571098556_MUSC-Health-Kershaw-Medical-Center_standardcharges.csv build/discovery-sc-full-replay
python -B -m unittest tests.test_discovery_musc_full
```

Input SHA-256 is 9b3a272f78b8ab1d3350520afe969aead8635ee7f2a731ee91cbc8794d11dc60. Manifest SHA-256 is f7f408dbc9354664efddf4acb072df4b08b40318b7655f1f436de4971ea6092f. Within this source the audit.csv.gz key is the one-based physical line span including the three header lines in the count. It retains each target row except its description, including all original code positions, billing class, setting, modifiers, raw usage, conditions and notes. Multiple reasons can apply. Every repeated code is held across all settings and modifiers, including a code seen only in a secondary slot. Numeric CPT and HCPCS code identities are compared together. The observed.csv.gz key is the five-character code. Amounts are integer cents. Keep all output private.

## Other payer controls

Run the same source with a new output directory and `--market ambetter` or `--market uhc`. The default remains `--market blue`. Use `--labels-only` to print the independent payer inventory to standard output. It includes original spellings, counts and normalized groups without amounts. The payer inventory SHA-256 is 5ea332b2e9eac335bfcbac5cca2e5dcdb33e33577b558086b9f870c120b53e66. No issuer assignment is made from the hospital labels. Keep participation evidence from the BlueEssentials analysis separate.

* Absolute Total Care / Ambetter Exchange has 10,806 records. All 9,047 HCPCS rows have the generic note APC. Among these, 6,954 unique numeric codes, including 200 basket codes, have only that exclusion. Filter audit.csv.gz on exclusion_reasons equal to notes, additional_generic_notes equal to APC and empty conflict_flags. No utilization count appears on the fee schedules. Do not treat an APC-labeled fee as a standalone service amount. Each of 770 inpatient base rates has a conditional counterpart, 728 with zero use and 42 with suppressed positive use.
* UnitedHealthcare / Marketplace Exchange has 1,759 records and no HCPCS rows. Every one of 770 inpatient base rates has a conditional counterpart, 756 with zero use and 14 with suppressed positive use. Exclude the 8,864 separate All Commercial Plans records.
* Molina / Exchange has 10,806 rows. No First Choice Next label appears. Neither was priced.

Ambetter and UnitedHealthcare each yield zero unconditional observations. Their respective manifest digests are 8f98aca56eec627dbf4bd93d7ad552402f21eb4f17f4ff12b1dd08d70eb96ced and 68eb069e0f4132871a909c89615c69d45f4a24a065d0901d542bd3a7c9242cba.

## Bounded follow-up at other South Carolina sites

Use `python -B -m scripts.discovery_musc_sites` with build/discovery-musc-sites/sources.json, its 24 keyed files, the prior SC-TN audit, the retained hospital roster and basket. The input directories are private. Output SHA-256 is 9472ceced075db8707e37753fafd8a739a336a0be02f535bfb9208fe90c0a26c. These are separate samples with zero direct additions.

* Marion, 45067. The [CMS enrollment](https://data.cms.gov/data-api/v1/dataset/f6f6505c-e8b0-4d57-b258-e2b94133aaf2/data?filter%5BCCN%5D=420055&size=10) identifies NPI 1447723945 as an acute-care hospital practice location. Exclude swing-bed NPI 1962975466. Two 32 KiB ranges of the [Marion disclosure](https://d3crna64wemw02.cloudfront.net/asset/339713052848/document_e9ctaisg4d385fuissfen5p835/571098556_MUSC-Health-Marion-Medical-Center_standardcharges.csv) contain 19 BlueEssentials Exchange outpatient fee rows. All have missing utilization. Hold 74160 at the range boundary. Among 18 interior rows, 74176, 74177 and 74183 are basket codes. Full-file conflicts remain untested.
* Black River. The header lists NPI 1841914298. [CMS](https://data.cms.gov/data-api/v1/dataset/f6f6505c-e8b0-4d57-b258-e2b94133aaf2/data?filter%5BCCN%5D=420117&size=10) and NPPES include the north directional on the street, which the [issuer-independent hospital page](https://www.getcare.muschealth.org/locations/sc/cades/musc-health-black-river-medical-centerdep-fac813) and hospital file omit. CCN 420117 is absent in the retained hospital roster.
* Orangeburg. Neither header NPI returned an exact CMS hospital enrollment. Both have ZIP 29118 in NPPES and 29115 in the hospital file. Hold both.

Only headers and the TC placeholder were checked at Black River and Orangeburg. No full transfer was requested for these three sites.
