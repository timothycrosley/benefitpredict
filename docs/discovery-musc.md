# South Carolina BlueEssentials hospital observations

Reviewed December 25, 2026. This private sample addresses a gap in SCN001 distinct from the existing insurer-file work. The [MUSC declarations](https://muschealth.org/cms-hpt.txt) identify each hospital file. [MUSC's insurance page](https://muschealth.org/patients-visitors/billing/insurance) lists Blue Essentials under Marketplace Plans. This is system-level corroboration. The files are dated April 1, 2026. **Zero direct additions.**

## Kershaw

At 1315 Roberts Street, Camden SC 29020, the [CMS hospital enrollment](https://data.cms.gov/data-api/v1/dataset/f6f6505c-e8b0-4d57-b258-e2b94133aaf2/data?filter%5BCCN%5D=420048&size=10) and [NPPES](https://npiregistry.cms.hhs.gov/api/?version=2.1&number=1487220307) identify NPI 1487220307 as the primary hospital, CCN 420048. The second header NPI 1306416680 is the psychiatric unit 42S048. No row specifies a billing NPI. Preserve the hospital observation separately.

Bounded [Kershaw file ranges](https://d3crna64wemw02.cloudfront.net/asset/339713052848/document_c8jlgsg81d3fj04cb157bqnf7k/571098556_MUSC-Health-Kershaw-Medical-Center_standardcharges.csv) support 159 distinct facility outpatient HCPCS fee schedules after exclusions, 17 in the basket. At most 11 BlueEssentials designs in 45055 could gain 187 historical plan-county-code observations. This includes a catastrophic design subject to eligibility. Exclude the three BlueConnect designs sharing SCN001. No transfer to other exchange products or professional bills.

## Chester and other holds

The [Chester file](https://d3crna64wemw02.cloudfront.net/asset/339713052848/document_fv9fh00c5560t34q025oqlfu3a/571098556_MUSC-Health-Chester-Medical-Center_standardcharges.csv) names NPI 1558937474 at 1 Medical Park Drive, Chester SC 29706. [NPPES](https://npiregistry.cms.hhs.gov/api/?version=2.1&number=1558937474) indicates Columbia. The CMS NPI query returned no enrollment, and [CCN 420019](https://data.cms.gov/data-api/v1/dataset/f6f6505c-e8b0-4d57-b258-e2b94133aaf2/data?filter%5BCCN%5D=420019&size=10) identifies a different NPI. Hold all 122 observations, including 12 basket codes. No inferred substitution.

Other leads remain unverified. Cheraw's BCBS HIX and Self Regional's commercial labels lack the exact product. Cherokee's public file returned 403. Marion and Orangeburg had header checks only. The literal professional modifier 00 remains separate from unmodified pricing.

## Replay

Use the discovery worktree after the required volume checks. Keep sources.json and its keyed private files under build/discovery-sc-26065, and retain the prior sc-tn audit under build/discovery-sc-tn. No network access needed.

```sh
OPENBLAS_NUM_THREADS=1 python -B -m scripts.discovery_musc | sha256sum
python -B -m unittest tests.test_discovery_musc
```

Expected digest is 385a59e2f16ead5c2b44a725b4169ed09e55308fcf5da824cf862c68e85f3b97. Each observation maps its code to range stem, physical line counting the opening fragment, and integer cents. Verify status 206, bytes, ETag, schema and case-insensitive exact BCBS and BlueEssentials Exchange labels. Reject edge codes, competing rows in the sample, multiple codes, modifiers, conditions, algorithms, percentages, utilization fields including zero, and amounts outside filed limits. Unsampled rows may conflict. No complete-file uniqueness, contract expiry, effective period, actual utilization, 2027 negotiated price or patient responsibility is established.
