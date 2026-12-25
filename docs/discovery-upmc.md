# UPMC Health Network’s 2027 individual plan crosswalk

Reviewed December 25, 2026 from the retained [Pennsylvania decision and exhibits](https://www.pa.gov/content/dam/copapwp-pagov/en/insurance/documents/posted-filings-reports-orders/aca-health-rate-filings/plan-year-2027/individual-market/upmchn-rate-change-decision-indv-mkt.pdf).
The public decision concerns UPMC Health Network, Inc., individual exchange
issuer 16481. It explains why the prior disclosure index lists 16322.

* Page 15 describes the individual policy migration from UPMC Health Options
  (16322) to UPMC Health Network (16481), effective January 1, 2027.
* Table 10 on pages 35–36 maps all 40 prior exchange plans into 37 successors
  and identifies 14 new plans. Three successors each have two predecessors.
  Retain every predecessor and count each successor only once.
* Page 67 gives 798 county listings for the 51 plans. These match the
  [preliminary CMS Plan Finder extract](https://downloads.cms.gov/files/2026-10-20-synthesis.zip).
  The four network and area pairs agree with the earlier Pennsylvania
  exchange public use file. Compare the issuer and policy crosswalk first.
  Network IDs alone can repeat across carriers.

| 2027 network | 2027 area | Label | Product | Plans | Counties |
| --- | --- | --- | --- | ---: | ---: |
| PAN006 | PAS004 | Partner | 16481PA012 | 15 | 16 |
| PAN007 | PAS005 | Select | 16481PA012 | 15 | 6 |
| PAN008 | PAS007 | Premium West | 16481PA005 | 15 | 26 |
| PAN009 | PAS006 | Premium East | 16481PA005 | 6 | 13 |

## Missing Perry County cells

The reviewed snapshot contains 792 of the 798 rows. Perry County (42099) is
the rightmost column on page 70. Its numeric cells lack dollar signs, and
one is missing a trailing zero. Match the cell’s vertical position to its
plan ID on page 68, check exchange eligibility and require agreement with
page 67. The six results equal the age-21 rates for rating area 9 in
Cumberland, Dauphin and Lebanon. Each of those counties has the same
51 age bands for the corresponding plan. A later catalog change should
trigger a new comparison before using this review.

| HIOS ID | Monthly age-21 premium |
| --- | ---: |
| 16481PA0050105 | $729.77 |
| 16481PA0050106 | $753.36 |
| 16481PA0050115 | $841.98 |
| 16481PA0050116 | $865.56 |
| 16481PA0050125 | $514.40 |
| 16481PA0050126 | $537.98 |

## Historical facility evidence

The [December UPMC index](https://content.upmchp.com/publicweb/table-of-contents/2026-12-01_UPMC-Health-Plan_index.json)
identifies 23 prior exchange HIOS IDs, mapping to 20 successor plans. All
network labels agree, but 19 earlier marketing names contain different
benefit details. None of the 16481 IDs appear directly. The December
file paths point to November 23 disclosures. Product 16322PA004 maps to
Premium file 156527. Product 16322PA005 maps separately to Partner 156590
and Select 156529 according to the plan label.

Only Premium West has retained local outpatient endoscopy summaries for
the matching prior plans. Six prior IDs collapse to five successors in
17 counties. That yields **85 inferred leads** covering 460 plan, county,
procedure and setting combinations. The 184 lower and upper quartile amounts
agree with the retained institutional code and amount records in the source
file. This checks 72 distinct code and amount combinations at file level.
It does not establish current provider participation. Professional prices
with conflicting setting labels, unmatched networks, the separate Standard
issuer and new plans have no positive facility evidence in this review.

## Reproduce offline

Use the discovery checkout and existing storage. The input file is
`raw/parity20/sbc-705e8fc80b45f122` on the data volume. The parser verifies
its hash and reads only the cited pages. The output manifest preserves input
hashes, the prior crosswalk and exact source links. Keep the output private
and choose a fresh directory. Key the CSV by current HIOS ID and county FIPS.
`prior_key` retains all mapped IDs. `index_ids` is the subset that appears in
the disclosure. There are 301 rows with a mapped ID in the index, 253 with
other mapped plans and 244 for new plans. The 85 leads are included in the 301.

```sh
python3 -B -m scripts.discovery_upmc /mnt/benefitpredict site/us \
    $BP_REFERENCE_BUILD/pricecheck19/sources.csv \
    build/discovery-ky/rbis build/discovery-upmc-review
python3 -B -m unittest discover -s tests -p test_discovery_va.py
```
