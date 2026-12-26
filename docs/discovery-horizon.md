# Horizon BCBSNJ 91661 HIOS reconciliation

December 25, 2026 review against the retained [Horizon disclosure hub](https://horizonblue.sapphiremrfhub.com/)
and [December index](https://horizonblue.sapphiremrfhub.com/tocs/202612/2026-12-01_horizon-healthcare-services_index.json).
The [NJ 2027 rates](https://www.nj.gov/dobi/division_insurance/ihcseh/ihcrates2027.pdf)
and [2027 filings](https://www.cms.gov/files/zip/urr-puf-2027.zip) already
support nine statewide plans and 189 county listings in the discovery
identity report. This audit adds network leads to those existing plans.
It adds no listings and credits no service prices.

The index has 47 HIOS rows with 35 distinct identifiers across individual
and group markets. It omits the first four issuer digits, or all five in
one case. Match each exact raw suffix against **all** NJ filing IDs across
all issuers and markets in the [2026 filings](https://www.cms.gov/files/zip/py2026-puf-20260327.zip)
and 2027 filings separately. All 35 suffixes have one distinct match in
each year and agree across years with issuer and market. Preserve repeated
structure links without counting them twice. Do not apply suffix repair
generally. Five 2027 OMNIA individual titles recur under the small-group
product 91661NJ235. The audit records those other IDs explicitly.

| Raw HIOS suffix | Individual product | Status | Nonbundled file labels |
| --- | --- | --- | --- |
| 1NJ2270001, 1NJ2270002, 1NJ2280001 | Advantage EPO Silver, Bronze and Essentials | Exact title and suffix | MCEX |
| 1NJ2340001, 1NJ2340004, 1NJ2340006 | OMNIA Bronze, Gold and Silver Value | Exact title and suffix | OMT1 and OMT2 |
| NJ2340003 | OMNIA Silver HSA | OMNIA Silver Saver HSA in 2025 and 2026 state exchange files | OMT1 and OMT2 |
| 1NJ2340002 | OMNIA Silver | Saver qualifier remains unexplained | OMT1 and OMT2 |
| Absent | OMNIA Bronze Value 91661NJ2340012 | Hold | None |

Six exact titles cover 126 plan-county opportunities, plus 21 historical
name matches, 21 unresolved and 21 absent. The [CMS state exchange files](https://www.cms.gov/marketplace/resources/data/state-based-public-use-files)
for 2024 through 2026 confirm all eight existing base IDs, with Advantage
on NJN001 and OMNIA on NJN003 each year. Their directory URL fields were
blank. No independent 2027 HIOS-specific directory was verified.

Use zero-based reporting structure 35 for Advantage. MCEX shares the same URL
with small-group structure 19 containing the actual header ID 91661NJ2300001.
OMNIA rows recur in 21, 22 and 23. Only 21 and 22 point to the two November
24 individual and small-market files. OMT2 has an individual 91661NJ2340001
header. OMT1 has a small-group 91661NJ2350010 header despite the individual
links. Keep these schedules separate. The first 16 KiB per file show matching
network names, insufficient to classify all providers or equate tiers. Exclude
generic group schedules from 23, separate bundled files and older alternatives.

The three targeted files total 2,487,224,741 compressed bytes. The report
includes inventory hashes, byte lengths, actual prefix hashes, repeated
structure ordinals and separate existing compact practice counts for
99203, 99213 and 93000. These counts support prioritization only.
No whole rate file was scanned. No clinical or billing rows were exported.

To replay, provide the existing NJ identity map and the two small CMS
archives [2024](https://www.cms.gov/files/zip/newjerseysbepuf2024.zip)
and [2025](https://www.cms.gov/files/zip/newjerseysbepuf2025.zip)
as `nj2024.zip` and `nj2025.zip` in the ignored folder.

```bash
python -m unittest tests.test_discovery_horizon
python -m scripts.discovery_horizon /mnt/benefitpredict build/discovery-horizon build/discovery-nj/ids.json > build/discovery-horizon/review.json
```


## Current exchange corroboration

The [issuer's 2027 on-exchange plan summary](https://image.email.horizonblue.com/lib/fe8b13727c62007971/m/1/4b34731b-c386-461b-9c9c-08e1d0b10e0d.pdf)
retrieved December 25, 2026 adds 100 distinct coverage codes, including
subsidy and cost-sharing variants. Store the summary as `summary.pdf`
beside `review.json`. Run the second audit with Poppler installed.

```bash
python -m scripts.discovery_horizon_codes build/discovery-horizon > build/discovery-horizon/codes.json
```

Seven of the eight suffix matches now have exact current issuer title
corroboration, representing 147 plan-county opportunities. Page 5 confirms
the full OMNIA Silver Saver HSA title and coverage codes G4129, G4130 and
G4282. Both the 2025 and 2026 SBE files explicitly pair that title with
91661NJ2340003. On page 3, OMNIA Silver uses G4117, G4118 and G4276.
The plain Silver plan remains distinct from variants in the Silver Saver
family. Hold the extra Saver word on 1NJ2340002. Bronze Value is absent
from this change document. The OMNIA benefit sections on pages 2 through 9
describe both provider tiers. This issuer PDF does not list HIOS IDs,
map rates to tiers or establish individual clinician participation.
The issuer homepage returned HTTP 403 and no restricted directory was used.
The [issuer's Jefferson notice](https://learnmore.horizonblue.com/jefferson-health/page-2)
also identifies changes effective March 1, 2027. Recheck participation by
date and product before any 2027 provider claim.

## Conditional professional-service checks

The optional prefix review reads 2,000,000 decompressed bytes per active
file. All complete group labels agree with the respective file label.
There were 421 MCEX groups, 866 OMT1 and 222 OMT2 groups. Keep only
explicit EIN groups with an exact normalized NPI and organization link,
a clinician registry city and county matching the compact practice,
appropriate taxonomy, no modifier and a unique negotiated amount per
organization, code and county. Within this limited sample 1,416 MCEX
and OMT1 common keys plus 155 MCEX and OMT2 common keys agree in cents.
No shared OMT1 and OMT2 keys were observed. Keys here are organization,
NPI, county, city, code and role. These counts cannot verify rate linkage.

The separate OMT2 check joins the actual rate group by provider group.
Only 33 of the 3,270 preliminary group and clinician observations in the
second pass survive the filters. Require an unmodified professional
negotiated term, a service list including POS 11, a unique amount per
group and code and an exact compact amount. Code 93000 has matches in
nine counties. Codes 99203, 99213 and 99395 each have matches in four.
Ten counties have at least one qualifying observation. No county-code
has three distinct organizations in this sample. Setting, expiration,
arrangement and current HIOS clinician membership remain unverified.
Do not substitute the larger prefix-only or compact counts.

Coordinate the bounded private reads before replay. The second check
projects two OMT2 files totaling 225,318,607 bytes. Both commands need
the previously validated private registry, compact practice tables and
normalized provider files.

```bash
python -m scripts.discovery_horizon_panels /mnt/benefitpredict build/discovery-horizon > build/discovery-horizon/panels.json
python -m scripts.discovery_horizon_omt2 /mnt/benefitpredict build/discovery-horizon > build/discovery-horizon/omt2.json
```
