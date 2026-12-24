# BenefitPredict for Python

The [data reader](library.md) supports Python 3.10+. Install the released
reader with `pip install benefitpredict`. This checkout also contains the
unreleased **0.2.0 candidate** with an optional local engine.
Use a separate environment from the repository's ingestion CLI, which
shares the import name.

## Build and try the local candidate

Use current stable Rust, CPython 3.12, uv 0.13.10 and maturin 1.x.
Run from the repository root. The Python build stages only allowlisted
modules, the type marker, documentation and license. The native build
uses PyO3's CPython 3.10 stable ABI and a separate Cargo lock. The Rust
dependency tree and compiled policy data stay out of data-only installs.

```sh
python3.12 -m venv build/python-demo
. build/python-demo/bin/activate
python -m pip install 'maturin>=1.9,<2' duckdb
python python/build_library.py
python -m pip install --no-index --find-links build/python-library benefitpredict==0.2.0
python -I -m unittest discover -s tests -p 'test_python*.py'
(cd engine && maturin build --release --locked --out ../build/python-candidate-dist --interpreter python)
(cd engine && maturin sdist --out ../build/python-candidate-dist)
python -m pip install --no-index --find-links build/python-candidate-dist 'benefitpredict[native]==0.2.0'
python -I -m unittest discover -s tests -p 'test_python*.py'
```

The first test pass skips native-only tests. The second should run them
all. The two source archives can also be installed together in a clean
environment with Rust and the declared build dependencies.

```sh
python -m pip install build/python-library/benefitpredict-0.2.0.tar.gz build/python-candidate-dist/benefitpredict_native-0.2.0.tar.gz
```

For the [worked example](examples/compare.py), set `BENEFITPREDICT_CACHE`
to a suitable local data cache. The first command below explicitly fetches
any missing releases. Skip it for a fully offline run with both states already
cached. Choose a new output file each time.

```sh
python -c 'import benefitpredict as bp; bp.download("WA"); bp.download("DC")'
python -I python/examples/compare.py --output build/comparisons.parquet
```

The example uses synthetic households and one observed billing unit from
the pinned release. Revisit its plan ID and practice key when changing
revisions. It also exercises incomplete inputs, partial evidence in DC,
income sensitivity and member balances.

## Release boundaries

The existing tag workflow covers only the pure Python package. Keep this
candidate local. Before a paired release, review the native distribution
name, permissions, support matrix, wheel portability, source archive,
policies and matching version pins. Test both installs on each supported
platform. A separately approved native publication would need to precede
a reader release advertising the extra.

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
