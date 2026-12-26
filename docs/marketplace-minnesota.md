# Minnesota 2027 medical offerings

Run `PYTHONPATH=src .venv/bin/python -B -m scripts.marketplace_minnesota`
from the national coverage worktree on the verified SSD host. The script
prints a new private staging directory. It needs the December retained
archives, the broad Minnesota release, the filing and source CSVs, and
Poppler. Preserve the independent national comparison denominator.

The [MNsure 2027 workbook](https://www.mnsure.org/assets/Individual-Provider-Networks-2027_tcm34-771908.xlsx)
provides 193 medical plan IDs, 12 network labels and 2,640 plan-county
offerings. Each ID and metal matches a 2027 filing, treating expanded bronze
as bronze for that check only. Use the exchange name. Seventy-four names
differ from the filing after case normalization. Keep ID-level county flags
even when two plans share names or networks. The workbook's county subtotals
and all 87 county issuer sets match the
[Commerce table](https://mn.gov/commerce-stat/insurance/rates/2027/Rate%20Sheet%20Supplemental%20Table.pdf).
ZIP restrictions remain unknown. No benchmark is a plan premium.

The [Easy Compare schedule](https://www.mnsure.org/assets/easy-compare-plans-costs-2027_tcm34-711320_tcm34-778241.pdf)
applies to 54 standard medical plans across 783 offerings. Both sources must
identify the plan as Easy Compare. Dollar fields use whole USD. Copays
apply before deductible, with a simplified allowance for the first four primary visits per calendar year. Review each carrier’s pooling rules. HealthPartners shares that allowance across services as described below. Percentage fields apply after deductible.
The separate 73% silver CSR terms never populate the standard benefit rows.
Additional designs require separate carrier evidence. Drug coverage, exclusions and individualized cost calculations remain unresolved.

For 596 offerings on 33 HealthPartners plans, the
[December index](https://mrfproddestinationdata.blob.core.windows.net/mrf-output/2026-12-01_HealthPartners-INN_index.json)
identifies the exact HIOS ID and a unique matching December disclosure.
Eligibility for an inferred route also requires a corresponding exact 2026
county listing, the reviewed network label pair and a sole matching source
for all negotiated local price rows. This does not verify 2027 participation.
The county counts are 410 Alpine, 56 Cornerstone, 100 Peak and 30 Select.

The sources file preserves overlapping Excel links. A missing file means
the workbook didn't supply a hyperlink for that cell. Links referencing
prior years are held for review. On December 25 the carrier detail pages
linked by [MNsure](https://www.mnsure.org/shop-compare/networks/index.jsp)
for Aspirus, Blue Plus, HealthPartners, Medica, Quartz and UCare returned
a CAPTCHA. Those responses are access restrictions. No link itself
establishes current formulary coverage or provider participation.

## HealthPartners private supplement

Run `PYTHONPATH=src .venv/bin/python -B -m scripts.marketplace_minnesota_hp --prior /path/to/mn2027-run` after the MNsure build. This verifies the prior plan and standard-benefit files against their manifest. It checks 35 pinned carrier files, reusing the separate private cache and obtaining missing files sequentially. Every successful run creates a new private staging folder under the SSD reservation. No publication step is included.

The [HealthPartners on-exchange tables](https://www.healthpartners.com/insurance/members/insurance-plan-documents/individual-family/minnesota/) supply the 33 summary, contract and benefit chart links in documents.parquet. Only reviewed_file has a content digest. Twenty-four nonstandard summaries each match an exact HIOS ID with suffix 01, exchange title, year and document code. This adds 528 county offerings. benefits.json preserves individual and family USD limits, explanations and 25 medical service terms with page numbers, exceptions and network status. A zero coinsurance rate can still require the deductible. No pharmacy or dental terms are inferred.

For nine Easy Compare IDs across 222 offerings, six shared benefit charts agree with individual and family deductible and maximum values. The chart applies the first four visits across eligible primary care, mental health and convenience clinic visits combined, including telehealth. Ancillary services can still incur charges. Use checks.json for that distinction. The supplement brings Minnesota to 78 IDs with benefit evidence and 1,311 plan-county pairs. The regulator benchmark remains an age-40 second-lowest Silver observation, with a separate family amount. None of these records establishes a premium schedule.

The four [2027 individual provider directories](https://www.healthpartners.com/insurance/individual-family/minnesota/) reflect October 1, 2026 snapshots. Their 53 Alpine, 11 Peak, 10 Cornerstone and 6 Select service counties exactly match each of the corresponding exchange plan records. directories.json retains the issuer lookup addresses. The directory_pages.parquet index stores 5,789 references to pages that mention Minnesota ZIP codes in clinical and facility sections, covering 402 different ZIPs. Treat them as search aids only. A listing may recur or become stale and does not establish a unique provider, open panel, negotiated rate or member eligibility.

## Blue Plus and Medica private supplement

Run `PYTHONPATH=src .venv/bin/python -B -m scripts.marketplace_minnesota_blue --prior /path/to/mn2027-run`. The source list records the nineteen MNsure base summaries linked in the [Blue Plus individual catalog](https://www.bluecrossmn.com/understanding-health-insurance/commercial-plan-documents). Local catalog requests returned an access challenge. Only the original public document links reviewed through the web reader were used. The 2027 variant 01, exact HIOS ID and plan name excluding the HSA suffix and three-digit marketing code must agree. No transfer to similarly named plans is allowed.

Of 168 offerings across those IDs, 114 on 13 designs lacked prior standard coverage. benefits.json preserves deductible and out-of-pocket limits in dollars and six medical services with exceptions and deductible context. Family deductibles for several plans are triple the individual amount. The six Easy Compare IDs also agree with the four previously extracted limits. Across the MNsure baseline and both separate supplements, 91 IDs and 1,425 county offerings have some benefit evidence. No premium-ready rows were added.

The January [BasicRx document](https://www.myprime.com/content/dam/prime/memberportal/WebDocs/2027/Formularies/HIM/2027_MN_4T_BasicRx_Individual_Small_Group.pdf) supersedes the 2025 link in the MNsure workbook. Each of the 19 summaries references the current drug list. The other 76 Blue Plus IDs have network-level documentation only. The issuer's 2027 [Value](https://www.bluecrossmn.com/our-plans/individual-family-health-plans/blue-plus-minnesota-value-health-plan), [Metro](https://www.bluecrossmn.com/our-plans/individual-family-health-plans/blue-plus-metro-mn-health-plan) and [Southeast](https://www.bluecrossmn.com/our-plans/individual-family-health-plans/blue-plus-southeast-mn-health-plan) pages all explicitly link this formulary. basicrx.parquet contains 3,089 tiered entries with PDF page references and requirements as printed. Labels are source text, without drug-code normalization. A row can cover multiple strengths. Review source pages before individual use. Restrictions, pharmacy network, clinical criteria, exclusions and plan terms still apply.

The [Medica Minnesota drug list](https://www.medica.com/MNDrugList-2027) was reviewed online. All 33 Medica IDs have that exact MNsure reference. It identifies a 2027 Minnesota list with explicit plan-level exceptions. The Medica document index and sample visitor SBC returned HTTP 403. No Medica source file was hashed. No Medica drug-level data or additional medical benefits are claimed.

## Issuer and benchmark diagnostics

Run `PYTHONPATH=src .venv/bin/python -B -m scripts.marketplace_minnesota_rates --prior /path/to/mn2027-run`. The [Minnesota Department of Commerce](https://mn.gov/commerce/insurance/health/consumer-protections/rates/approved/2027/) reports final individual-market average changes. Blue Plus 17.3%, HealthPartners, Inc. 21.1%, HealthPartners Insurance Company 18.0%, Medica 13.8% and Quartz 10.0% agree with the [CMS 2027 submission](https://www.cms.gov/files/zip/urr-puf-2027.zip) to one decimal point. New issuer Aspirus has no prior-year comparison. The issuer_rates file stores published changes in basis points.

The Commerce table supplies all 87 county household benchmark pairs, matching the retained standards. The two supplemental maps were image-only and provide no automated cross-check. The 391 plan and rating area combinations store calibrated indexes and geography factors from the three linked CMS worksheets. For diagnostics only, apply the historical factor 1.278 from [Table A-5](https://www.cms.gov/files/document/mn-1332-extension-actuarial-analysis.pdf#page=11), then compare the second-lowest age 40 silver result per county against the published amount. Exactly 42 counties agree and 45 differ by one to eight cents. A historical age factor and rounded filing inputs cannot establish official prices or benchmark plan IDs. No household quotes or premium schedules are produced.

The [2027 HealthPartners formulary](https://www.healthpartners.com/content/dam/plan/b2c/pharmacy/comm-2027-formulary-mn-sg-nonhsaplus-ind.pdf) lists ten matching exchange designs, after removing only the known network label and amount commas. These identify references for 33 IDs across 750 offerings. The extra $4,800 design on the cover has no matching exchange plan. The PDF itself names designs without HIOS IDs. Its 3,880 table entries on PDF pages 6–173 include 2,092 tiered descriptions and 1,788 explicitly non-formulary entries. Repeated strengths and presentations are possible. Preserve requirements and limits, check current plan terms and exception rules, and verify eligibility with the carrier.

## Aspirus base plans

Run `PYTHONPATH=src .venv/bin/python -B -m scripts.marketplace_minnesota_aspirus --prior /path/to/mn2027-run`. The [issuer's Minnesota 2027 exchange catalog](https://aspirushealthplan.com/insuranceMN/TwentySevenPlanInformationIndHMO) and twelve base SBCs agree on the 14-character HIOS and variant 01. The catalog shortens two titles by omitting HDHP from Bronze 11750 and Visits from Catastrophic. The SBC titles agree with the MNsure titles including those terms. Three Easy Compare medical deductible and out-of-pocket pairs match the prior standards. The nine remaining summaries add 45 offerings. The combined Minnesota inventory now has some benefit evidence for 100 IDs across 1,470 plan-county pairs. Medica accounts for 696 of the remaining 1,170 pairs, Blue Plus for 418 and Quartz for 56.

The supplement retains seven medical service terms, in-network limits and the pre-deductible and separate deductible explanations. On [19541MN0010016-01](https://aspirushealthplan.com/aspirus/SBCs/2027/19541MN0010016-01.pdf), the medical deductible is zero. The reported pharmacy deductible is $1,500 individual and $16,600 family. Keep the source wording for issuer review and avoid calculating a pharmacy liability. Variants 02–06 depend on eligibility, and catastrophic plans carry separate eligibility requirements.

The [issuer pharmacy index](https://aspirushealthplan.com/resources/pharmacy/) links the January 2027 individual and small group drug list. Its 2,516 tiered rows include requirements in notes. Eleven SBCs reference the exact current index. The Silver HDHP 5900 SBC points to a different formulary page, flagged separately. The list is issuer evidence only. The [Autograph search](https://p1.aspirushealthplan.com/find-a-doctor/find-a-doctor.aspx?Network=ASPIRUSAUTO) is a directory link without provider participation verification. The network tipsheet was unavailable (404). A separate public Quartz benefit flyer request returned HTTP 403 and was stopped.

## Blue Plus corroboration

`scripts.marketplace_blue_designs.apply(db, folder)` takes the same Blue Plus package used in the enrichment step. It cross-checks 95 MNsure IDs and county sets against the [preliminary CMS Plan Finder data](https://downloads.cms.gov/files/2026-10-20-synthesis.zip), including each complete title and three-digit plan code. Within each of 19 designs, all selected 45 service rows, 15 coverage indicators, six limit rows, base and variant records agree after excluding only plan ID and source line. The selected [CMS rate review](https://www.cms.gov/files/zip/urr-puf-2027.zip) fields include plan name, actuarial value, cost-sharing, CSR and non-EHB factors. Expanded Bronze is compared to Bronze only for the federal rate review. Each design has one issuer SBC with an exact plan identifier, matching variant name and matching individual and family in-network limits.

The blue_design_corroboration table keeps the compared records and source identifiers. Its comparison hash represents normalized selected fields. Only exact IDs get the SBC source and hash. The [Plan 400 booklet](https://bluecrossmn.widen.net/content/ll67cqhl9v/original/0448_g_10471995_20270101.pdf) gives no HIOS crosswalk. The 55 IDs across 418 county pairs without a standard design or exact SBC remain unresolved.

## Historical product price routes

`scripts.marketplace_blue_routes.apply(db, folder)` accepts the Blue Plus folder after the corroboration step and additional-market review. The [2026 CMS exchange files](https://www.cms.gov/files/zip/minnesotasbepuf2026.zip) and preliminary 2027 files agree for all 793 pairs on the same full ID, network code, service area and full county. MNsure independently names the same county, ID and network. The [Minnesota disclosure index](https://mktg.bluecrossmn.com/mrf/2026/2026-12-01_Blue_Cross_and_Blue_Shield_of_Minnesota_index.json) identifies ten-character HIOS products. Use only local files for 57129MN015 (23 Southeast parts), 57129MN009 (24 Metro parts) and 57129MN054 (25 Minnesota Value parts). Exclude broad national files, mixed networks and any unrelated digest. The index is dated November 28, 2026. The negotiated snapshots themselves are from October 14 and October 22.

Of 615 pairs with any retained negotiated service, 600 have one or more of the selected 256 services, covering 87 IDs. Product-level inference applies to 84 Southeast, 48 Metro and 468 Minnesota Value offerings. The calculation preserves only observed source digests per county and the comparable count by service, role and modifier. Never assume provider participation or a binding price from this historical linkage. No insurance premium schedule or exact plan-price link was added. Across those three products the full 95-ID renewing cohort reports 73,242 current enrollees in 2027 filings. This sum describes filed enrollment once per ID and cannot be attributed to the subset of covered counties.

The retained [Medica Insurance Company index](https://mrf.healthsparq.com/medica-egress.nophi.kyruushsq.com/prd/mrf/MEDICA_I/MEDICA/2026-03-01/tableOfContents/2026-03-01_Medica-Insurance-Company_index.json.gz) identifies Applause 31616MN042, Engage 31616MN044 and Essentia 31616MN049. Their 957 offerings include seven new plan IDs. The medical files are dated November 20, 2025, too old for these comparisons. The three products account for 34,126 current enrollees across all filed IDs. None is assigned a negotiated price through this route.
