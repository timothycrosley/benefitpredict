# Parent plan drug records

December 25, 2026. Run `python -B -m scripts.discovery_rx_exact` on the pinned private inputs under the verified data volume after coordinating 14.3 MB of local reads. Use a clean ignored build output path. No published retrieval date or row update date is available for these files. Effective use requires separate evidence. Identify records by full 2027 parent HIOS and RxNorm. Flags represent prior authorization, step therapy and quantity limit in that order. Each row is checked for conflicts before grouping. Keep reduced-cost variants and pharmacy availability separate.

## New Mexico

The [BCBSNM drug file](https://www.bcbsnm.com/aca-json/nm/drugs_nm-1.json) overlaps the integration team's national_nm_retail source. Its existing normalizer retains an unknown tier when missing. Among 3,831 records, 36 have no 2027 target. Six 75605NM039 parents have 3,795 literal tiers apiece, with 350 prior authorization, one step therapy and 1,631 quantity limit flags per plan. Parents 0243 and 0244 lack a tier on all 3,794 observed entries and have no 2027 link for 860654. Do not inherit terms. The strict all-parent subset is empty.

## Washington

The [Ambetter WA drug file](https://api.centene.com/ambetter/reference/drugs-AMB-WA.json) supplies 4,207 distinct matching records across nine 61836WA005 parents. Three hundred remaining rows lack a 2027 match. Per plan, 826 rows mark prior authorization, 79 step therapy and 1,895 a quantity limit. All nine agree on literal terms. The strict common vocabulary accepts 2,449 GENERIC records. Keep 1,758 other labels in the separate literal output, including 383 combined generic and brand labels. No explicit medical-service tier or conflicting flags in these two checks. No interpretation of an absent medical flag is intended.

## New Hampshire

Run `python -B -m scripts.discovery_nh_pages` on the pinned local issuer index and immutable catalog. Each retained filename is derived from the full issuer-provided URL. Only the sanitized [base URL](https://www.harvardpilgrim.org/cmsjson/rest/drugs.json) and page order are reported. The four different files previously flagged by the [collision audit](discovery-rx-overlap.md) are pages 1 through 4. Counts in order are 1,000, 1,000, 1,000 and 981. Eight distinct endpoint records all have nine exact 2027 parent links. Only the first and last 16 KiB per page were read. Whole-file hashes are declared metadata. No evidence here settles interior overlap or drug-specific cost tiers. Preserve the existing national_nh_rx Core NH four- and five-tier document distinction.
