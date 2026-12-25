# Oscar South Carolina 2027

Reviewed December 25, 2026. The [broker plan page](https://www.hioscar.com/brokers/plans)
publishes the [grid](https://cdn.sanity.io/files/jnbz686p/hioscar_production/90723f5026808b8a6f69cfaf9fbfc2fd12e540b6.pdf)
and [two-page network overview](https://cdn.sanity.io/files/jnbz686p/hioscar_production/e8ba989857caa55059a1f122f01cd6dcf7da985f.pdf).
The [plan forms](https://www.hioscar.com/forms/2027/sc)
match 29 federal SBC URLs, comprising 14 base and 15 reduced-cost-sharing
variants. Each grid name, service area and SBC belongs to product
59798SC001 on the single Individual South Carolina HMO network.
The [directory](https://www.hioscar.com/search/?networkId=075&year=2027)
uses network 075. The [issuer plan file](https://d3ul0st9g52g6o.cloudfront.net/ffm/plans.json)
has all 14 HIOS IDs, names and year. The six whole SCS001 counties yield
84 existing plan-county pairs. Do not expand them to hospital locations.

The overview lists 15 hospitals in nine counties. Five hospital counties
are outside the exchange service area. Florence and Marion are served
counties without named hospitals in this overview. County-level hospital
presence alone cannot assign a term. The [December index](https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/20261201_oscar_index.json)
contains neither the product nor an Oscar 075 schedule. No facility
or hospital-unit matches for 59798 were found in the primary inventory.
No broad directory read was made. If a later schedule appears,
[provider file 36](https://d3ul0st9g52g6o.cloudfront.net/ffm/providers_36.json)
has a relevant prefix. The first three records have 34 preferred 2027
HIOS IDs each. Keep IDs beyond the 14 verified exchange bases separate.

Use the URLs and filenames in `scripts/discovery_sc.py`. The broker page
is reused from the Virginia effort. PDFium reads the issuer's unusual
PDF cross-reference table directly. Reproduce with the Python environment
containing pdfplumber and pypdfium2.

```bash
python -m scripts.discovery_sc /mnt/benefitpredict/raw/parity20 build/discovery-sc build/discovery-va > build/discovery-sc/review.json
```
