# Maine 2027 private filing reconciliation

Run `python -m scripts.marketplace_maine` in the project environment. It reads
the pinned CoverME notices and retrieval records under SSD
`raw/national-coverage/me2027`, the two retained CMS archives and the Maine
standards. New results go under SSD `staging/national-coverage/me-review-*`.

[CoverME's December update](https://www.coverme.gov/cho) and
[plan-level guidance](https://www.coverme.gov/learn/what-plans-are-available)
supersede the [CMS October filing snapshot](https://www.cms.gov/files/zip/urr-puf-2027.zip).
Keep all 53 filing records for provenance. Exclude 15 Maine Community Health
Options IDs from active discovery. The remaining 24 Anthem and 14 Harvard
Pilgrim IDs still need current exchange verification. No Platinum plan remains.

Twelve Harvard Pilgrim standard SBCs have an exact issuer and filed title match.
The 24 Anthem IDs have 128 historical county matches from the
[2026 exchange archive](https://www.cms.gov/files/zip/mainesbepuf2026.zip).
Three historical Anthem IDs have no matching current filing. The November
[sample premiums](https://www.maineunitedhealth.com/2027-rates) predate the
withdrawal. Residuals against these observations only prioritize investigation.
They cannot establish final rates, ZIP availability or current enrollment.

On December 25 UTC, the [Bureau rate page](https://www.maine.gov/pfr/insurance/consumers/rates)
and [calculator instructions](https://www.maine.gov/pfr/insurance/consumers/health-insurance-for-individuals-and-families/rate-calculator-instructions)
returned HTTP 403. Retain those access restrictions against the same 38 unresolved
filings without adding the counts together. No 2027 county offer was verified.

## Anthem Off MP Twin

Run `python -m scripts.marketplace_maine_anthem` against the pinned private
[2027 CMS extracts](https://downloads.cms.gov/files/2026-10-20-synthesis.zip).
All 24 individual IDs have an exchange variant without cost-sharing reduction
whose title exactly matches the corresponding current URR exchange filing.
The parent name ends in “Off MP Twin”. The same distinction appears between
the parent and the -01 exchange variant for all 24 exact IDs in the
[2026 exchange PUF](https://www.cms.gov/files/zip/mainesbepuf2026.zip).

The 128 preliminary plan-county pairs agree with historical assignments and
current priced areas. Each of eight designs has three HIOS IDs. MES003 covers
ten counties, MES005 and MES006 three each in the preliminary extract.
The linked off-marketplace SBCs remain excluded. The private review does
not establish final 2027 exchange participation or premiums.

The [CoverME broker presentation](https://www.coverme.gov/sites/default/files/inline-files/OE%202027%20BMEA%20Webinar%20.pdf)
describes county-based mapping for three Anthem designs but does not specify
the HIOS boundaries. In each of the six counties where the November 8
age-40 single nonsmoker ZIP sample names Anthem, the lowest Bronze price
matches the preliminary CMS schedule to the cent. This check does not prove
availability beyond the sample or replace post-withdrawal exchange evidence.

## Harvard Pilgrim exchange directory

Run `python -m scripts.marketplace_maine_hphc` with the private
`raw/national-coverage/me2027-hphc` cache. The [2027 directory](https://www.harvardpilgrim.org/enroll/2027-me-individual-sob-sbc)
has nine HMO and three EPO base designs in its on-exchange sections.
Join to filings only by unique issuer and title. Preserve the distinct
document and package numbers. Both 7200 Bronze titles appear only in an
off-exchange section with dental coverage. Hold the two filing IDs for
review. No historical HPHC ID carries forward to these 14 filings.

The review includes 12 additional issuer SBCs labeled AI/AN Limited
in the directory. Retain their individual and family deductible and
out-of-pocket limits by tier. Eligible provider conditions can affect
specific services. Do not infer an individual's eligibility. The directory's
zero-cost-sharing titles repeat across designs, so the importer does not
assign those documents by position.

## Enrollment area evidence

Run `python -m scripts.marketplace_maine_hphc_areas` against the pinned
`raw/national-coverage/me2027-hphc-base` archive. For each verified issuer
title, check the standard SBC text digest, follow its dated evidence link
in the archive, and validate the linked handbook and effective date.
The 12 documents reduce to three distinct hashes. Read the enrollment
definition separately from provider network and emergency service terms.

* Five [HMO handbooks](https://www.harvardpilgrim.org/api/eocDocument/handbook/year/2027/PD0000202869.pdf)
  name Aroostook, Hancock, Penobscot, Piscataquis, Somerset and Washington
  counties. This gives 30 design-county references.
* Four [Choice Plus handbooks](https://www.harvardpilgrim.org/api/eocDocument/handbook/year/2027/PD0000202883.pdf)
  name Maine within a multi-state region.
* Three [National Access handbooks](https://www.harvardpilgrim.org/api/eocDocument/handbook/year/2027/PD0000202890.pdf)
  describe eligibility using provider availability.

These terms concern enrollment. They leave exchange sales by ZIP unverified.
Keep design matches separate from exact plan-ID claims. Do not expand the
2026 statewide carrier record to 2027 plans.

Run `python -m scripts.marketplace_maine_anthem_contracts` with the pinned
`raw/national-coverage/me2027-anthem` archive. The eight 2027 dated issuer
SBCs link to eight contracts. Each names exactly three IDs sharing one
design, including the [Bronze 8000 contract](https://eoc.anthem.com/eocdps/025LIND01012027).
All 24 explicitly carry the -00 suffix. The contracts describe a six-state
service area and Maine residency. None specifies the counties for a given
exchange variant. Keep all 128 preliminary pairs separate from verified
exchange availability.
