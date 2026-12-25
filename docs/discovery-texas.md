# Community Health Choice and Harbor Health in Texas, December 25, 2026

Research leads only. The previous catalog has 39 unpriced 2027 individual HMO
plans in 177 plan-county combinations for these two issuers. The 2027 CMS
attributes, networks and complete county service areas match those keys.
No new verified prices or listings. We compared exact 2027 HIOS participation
to December registry entries with matching NPI, type, TX ZIP and city.
Hospital counts additionally require the separate CMS hospital crosswalk
and the same county. Unassigned registry counties remain separate.

## Community Health Choice 27248

The [2027 plan materials](https://www.communityhealthchoice.org/health-insurance-marketplace/know-the-details-2027/)
linked to a [2027 disclosure](https://www.communityhealthchoice.org/health-insurance-marketplace/transparency-in-coverage-2027/)
returning HTTP 404. The [2026 page](https://www.communityhealthchoice.org/health-insurance-marketplace/transparency-in-coverage-2026/)
lists six Premier and Select links plus three Ultra links for a separate
issuer. All six direct in-network requests returned HTTP 200 with the first
128,000 bytes identical to the previous December 20 samples. The samples have
August 13 update dates, August 31 expirations, PEPGM labels marked HIOS,
MS-DRG or APC values and no relevant current office evidence. This is a
prefix-only observation. Keep the two Premier CMS networks separate. Do not
treat name and metal labels as issuer plan IDs.

The [issuer index](https://providerdirectory.communityhealthchoice.org/him/index.json)
has shared metadata for multiple issuers. Filter to 27248, exclude five
off-exchange plans and disambiguate 0026/0028 (Fort Bend) from 0019/0022
(Harris) despite shared plan numbers. Bronze 0018 has a CMS spelling error.
The October 29 directory gave both PREFERRED and NON-PREFERRED for each
matched plan entry. All 125 pairs need tier resolution. Among them 107 pairs
had both clinician and facility corroboration, and 71 had hospital matches.
Jasper, Liberty and Newton had no strict local clinician match.

## Harbor Health 37758

The [machine-readable directory index](https://assets.harborhealth.com/qhp/mrf/index.json)
and [interactive directory](https://harborhealth.com/plans/network-search?coverageYear=2027&planType=ifp&type=providers)
cover individual plans. Each of the 61,111 December 7 directory entries
identifies four exact 2027 preferred plan IDs, all in one service area.
Preserve seven distinct area rosters despite one CMS network ID. The 28 base
IDs give 52 plan-county pairs, with clinician, group and facility matches in
44 and hospital matches in 40. Bastrop and Hays had no strict clinician match.
The carrier's [older disclosure notice](https://assets.harborhealth.com/cms/Transparency_in_Coverage_082025_15adf9a549.pdf)
also points to [TALON](https://www.mymedicalshopper.com/mrf-search/harbor-health).
The inspected HTML supplied no direct medical schedule. Existing Texas IFP
checks likewise had no verified price file.

## Offline checks

Retain public HTML, six capped samples and probes.json under the ignored
build/discovery-texas directory. The importer validates the December 12
Harbor directory, December 20 metadata and Community directory, December 23
baseline, December 25 public captures and hospital crosswalk. Run with
Python 3.14, ijson and DuckDB.

```sh
python -B -m unittest tests.test_discovery_texas
python -B -m scripts.discovery_texas > build/discovery-texas/audit.json
```

Use `plans[plan_id]`, `offerings` keyed by (plan_id, county), and
`patterns[issuer]` by space-separated ID set. `prefixes` includes the six URLs
and prefix hashes. No provider identifiers or rates are emitted. Counts
are independent by plan-county and must not be summed to estimate people.
