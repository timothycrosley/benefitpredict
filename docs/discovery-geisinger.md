# Geisinger Health Plan, Pennsylvania 22444

Private audit, December 25, 2026. All service links are historical leads.
The [state approval](https://www.pa.gov/content/dam/copapwp-pagov/en/insurance/documents/posted-filings-reports-orders/aca-health-rate-filings/plan-year-2027/individual-market/ghp-rate-change-decision-indv-mkt.pdf)
lists 54 plans on page 37 including four off-exchange designs. Match the 50
on/off designs to the age-21 non-tobacco county matrices on pages 82–85,
then require equality with the existing 502 plan-county keys. Page 7 of the
[carrier guide](https://www.geisinger.org/-/media/OneGeisinger/Files/PDFs/Geisinger%20Marketplace/2027/3744300%20GHP%20Marketplace%20Individual%20All%20Plans%20OEP%202027%20-%20Web.pdf)
distinguishes Premier's narrow network and All-Access. The CMS October Plan
Finder archive has old, rejected Geisinger records. Do not use it here.

The [2026 SBE PUF](https://www.cms.gov/files/zip/pennsylvaniasbepuf2026.zip)
supplies the previous product, network and county scope. Reconcile those to
the filed 2027 IDs before reviewing the [November index](https://mrf.thehealthplan.com/content/MRF/toc.zip).
Require GHP_HMO and the individual exchange label in every applicable index
member. The archive contains other businesses. A single entity name on a
combined inventory is insufficient. Parse each complete object line separately
because the surrounding array has misplaced separators. For each family
require every expected continuing HIOS ID on each URL. Never join group IDs
between files.

| Historical screen | IDs | County pairs | Basket observations | At least three provider IDs |
| --- | ---: | ---: | ---: | ---: |
| FINS3 5953, Premier | 9 | 39 | 4,968 | 2,796 |
| FINS4 3410, All-Access | 37 | 419 | 51,120 | 30,161 |

Premier had 238 retained hashes across 993 index URLs. All-Access had 681
across 1,633 URLs. One digest is shared. All-Access has unverified provider
scope throughout. The four new IDs ending 0216–0219 have existing
name-based links and no direct ID match. Exclude all 44 of these from
incremental opportunities. The 46 continuing IDs use unchanged products,
plan types, named networks and county sets. No current prices are certified.

## Narrow professional screen

Check the first 160,000 uncompressed bytes on each of 148 retained FINS3 PS1
files. Allow only a trailing comma at the end of provider references.
Exclude 13 large headers. Among the remaining 135, 46 carry 1,968 Premier
groups. Only 24 group IDs actually join any rate in their own file. Across
these headers, 194 Premier NPIs also have other labels. Require no other
observed network for the matched clinician, compatible role and taxonomy,
an unambiguous December registry county, a non-placeholder billing group,
professional setting 11, unmodified positive cents and one value per
county, role, group, code and basis. Only historical fee schedule leads
remain in Lackawanna (42069) and Luzerne (42079), 120 service observations
across six plan-county pairs. A single observed label is limited to these
headers. Verify active dates, provider address, contract applicability and
fee conditions before consideration. The table counts above include these
opportunities and must not be added to them.

## Offline reproduction

Run `python -B -m unittest tests.test_discovery_geisinger`, then
`python -B -m scripts.discovery_geisinger > build/discovery-geisinger/audit.json`
in the private discovery checkout using Python 3.14, DuckDB, Poppler and
the retained December inputs. The index was archived December 15, the rate
manifest December 19, PUF and documents December 20 and comparison data
December 23. The artifact records each source URL and hash, the selected
normalized table hashes, and ID assignments. Join `offerings` on
(plan_id, county) to `plans[plan_id]` and `panels[family]`. No provider or
taxpayer identifiers or negotiated amounts enter this artifact.
