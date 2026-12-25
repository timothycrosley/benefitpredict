# SummaCare Ohio individual variants

Reviewed December 25, 2026. The immutable review-szr868bk inventory's
library_design entries associate the following exact -01 IDs with the
linked summaries. Both indexed issuer summaries give January 1 through
December 31, 2027 coverage. The catalog identifies SCConnect.

| Standard exchange ID | 2027 summary | December individual rate index structures for 04, 05, 06 respectively |
| --- | --- | --- |
| 52664OH1530030-01 | [Silver 7000 with three free PCP visits](https://www.summacare.com/-/media/project/summacare/website/Document-Library/SBCs/IFP/2027/SummaCare-Silver-7000-with-3-Free-PCP-Visits-SBC.pdf#page=1) | 397, 420, 400 |
| 52664OH1540004-01 | [Silver 6000 with three free PCP visits and adult vision](https://www.summacare.com/-/media/project/summacare/website/Document-Library/SBCs/IFP/2027/SummaCare-Silver-6000-with-3-Free-PCP-Visits-and-Adult-Vision-Exam-SBC.pdf#page=1) | 403, 419, 401 |

## Rate routing hold

The only SummaCare input in `build/market-links.json` is the
[December 1, 2026 index](https://files.myplancentral.com/TIC/TOC/2026-12-01_SummaCare_index.json.gz),
key `4e1d537e6d5f84d3a8e12fa5fe98275f80e21016e64ac5e96abc1e09c160f94a`.
No September observation was available for comparison. The six
zero-based structures above each have a matching individual HIOS entry
at position zero. Neither target has a standard 01 entry there.
All six use link set
`474b9ee60f16d0053dbc6ba4bb33dfece24294f0d1b8ce90c588a69fd1ac0200`.
For each base, hashing the 40 distinct exact routes in the inventory as
UTF-8 URLs with SHA-256 reproduces this set. Eleven other screened
01 entries share it. This is evidence of common file locations only.

Both targets have four existing county entries, Medina 39103, Portage
39133, Stark 39151 and Summit 39153. The current_basket route basis
is exact and direct is zero throughout. Retain the difference between
a base-level match and exact standard variant evidence. No direct
standard rate, new county or 2027 participating site was established.

## Historical evidence

The directory_lead table includes both base IDs in each annual plan
file. These are metadata digests from directory_file.

- [2026 plans](https://files.myplancentral.com/ACA/PLANS-2026.json)
  `e0c2f690b45e65d2211bb44adf89cf86d8bc27d41196c87dab965fadd70473d7`
- [2027 plans](https://files.myplancentral.com/ACA/PLANS-2027.json)
  `2b4d7b0d33e7d98813c6089129504a9696549e1541d7681b35d5ce819fdecee7`

Each ID has 28 provider file leads for 2026 and none for 2027 in the
snapshot. The [issuer document list](https://www.summacare.com/individual/plan-benefits/plan-documents)
names both designs for 2026. The [prior Silver 6000 adult vision summary](https://www.summacare.com/-/media/project/summacare/website/Document-Library/SBCs/IFP/2026/2026-SBC-SummaCare-Silver-6000-with-3-Free-PCP-Visits--Adult-Vision-Exam.pdf#page=1)
shows calendar 2026 by name. No prior-year -01 negotiated rate is inferred.
No rate files or external documents were downloaded.
