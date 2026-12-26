# AmeriHealth Caritas Next 2027 pharmacy tiers

Each indexed member page below explicitly associates Signature plans with
the four-tier list and the other designs with six tiers, effective January 1,
2027. Each HIOS base ID also passes a separate count of distinct drug tier
labels in the retained issuer files. The issuer plan record dates are earlier
than the effective date. The state page links were reviewed through indexed
search only and have no local digest.

| State and issuer update | HIOS prefix | Four-tier endings | Six-tier endings | Excluded off-marketplace endings |
|---|---|---|---|---|
| [Indiana](https://www.amerihealthcaritasnext.com/in/members/find-a-provider-or-pharmacy) Sep 15, 2026 | 11003IN001 | 0009, 0010, 0011 | 0001, 0002, 0004, 0005, 0006, 0007 | 0003, 0008 |
| [Ohio](https://www.amerihealthcaritasnext.com/oh/members/find-a-provider-or-pharmacy) Sep 14, 2026 | 10337OH001 | 0013, 0014, 0015 | 0001, 0003, 0004, 0006, 0008, 0009 | 0005, 0010, 0011, 0012 |
| [Delaware](https://www.amerihealthcaritasnext.com/de/members/find-a-provider-or-pharmacy) Sep 8, 2026 | 72760DE001 | 0002, 0003, 0004 | 0006, 0008, 0009, 0013, 0014, 0015 | 0005, 0010, 0011, 0012 |
| [Louisiana](https://www.amerihealthcaritasnext.com/la/members/find-a-provider-or-pharmacy) Sep 8, 2026 | 38246LA001 | 0002, 0003, 0004 | 0001, 0006, 0008, 0009, 0015 | 0005, 0010, 0011, 0012 |

The initial four-state run on the private review-89ij5u66 inventory produced
`build/discovery-acnext-v2/tiers.json` has SHA-256
`105d34ca5cb00d6b396b0c92d91a9bd65f480339e2991813f932e949a8338668`.
It preserves input digests, dated source URLs, names, summary and formulary
links. Test with `python -B -m unittest tests.test_discovery_acnext_tiers`.

Match on 2027 membership in years because Delaware and Louisiana contain
multi-year records. Require identical SBC and formulary URLs for the
existing -01 library record. Each tier has separate monthly retail and
three-month mail entries. Count labels once. The six-tier designs add
non-preferred generic and non-preferred specialty. No drug lists were
downloaded and no drug-level exclusions or cost sharing are inferred.
The 12 four-tier and 23 six-tier plans cover 138 and 251 existing
plan–county pairs respectively. No new county or pricing credit.

## Seven-state replay

Use `python -B -m scripts.discovery_acnext_tiers` with review-bzrm25or. The script also includes the [North Carolina, Florida and South Carolina crosswalk](discovery-acnext-formulary.md). The December 25 output `tiers-seven.json` has SHA-256 `d3eabf13c0429fafe1d56e0656a782ceeb5fea153d18fb86e43c94c42989bfc4`.

All 59 current base IDs appear in both 4T and 6T drug metadata. Match the plan JSON to the exact -01 summary URL, check the tier and channel matrix, and use the issuer rule for January 1, 2027. The result selects the four-tier family for 21 Signature plans covering 405 county listings and the six-tier family for 38 others covering 696. Hold 26 off-marketplace IDs and four extra drug metadata IDs. South Carolina's older update date remains explicit. Each selected filename is a candidate for content validation. The declared drug hashes come from the inventory. This check did not open the 14 drug files or verify their effective dates. Do not infer an enrollee price or assume that the prior-year section of a file applies to the new plan year.
