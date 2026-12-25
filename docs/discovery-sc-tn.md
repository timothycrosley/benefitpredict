# South Carolina and Tennessee Blue plan review, December 25, 2026

Private research only. These are leads and cross-checks. Nothing entered a release.
Reproduce with Python 3.14, DuckDB, ijson and pdftotext from this worktree,
using the read-only, retained December inputs in `scripts/discovery_sc_tn.py`.
Place the [B19E SBC](https://www.bcbst.com/sbc/2027/127600/B19E_SBC.pdf)
in the ignored output folder as B19E.pdf. The importer checks the PDF and
all local reference hashes, uses one DuckDB thread with a 130 MB budget and
no spill, and reads seven normalized SC sources. No TN bulk directory scan.

```sh
python -B -m unittest tests.test_discovery_sc_tn
python -B -m scripts.discovery_sc_tn > build/discovery-sc-tn/audit.json
```

## Provenance and use

The file has `plans[base HIOS]`, `offerings` keyed by base HIOS and county FIPS,
and `panels[CMS network]`. Within each panel, `files` maps archived SHA-256 to
the exact disclosure URL. `held_service_counts` maps county, class and code to
the largest count of distinct billing groups within one service role.
`references`, `local_hashes` and `sources` include the input URLs and checksums.
Normalized tables have audit digests. The original rate blobs rely on earlier
checksum verification and were never downloaded or rescanned. The index caches
are dated Dec 15, the reference manifest Dec 20 and the prior local comparison
Dec 23. These are cache dates, distinct from the dates inside the disclosures.
All 55 schedule hashes occur in the prior data.

[CMS 2027 plan attributes](https://download.cms.gov/marketplace-puf/2027/plan-attributes-puf.zip),
[networks](https://download.cms.gov/marketplace-puf/2027/network-puf.zip)
and [service areas](https://download.cms.gov/marketplace-puf/2027/service-area-puf.zip)
agree with both carriers' 2027 medical tiers. The review takes individual
medical plans offered on and off exchange for the full calendar year,
standard variant 01, including catastrophic plans subject to separate eligibility.
No partial counties or inferred ZIP availability. County totals match the
existing 2,127 unique plan-county pairs. No new listings or confirmed prices.

## South Carolina 26065

The [carrier plan file](https://www.southcarolinablues.com/web/data/sc/bluecross-plans.json)
has all 59 plans in six networks. The [index](https://d2vbl1kcu4hfid.cloudfront.net/bcbssc_index.json)
directly identifies 49 standard variants covering 763 pairs. Ten 2027 plans
ending 0015 and 0016 across products 070–074 have 34 pairs with only a peer
association. The Nov 10 schedules cannot establish 2027 contract terms.
The Dec 12 [directory](https://www.southcarolinablues.com/web/data/providers.json)
must list **every** 2027 plan in a network as preferred for the same record.
The record must be dated within one year and agree with the December registry
on NPI, provider type and SC ZIP with one county. This yielded clinician
evidence on 602 direct and 28 peer pairs. Offices may span ZIPs or counties.

The screen requires one negotiated value per rate group, exact cents, linked
provider groups and distinct non-placeholder nine-digit tax identifiers with
one observed value per role, code and county. Professional evidence also
requires compatible specialty and place of service. No provider identifiers
or negotiated rates leave the screen. The institutional screen uses facility
records and site codes 22 or 24, without a dedicated facility taxonomy test.

| Held evidence | Direct pairs | Direct plan-county-code | Outside prior basket | Peer pairs | Peer plan-county-code |
| --- | ---: | ---: | ---: | ---: | ---: |
| Institutional unmodified site 24 | 147 | 2,184 | 1,988 | 6 | 128 |
| Institutional unmodified site 22 | 0 | 0 | 0 | 0 | 0 |
| Professional literal modifier 00 | 35 | 392 | 392 | 2 | 32 |

The comparison uses prior unmodified negotiated single-network basket codes.
All direct findings overlap already represented plan-county pairs. In the
direct site 24 group 812 observations have at least three billing groups.
A group count cannot establish equivalent providers or complete episodes.
Hold for facility eligibility, contract expiry and arrangement review.
Never treat 00 as an empty modifier. Mixed 00,29 is excluded. No summing
across classes. The peer rows need direct carrier schedule confirmation.

## Tennessee 14002

The [issuer plan file](https://www.bcbst.com/CMS2/plans.json) assigns network S
to 32 plans and E to 80. The [Nov 27 index](https://d7k0rj9u1dp84.cloudfront.net/TCR_TOC_Output/NON-ASO/2026-11-27_bcbst_index.json)
lists only product 14002TN040, covering both networks. Retain separate
Home schedules with 32 and 16 complete parts by explicit network name.
Of 1,330 named pairs, 912 have eligible prior basket evidence, leaving 108 S
and 310 E. The directory URLs are preserved for future authorized screening.

Eight B19E base IDs across 95 pairs carry a $60 PCP marketing claim in the
carrier directory. Page 2 of their shared 2027 SBC fetched Dec 25 confirms
the CMS $65 in-network copay without the deductible. Use the SBC for this
standard benefit, keeping variant and service exceptions separate. The PDF
SHA-256 is `eb2edb267823af00db43cec1add41027125fdb5cc32b2bcaaaba82ddc3b36dc5`.
