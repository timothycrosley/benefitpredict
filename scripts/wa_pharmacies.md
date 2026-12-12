# Washington pharmacy directories

Run this after the county plan books, ZIP coordinates and ZIP crosswalk have been generated. King retains its own snapshot and refresh command. For each other county this job writes just its local `data/pharmacies.json` and `data/pharmacy-finders.json`. Site visitors never request the statewide inputs. All searches and geocoding use public business addresses or ZIP codes.

## Monthly refresh

Install Poppler, uv, Node and Playwright with Chromium as in the existing pharmacy workflow. Run from the repository root.

```sh
npm install --no-save playwright@1.62.1
npx playwright install --with-deps chromium
uv run --frozen python scripts/wa_pharmacies.py
uv run --frozen --with pytest python -m pytest -q tests/test_wa_pharmacies.py tests/test_pharmacies.py tests/test_finder_matches.py
```

Use a fresh temporary directory for each run. The default does this automatically. To troubleshoot a single snapshot, pass `--cache DIR` with a dedicated empty directory and repeat the command using the same directory. Reusing it in another month can mix dates. The national Ambetter files transfer several gigabytes. The script runs four downloads at once and discards each file after extracting Washington pharmacy records.

## How to read a listing

* The [2026](https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content/member/directory/2026/CHPW_CS_RX011_Pharmacy_Directory.pdf) and [2027](https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content/member/directory/2027/CHPW_CS_RX011_Pharmacy_Directory.pdf) CHPW Cascade Select directories give a county, PDF page and 90-day supply flag. The job checks that both years agree before sharing those fields.
* The [Ambetter facility index](https://apitest.centene.com/ambetter/reference/cms-data-index.json) provides the NPI and explicit plan ID and year pairs. A store's `network` indexes one of these sets. An NPI on its own never establishes coverage.
* [Regence](https://www.shop.regence.com/individual/pharmacy), [BridgeSpan](https://www.myprime.com/v/BSH/COMMERCIAL/BSHEF4T/en/find-pharmacy.html), [Optum](https://welcome.optumrx.com/rxexternal/external-pharmacy-locator?infoid=IEXNTWK&type=ClientPharmacy&var=IEXNTWK), and [Wellpoint Base West](https://file.wellpoint.com/Base_West_Pharmacy_Nationwide_West_Region.pdf) results are leads. The public searches have geographic limits and can use another plan or network. Regence searches use ZIPs from CHPW plus Cathlamet. BridgeSpan and Optum searches sample communities in their service areas. A missing match says nothing about exclusion. Confirm the exact store, plan, year and preferred pricing.
* Kaiser retail locations link directly to the individual department pages, such as [Everett](https://healthy.kaiserpermanente.org/washington/facilities/everett-medical-center-338959/departments/pharmacy-dlp-180341). Review the manually maintained facility list in `wa_pharmacies.py` when locations change. Kaiser Northwest is separate.

## Map and county checks

County assignments prioritize the [Census geocoder](https://geocoding.geo.census.gov/geocoder/geographies/addressbatch), then the CHPW directory and any co-located desk, then the statewide ZIP crosswalk. The [Census point lookup for Suncrest](https://geocoding.geo.census.gov/geocoder/geographies/coordinates?x=-117.5628281&y=47.8107629&benchmark=Public_AR_Current&vintage=Current_Current&format=json) resolves a shared ZIP only while its NPI, street and coordinates remain unchanged. A fallback ZIP spanning counties sets `zipApproximation`. Census coordinates require a matching state and ZIP plus an exact result or the same street without a suite number. A unique matching Regence street address can supply an approximate pin near the ZIP center. Other locations remain searchable without a pin.

Review any drop in results, older source dates, new directory layout, or ambiguous co-located stores before publishing. The refresh checks its inputs and coverage before replacing county files. Only directories explicitly supporting the selected plan and year can drive the plan-specific filter.
