# BenefitPredict for Python

The [public data reader](library.md) is packaged as `benefitpredict`. Install with
`pip install benefitpredict` on Python 3.10 or newer. To build from source,
use uv 0.13.10 from the repository root and install
it in a fresh virtual environment.

```sh
python3 python/build_library.py
python3 -m pip install build/python-library/benefitpredict-0.1.0-py3-none-any.whl
```

The build stages only the reader and procedure vocabulary and produces a
source distribution and wheel in ignored `build/python-library/`. The root
project uses the same import name for development and includes the ingestion
CLI. Keep it in its own environment. For a PyPI release use only the artifacts
from `python/build_library.py` after owner approval.

## Publishing a release

After owner approval and pre-merge verification, tag the reviewed commit on
`main` with `python-v` followed by the package version, such as `python-v0.1.0`.
Pushing that tag triggers [the release workflow](../.github/workflows/publish-python.yml).
It checks the installed reader against the tag, runs the library tests and
publishes the wheel and source archive through the `pypi` environment using
Trusted Publishing. If an attempt fails before any files reach PyPI, use a
fresh tag such as `python-v0.1.0-retry.1` on the corrected commit. An ordinary push to `main` leaves PyPI unchanged.

## Older BenefitPredict Rates snapshot

Query a frozen snapshot of county rate summaries and local billing group prices offline.
The reader uses only the Python 3.10+ standard library. It is separate from the
repository's ingestion CLI. One wheel contains all 50 states and D.C. Queries read only the requested state and counties.

### Install the older reader from this checkout

Run from the repository root with Python 3.11+ and uv 0.13.10 for the build.
The builder checks the launch checksum and writes only to the ignored
`build/python-rates/` directory. No ingestion or network access is needed.

```sh
python3 python/build_wheels.py
python3 -m pip install --no-index --find-links build/python-rates/nationwide benefitpredict-rates
```

The nationwide wheel is about 44 MB compressed. You can copy it to another
project and install it directly with pip. It has no runtime dependencies.
The package has not been uploaded to PyPI.

### Optional smaller installs

For local distribution, build a separate set of wheels with state extras.
Use a fresh environment and point pip only at the split wheel directory.

```sh
python3 python/build_wheels.py --split
python3 -m pip install --no-index --find-links build/python-rates/wheels 'benefitpredict-rates[wa]'
```

Use `[fl,wa]` for multiple states or `[all]` for all 51 jurisdictions.
Passing state codes to the builder, e.g. `python3 python/build_wheels.py fl wa`,
builds just the split reader and those state wheels. Only the split reader
uses extras and requires separately installed data. The `+split` local version
distinguishes these artifacts from the nationwide release.

## Query rates

With nationwide or Florida data installed, look up the county median and the five lowest
billing group prices for an established patient visit.

```python
from benefitpredict_rates import counties, group_rates, installed_states, rates

print(installed_states())
print(counties("FL")["12086"])  # Miami-Dade County

query = dict(state="FL", fips="12086", code="99213", carrier="Ambetter")
for row in rates(**query):
    print(row.median, row.count, row.metadata["source"])

groups = sorted(group_rates(**query), key=lambda g: g.amount)
for group in groups[:5]:
    print(group.name, group.city, group.postal_codes, group.amount)
```

Both functions yield dataclasses. Use `dataclasses.asdict(row)` for a dictionary.
State and exact carrier names are case-insensitive. Keep FIPS and billing codes as
strings to preserve leading zeros and suffixes. Omit `fips` for a statewide search.
Omit `code` from `rates()` to explore service labels and code keys.
For a national export, iterate over `installed_states()` and call `rates(state)`.
An uninstalled state raises `ModuleNotFoundError`. A valid query without matching
prices yields no rows.

## Reading the results

All amounts are in US dollars. A county summary is a distribution across groups.
It does not establish plan eligibility, network membership, service availability,
or a patient's cost. A group may appear in multiple ZIPs or schedules.

- National `negotiated` rows use the published county `prices` median, count and
  lower and upper quartiles. The website may show a narrower specialty subset.
  Group results use the website's specialty matches and convert cents to dollars.
  `metadata` preserves schedule fields such as dates, sources, product or plan IDs,
  network restrictions and facility flags when available.
- Pass `include_other=True` to either function to include `fee_schedule` and
  `derived` rows. Connecticut, Maine and New Hampshire have only fee schedules
  in this snapshot. Delaware and West Virginia have only derived estimates.
- Washington's `wa_local` rows use the county's local service tables, which
  do not distinguish every negotiated rate type. Summary bounds are the 10th
  and 90th percentiles. Fallback estimates and standalone BlueCard clinic
  columns are excluded. Clinic ZIPs describe the organization. Use
  `metadata["service_id"]` to distinguish services sharing a code, such as
  `pcp` for a primary care visit. Bundles keep their quantities and use
  `+` between codes, for example `97110×2+97140`.
- This release covers rate schedules and clinic prices. It excludes nonlocal
  samples, benchmark-only files, unrelated site datasets and raw insurer files.
  See the [coverage report](../docs/us-coverage.md) for source limitations.

After building both the nationwide and full split sets, run
`python3 python/test_wheels.py` to test nationwide, single-state and
`[all]` installs in temporary environments.

CPT is a registered trademark of the American Medical Association
