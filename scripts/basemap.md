# King County basemap

Run `uv run --script scripts/basemap.py` at the repository root to rebuild
`site/wa/king/map/king.pmtiles`. The script declares its own dependencies.
Use `--cache /tmp/benefitpredict-tiger` to keep the Census ZIPs between runs.
The map is independent of monthly health data. To update the geography, change
`YEAR` after checking the new annual release for changes to feature codes.

The source is the [U.S. Census Bureau 2025 TIGER/Line release](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html).
The script downloads [original shapefiles](https://www2.census.gov/geo/tiger/TIGER2025/)
for Washington and clips them to 122.8°W–121°W and 47°N–48°N. The map includes
parts of neighboring counties for context. The display extent has no bearing
on plan eligibility or provider coverage.

| Vector layer | Source and interpretation |
| --- | --- |
| `water` | County AREAWATER polygons dissolved across county lines |
| `parks` | State AREALM landmarks with K218 codes for parks and recreation areas |
| `place` | State PLACE internal points with `name` and display `rank` (1–3) chosen for label density |
| `roads` | County ROADS with `class` of primary (S1100), secondary (S1200), or local (S1400 and S1630 ramps). Local roads appear from zoom 11 and available street names in `name` from zoom 13. |

PMTiles v3 stores gzip-compressed vector tiles at zooms 7 through 13. Higher
zooms reuse zoom 13. The build verifies the archive size and checks decoded
tiles for Lake Washington, Lake Sammamish, Discovery Park, Seattle and named
roads before replacing the published file. The whole archive can be fetched
from a static site without byte-range support.

## Attribution and limits

Credit **U.S. Census Bureau · TIGER/Line 2025** on the map and retain the
attribution when redistributing it. Per the use constraints in the Census
XML metadata packaged with the source files, the shapefiles are free to use
and carry no copyright. Acknowledgment is required. TIGER/Line and Census TIGER
are registered trademarks of the U.S. Census Bureau.

This is a generalized reference map. Small features may be omitted, roads
may have multiple names and place labels can fall outside downtown areas.
Use the displayed addresses and confirm with the provider before traveling.

## Place data and monthly refresh

The monthly review runs `uv run --frozen python scripts/locations.py` after the
pharmacy directories, supplemental finders and community data are available.
Only public facility addresses are sent to the Census batch geocoder. It
interpolates positions along streets. HRSA supplies community clinic points.
Regence finder coordinates require matching store identities. A match does
not establish coverage for a specific plan. Review the counts in the snapshot
report before publishing. The script stops below 90% coverage in any category.

The rate build also writes `clinic-locations.json` for reviewed city points.
Clinics are billing groups. Each group can occur in multiple ZIP areas at the
same rate. Never infer a particular office from a billing group. Unmatched
addresses use area points where available. Distances are straight lines from
the visitor's ZIP center. The map, search and estimates run in the browser.
Directions links open Google Maps only on request with the destination address.

## Browser dependencies

Find care loads its own files on first use. The local bundle in
`site/wa/king/map/vendor` contains MapLibre GL JS 5.24.1
(`dist/maplibre-gl.js` and `dist/maplibre-gl.css`) and PMTiles 4.5.0
(`dist/pmtiles.js`) from npm, with their license files. Preserve the
licenses when upgrading. The app loads the full regional archive into a
FileSource, so the static host need not serve ranges. The location list
also works when WebGL or the archive is unavailable.
