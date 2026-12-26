# Rhode Island 2027 individual market review

Run `python -B -m scripts.discovery_rhode` and then
`python -B -m scripts.discovery_rhode_routes` in the private checkout with the
verified data volume. Results are confined to `build/discovery-rhode`.
Run `python -B -m unittest tests.test_discovery_rhode` for synthetic checks.

The [HealthSource RI chart](https://healthsourceri.com/wp-content/uploads/OE2027-IF_English_Web.pdf)
shows whole-dollar monthly quotes for ages 21, 40 and 60 on pages 4–7.
Numeric examples were checked manually against the web PDF on December 25.
No local PDF digest is available. The catalog used a midpoint estimate of
the age-21 premium. The audit instead tests whether the calibrated index
rate in [CMS 2027 URR worksheet 2](https://www.cms.gov/files/zip/urr-puf-2027.zip)
predicts the three printed amounts using the age curve. It also requires
the same company, metal, plan family and contract type, a January 1 renewal,
an individual exchange filing, and a geographic calibration of one.

All 18 chart entries have unique matches across five counties. They are
identity inferences. No premium is replaced. The [BCBSRI issuer page](https://www.bcbsri.com/individual/shop/medical/2027)
confirms all seven PPO names. RI27-02, 15 and 16 have older deductible labels
in the URR. Three alternative filings have different rate triples. The
[regulator's review](https://ohic.ri.gov/regulatory-review/rate-review)
lists the BCBSRI individual form and rate filings as BCBS-134894440 and
BCBS-134900509.

**RI27-13 has a distinct coverage conflict.** The printed amounts of
$492, $629 and $1,335 match 77514RI0010011. The current linked base
SBC excludes most abortion coverage and belongs to the separate
77514RI0010001 variation with $491, $628 and $1,333. The
[issuer's two sets of documents](https://www.nhpri.org/members/commercial-members-individual-family-plans/10001-2027/)
list the standard and cost-sharing versions. The audit checks all four
10011 documents, including term, deductible and covered-service section.
Keep the versions separate. Do not attach 10001 summaries to 10011.
The existing links and comparison remain unchanged.

The [December Blue index](https://steu2prdpblic01.blob.core.windows.net/price-transparency/index/2026-12_BCBSRI_index.json)
supports three individual product groups. The seven PPO designs have a
DRP1 link that returned 404 on a December 25 HEAD request. BDA1 and BCD1
have retained negotiated observations but unverified provider scope.
The [December 22 Neighborhood index](https://files.nhpri.org/mrf/nhp/TOC/2026-12-22_Neighborhood-Health-Plan-Of-Rhode-Island_Index.json)
still points to June 14. The [directory](https://files.nhpri.org/mrf/nhp/InNetwork/)
lists a separate December 14 facility file with 7,490 MS-DRG and 7,580
APC entries, all expiring December 31, 2026. Keep this file unlinked and
out of 2027 estimates. There are no new confirmed service prices.
