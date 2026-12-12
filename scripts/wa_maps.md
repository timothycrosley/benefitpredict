# County maps and ZIP areas

## Basemaps

Run `uv run --script scripts/wa_maps.py --cache /tmp/benefitpredict-tiger` from the repository root. Add county slugs to rebuild a subset, for example `spokane grays-harbor`. By default two workers share a download cache. Use `--jobs 1` to reduce peak memory. King retains its existing [separate build](basemap.md).

Each `site/wa/<slug>/map/county.pmtiles` contains only the local display extent. The PMTiles header holds its bounds and center. The [Census TIGER/Line 2025 county polygons](https://www2.census.gov/geo/tiger/TIGER2025/COUNTY/) define the bounding box, with a small margin for edge markers. Adjacent Washington roads, towns, water and parks give geographic context. Detail ends at the state border. The [King map notes](basemap.md) document the same source layers, zooms, attribution and limitations. A county without an applicable park landmark can omit that layer. Before replacing an archive the script checks the bounds, zooms, size budget (8 MB), a town label and named roads in decoded tiles.

Refresh geography independently of the monthly pricing pipeline. Review the display ranks for towns and any new Census feature codes before changing the year in `basemap.py`. Credit **U.S. Census Bureau · TIGER/Line 2025** for this release.

## ZIP to county estimates

Run `uv run --script scripts/wa_zips.py --cache /tmp/benefitpredict-tiger` to regenerate three build inputs. It reads the [2020 Census ZCTA to county relationship file](https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_county20_natl.txt). Use `--file PATH` for a saved local copy of the county relationship file. The cache can be shared with the map build. In `site/wa/data`, `zip-counties.json` maps each ZIP Code Tabulation Area to the county containing its largest share of land. Areas whose largest overlap is outside Washington are excluded. `shared-zips.json` lists all Washington counties sharing land within each overlapping area, primary first.

`zip-cities.json` maps a shared ZIP and uppercased city to a county. The [Census ZIP-to-place table](https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_place20_natl.txt) identifies incorporated places and Census-designated places sharing land with the ZIP. The script checks whether each [2025 Census place internal point](https://www2.census.gov/geo/tiger/TIGER2025/PLACE/) falls inside one of the ZIP's Washington county polygons. Use these city matches before the ZIP-only fallback. A mailing city can differ from the local jurisdiction and some towns cross a county boundary. Leave unmatched cities unresolved until a more precise source is available or label the ZIP-only fallback as approximate.

ZCTAs approximate postal areas and can omit PO boxes, new ZIP codes and dedicated facility ZIPs. A large share of land can include very few addresses. Filter addresses to Washington first and prefer an authoritative site county or an exact point-in-polygon match when available. These files alone cannot establish residence, plan eligibility or network membership.
