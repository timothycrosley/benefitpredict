# Sanford Health Plan network evidence

Reviewed 2026-12-25 for North Dakota 89364 and South Dakota 31195.
The 32 individual-market 2027 plans below cover 496 ND and 576 SD county
listings on the coordinator's backlog. **Hold all 1,072** for prices.
The issuer's directory and provider manual support network identity, but
the public TiC index uses short numeric plan IDs. No public link to its
specific contracts for these HIOS IDs was established.

| 2027 product prefixes | Filed plans | Directory tier | Manual network | Distinct directory NPIs per plan |
| --- | ---: | --- | --- | ---: |
| 89364ND009, 31195SD008 | 8 each | SHPTRUE | Focused | 13,225 |
| 89364ND012, 31195SD011 | 8 each | SIMPLICITY | Broad | 35,898 |

## Source trail

- [Sanford machine-readable directory index](https://tools.sanfordhealthplan.com/json/index.json),
  [plans](https://tools.sanfordhealthplan.com/json/plans.json) and
  [providers](https://tools.sanfordhealthplan.com/json/providers.json).
  Used the December 20 retained files and rechecked the index December 25.
  Match filed 14-character HIOS IDs and year 2027 explicitly. Count each NPI
  once per plan. No conflicting directory tiers observed. The separate
  1.98 GB directory was outside this check.
- The [provider manual](https://www.sanfordhealthplan.com/-/media/files/documents/providers/forms/399-630-665-booklet-downloadable-version-shp-provider-manual-8_5x11.pdf#page=10)
  (printed page 9, PDF page 10) ties products to network names. Broad also
  serves other products. The manual explains that network membership can change.
- The [transparency page](https://www.sanfordhealthplan.com/transparency-in-coverage-rule)
  linked [October](https://downloads.sanfordhealthplan.com/2026-10-20_SHP-SANFORD-HEALTH-PLAN_index.json.zip).
  The [November](https://downloads.sanfordhealthplan.com/2026-11-20_SHP-SANFORD-HEALTH-PLAN_index.json.zip)
  and [December](https://downloads.sanfordhealthplan.com/2026-12-20_SHP-SANFORD-HEALTH-PLAN_index.json.zip)
  dated ZIPs are also public on the issuer host. All three repeat the
  individual ID sets below, labelled HIOS with generic plan names. The
  fourteenth and fifteenth entries in December have only out-of-network
  disclosures. Match by URL, as the December reporting structure array
  puts file 4 third.
- December 25 HTTP 206 bytes 0 through 2097151 from each ZIP below contained
  complete provider references followed by one truncated reference. The
  importer discards that last reference. Header date 2026-12-16 and version
  2.0.1 describe this disclosure, without proving plan-year 2027 prices.

| File | Individual IDs | Complete references | Broad groups | Focused groups | Same-plan NPIs, Broad | Same-plan NPIs, Focused |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [4](https://downloads.sanfordhealthplan.com/2026-12-20_SHP-SANFORD-HEALTH-PLAN-4_in-network-rates.json.zip) | 15 | 643 | 518 | 3 | 23,814 | 404 |
| [5](https://downloads.sanfordhealthplan.com/2026-12-20_SHP-SANFORD-HEALTH-PLAN-5_in-network-rates.json.zip) | 15 | 573 | 440 | 5 | 22,312 | 821 |
| [6](https://downloads.sanfordhealthplan.com/2026-12-20_SHP-SANFORD-HEALTH-PLAN-6_in-network-rates.json.zip) | 30 | 641 | 488 | 3 | 21,332 | 1,357 |

Each same-plan column counts distinct sampled NPIs matching one filed plan in
that network. Counts were identical for all 16 plans per tier. A provider
reference can have several names. All three samples overlap both networks.
Sampling order is arbitrary. Neither counts nor names select an internal
plan ID. Keep this evidence separate from older pooled Sanford results.
Revisit with a payer-issued plan crosswalk or a direct HIOS disclosure.

## Offline reproduction

The coordinator can run the following with the existing checkout and
verified storage. The command reads one local directory stream and writes
aggregates only. It requires ijson and pdftotext.

```sh
python -B -m scripts.discovery_sanford build/discovery-sanford \
    /mnt/benefitpredict/raw/parity20 \
    $BP_REFERENCE_BUILD/parity20/filings-2027.csv \
    > build/discovery-sanford/review.json
python -B -m unittest tests.test_discovery_sanford
```

Supply `manual.pdf`, `cms.json`, `dec.zip` and `file4.part` through
`file6.part` from the URLs above. SHA-256 pins are in the importer.
`review.json` includes every HIOS ID and each sampled group mapped to
either network, keyed by (file URL, provider_group_id). Never join a
provider group ID across files. No negotiated rates were retrieved.
