# Florida Blue private professional verification

The [issuer directory index](https://www.bcbsfl.com/DocumentLibrary/Providers/cms/index.json)
returned 200 on December 25, 2026. Its 2027 plan file returned HTTP 404.
The [medical disclosure index](https://d1hgtx7rrdl2cn.cloudfront.net/mrf/toc/FloridaBlue_Health-Insurance-Issuer_index.json)
returned 200. Its December 21 product routes agree with November 21. Both
identify ten-character HIOS products. The 45 retained directory files list
preferred clinician participation for exact 2027 HIOS plans. These checks
support existing **product-level** rates only. Do not promote direct plan
links, estimate patient costs or publish records.

| November 2 file | 2027 products in candidate | Plans | Corroborated offerings / eligible | Plan–county–codes | With 3+ practices in one role |
|---|---|---:|---:|---:|---:|
| MBI myBlue | 30252FL007, 019, 020 | 18 | 594 / 1,062 | 8,622 | 2,988 |
| BCR BlueCare | 30252FL014 | 25 | 390 / 600 | 5,642 | 2,146 |
| IBO BlueOptions | 16842FL026 | 14 | 518 / 938 | 8,274 | 2,604 |

The 22,538 combinations are distinct within plan, county and service.
Do not add them to the count of existing prices. Only 28 BlueOptions
offerings met these checks for 99213. No other panel did for that code.
Another 1,098 eligible offerings had no qualifying local match. Hold nine
other myBlue plans and 19 BlueSelect plans outside these supported products.

The reader retained 4,451,840 basket terms in 176 seconds of processing.
Require a single unmodified, negotiated fee-for-service professional
amount per group, universal CSTM-00 place of service with setting both,
and expiration on or after January 1, 2027. This does not establish an
office location or a specific facility fee. The single-network candidate
must agree on disclosure, snapshot, cents, billing organization, county,
role and code. Verify the raw group and EIN against the private practice
crosswalk. Require individual NPI, registry specialty, city, ZIP, plan and
current issuer directory evidence. An independent comparison of all
87,191 selected witnesses to normalized rates and directory rows found
zero missing matches. The report excludes institutional rates.

## Repeat privately

From the project Python environment with PYTHONPATH=src, run the following
modules in order. Retain all private paths on the verified data drive.
The pinned reader and indexed inputs are required. The raw directory
contains index.json, FloridaBlue_Health-Insurance-Issuer_index.json and
attempts.json with time, URL, checksum, status and failure type.

```sh
python -m scripts.marketplace_floridablue_rates
python -m scripts.marketplace_floridablue "$RAW_DIR" "$PARITY20_MANIFEST"
python -m scripts.marketplace_floridablue_verify "$OPD_RESULT" "$FL_BASE_PARQUET" "$FL_CANDIDATE"
```

The directory report hashes all 45 inputs, filtered addresses, catalog and
attempt log. Each panel's evidence file records the registry, identity,
candidate, directory, source and report hashes. Join supported rows to
catalog on both plan_id and county within panel. Units retain separate
roles and practice counts. Deduplicate by plan_id, county and code for
coverage totals.
