# Private Vermont household premiums

The 2027 comparison covers 26 exchange plans in each of Vermont’s 14 counties.
Each monthly dollar amount covers the entire selected household before subsidies.
Use the tier that corresponds to the household’s eligibility. Check eligibility
and availability with the exchange. Both catastrophic plans are outside this
comparison. No age curve, tobacco surcharge or member-by-member addition applies
to the figures returned here.

| Tier | Household |
| --- | --- |
| `individual` | One person |
| `couple` | Couple |
| `parent` | One adult and children |
| `family` | Couple and children |

Pass a private package root with `manifest.json` and `VT/family.parquet`.
Open its `index.html` for an offline comparison or use the local reader.

```python
from pathlib import Path
from benefitpredict.dataset import Dataset

package = Path("/path/to/private/package")
market = Dataset(package / "VT")
for row in market.family_premiums(county="50001", year=2027, tier="parent"):
    print(row["plan_id"], row["name"], row["gross_usd"])
```

The reader accepts a five-digit county FIPS, an integer year and one of the
package’s `tiers`. It checks the state file against `family` in the manifest,
returns matching rows in gross premium order and rejects duplicate plan
quotes. `gross_cents` is an integer and `gross_usd` is a decimal. Missing
county or year matches yield no rows. No network connection is needed.

## Verification

The builder replays the [Blue Cross chart](https://www.bluecrossvt.org/documents/2027-individual-and-family-plans-chart)
and [MVP chart](https://www.mvphealthcare.com/-/media/project/mvp/healthcare/documents/placemats/2027/vt/individual/2027-vt-individual-product-placemat.pdf).
It excludes direct-purchase Silver prices. The four MVP Silver plans use
the retained [Vermont Health Connect exchange figures](https://info.healthconnect.vermont.gov/sites/vhc/files/documents/2027-PCB-Silver.pdf#page=2).
Access to the state site returned HTTP 403 during this check, so the builder
uses the previously reviewed exchange values for those four plans. Their
`source_sha` identifies the retained county catalog. For other products it
identifies the issuer PDF.

The published indicator, exact marketing name elements, metal, annual filing,
local ID and eight federal rate fields must agree with each county catalog.
The primary subscriber and couple rates with one, two and three dependents
must agree within each group before combining them into the two child tiers.
CMS records carry distinct published and system-validated life-cycle labels.
They corroborate the household amounts and identity only. They do not
establish a provider network, enrollment eligibility or rate approval.

Run `uv run --frozen python -m scripts.marketplace_vt_family` from the repository
root with the private sources mounted and Poppler available. The builder
verifies the retained inputs before replay and prints the unique private output
directory. Keep this package outside public releases.
