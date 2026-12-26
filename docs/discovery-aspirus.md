# Aspirus individual product discovery

Public review on December 25, 2026. The [pricing transparency page](https://aspirushealthplan.com/insurance/pricingtransparency) links to the [Aspirus HealthSparq MRF portal](https://aspirus.healthsparq.com/healthsparq/public/#/one/&insurerCode=ASPIRUS_I&brandCode=ASPIRUS/machine-readable-transparency-in-coverage). Preserve the fragment. The transparency-in-coverage page in the older inventory serves a different purpose.

Search for `86584WI`, then clear it and search for `19541MN001`. Use the health plan index, excluding the ASO index. The table displays January 1, 2027, a future date relative to this observation. The 59 plan ID entries include repetitions. The dialog for those IDs shows WI001 five times, WI002 four times, WI003 and WI004 twice each and MN001 twice. These counts agree with the 13 Wisconsin and two Minnesota rows labeled In Network Rates. Each result set also contains one table of contents entry.

| Product | File numbers in the January table | Current catalog pairs potentially relevant |
| --- | --- | ---: |
| 86584WI001 | 9012, 9013, 9023, 9025, 9026 | 180 |
| 86584WI002 | 9012, 9013, 9025, 9026 | 60 |
| 19541MN001 | 9041, 9042 | 60 |
| 86584WI003 and 86584WI004 | 9000, 9002 | 0 |

Run `python -B -m scripts.discovery_aspirus /path/to/inventory.sqlite` with an immutable private checkpoint. The replay binds the manually transcribed product table to the 24 base IDs, networks and counties in review-hbe8mzwx. See the [geography review](discovery-aspirus-scope.md). All 300 existing listings lack basket services. The index button exposed no direct link and the public Get file action yielded no retrievable artifact. No rate file was requested. The report digest verifies the transcription and catalog join only. Recheck the published date, index, market, source hashes, network, competing rate terms and participation before pricing. Treat all figures as leads.
