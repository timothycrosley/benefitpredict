# National discovery field guide

This branch contains research checks. The national coverage team maintains
the shared candidate, inventory, deduplication and validation. Each result
needs an independent check before inclusion. Keep the released data, site,
production jobs and scheduled refreshes unchanged.

## Replay a review

Use Python 3.14 with the project dependencies, DuckDB, ijson, pdfplumber
and the Poppler tools for PDF checks. Use a fresh ignored build directory
for small results. Set `BP_REFERENCE_BUILD` to the absolute path of the
existing read-only build tree for the archived county and filing inputs.
Do not substitute an unverified file when a digest fails.

```sh
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 python -B -m unittest discover -s tests -p 'test_discovery*.py'
ruff check --no-cache scripts/discovery*.py tests/test_discovery*.py
```

The tests use synthetic fixtures. Run the data checks separately. Before
accessing the private SSD, follow the local mount and identity checks.
Coordinate aggregate CPU, memory and transfers. Use the existing
`scripts.wa_storage.reservation` and `data_directory` for SSD writes.
Keep 400 GB free including scratch, expected outputs and the other team's
allocation. The individual audit scripts expect retained files and private
manifests. A different snapshot requires new evidence and reviewed pins.
The Nevada DOI browser helper is a separate live public report lookup.

## Evidence and ownership

Under `/mnt/benefitpredict/reports/national-coordination`, discovery owns
`discovery/backlog.json`, append-only `discovery/handoffs.jsonl` and
versioned evidence folders. Integration owns `integration/backlog.json`
and `integration/scorecard.json`. Read the latest claim and source check
before repeating work. Record the source, date, issuer, market, year,
network and service-area identifiers, exact keys, confidence, exclusions,
candidate increase and overlap. Preserve raw source hashes and a replay
command. Store provider identities and detailed prices privately.

The unit for a listing is a base plan in a county and year. Keep partial ZIP
sets. Count benefit variants separately. For a service, retain source and
date, code system and version, billing class, setting, modifiers, units,
pricing method, conditions and expiration. Join billing groups inside the
same disclosure only. Compare distinct billing providers after checking
participation, tier and practice site. A clinician can appear under several
tax entities and a hospital can have several campuses. Keep historical
evidence, alternative markets, inferred matches, corroborated prices and
rejected records distinct. Only count an improvement once per scorecard
metric. Never sum overlapping metrics to compute coverage.

## Starting points

* [Service areas](discovery-ky.md) and `scripts.discovery_rates` read the
  [CMS Plan Finder snapshot](https://downloads.cms.gov/files/2026-10-20-synthesis.zip)
  offline. Give the rate checker the archive path, filing CSV and new
  output directory. Check all 51 age bands, tobacco treatment, effective
  dates and county or ZIP rating areas against current state records.
  The [Illinois](discovery-il.md) and [Virginia](discovery-va.md) notes
  describe the additional checks before treating a filing as available.
* For Maine, see [exchange certificates](discovery-me-anthem.md),
  [Harvard Pilgrim](discovery-hphc.md) and [regulator checks](discovery-medoi.md).
* [Horizon](discovery-horizon.md) illustrates a truncated identifier
  verified against multiple years and markets. [California](discovery-california.md)
  and [Geisinger](discovery-geisinger.md) show why identical prices across
  related products still require independent contract and location evidence.
* [Directories](discovery-panels.md), [Georgia](discovery-ga.md) and
  [facility checks](discovery-facilities.md) cover separate directory,
  product and billing joins. For [UnitedHealthcare](discovery-uhchosp.md)
  use `scripts.discovery_uhc` for Alabama and Nebraska and
  `scripts.discovery_uhcnj` for New Jersey after the site review.
  The December 2026 disclosures support dated product inferences only.
* `scripts.discovery_methodist` separates [hospital disclosures](https://bestcare.org/cms-hpt.txt)
  from insurer prices. Hold zero-use cases, conditional charges and
  ambiguous campuses. `scripts.discovery_acnext` examines retained
  [AmeriHealth Caritas Next](https://www.amerihealthcaritasnext.com/json)
  and [First Choice Next](https://www.firstchoicenext.com/json) evidence.
  Its flat-amount check flags one dollar amount repeated across several
  distinct admission codes in a single file, group and hospital. Inspect
  the underlying reimbursement method before considering such rates.
