# Harvard Pilgrim New Hampshire 2027 formulary evidence

December 25, 2026. Indexed official materials and existing source
mappings only. No files downloaded or drug data scanned.

The [individual-market broker page](https://www.harvardpilgrim.org/broker/individual-market-resources)
lists both 2027 Core NH designs. The title pages of the
[Core NH 4-Tier](https://contenthub-aem.optumrx.com/content/dam/contenthub/rx-assets/en/documents/clients/harvard-pilgrim/hphc-formulary-documents/2027-oe/HPHC-NH-4T-Comprehensive.pdf#page=1)
and [Core NH 5-Tier](https://contenthub-aem.optumrx.com/content/dam/contenthub/rx-assets/en/documents/clients/harvard-pilgrim/hphc-formulary-documents/2027-oe/HPHC-NH-5T-Comprehensive.pdf#page=1)
2027 lists agree with the two sources pinned in
[the retail normalizer](../scripts/national_nh_rx.py).

## Independent schedule checks

The issuer's [January 1 individual schedule roster](https://www.harvardpilgrim.org/enroll/2027-nh-individual-sob-sbc)
separates on-exchange, off-exchange and reduced-cost designs.
The following issuer schedules explicitly name Core NH 5-Tier on
page 9. The PD IDs match the SBC document IDs in
[the retained plan map](../scripts/national_nh_rx.json).
The HIOS linkage comes from that map. The MD identifiers below
come from matching the schedule title in the issuer roster.
Do not join by row position or by metal alone.

| HIOS and variant | Schedule | Roster ID | Exchange section |
| --- | --- | --- | --- |
| 59025NH0370110-01 | [PD0000202642](https://www.harvardpilgrim.org/eoc-document/sob/PD0000202642#page=9) | MD0000201756 | Base |
| 59025NH0370111-01 | [PD0000202647](https://www.harvardpilgrim.org/eoc-document/sob/PD0000202647#page=9) | MD0000201758 | Base |
| 59025NH0370113-01 | [PD0000202657](https://www.harvardpilgrim.org/eoc-document/sob/PD0000202657#page=9) | MD0000201760 | Base |
| 59025NH0370115-06 | [PD0000202702](https://www.harvardpilgrim.org/eoc-document/sob/PD0000202702#page=9) | MD0000201781 | CSR 94 |

The existing map assigns 59025NH037 suffixes 0110, 0111, 0113,
0115, 0117 and 0118 to five tiers. Suffixes 0119, 0120 and 0121
use four. It retains separate charges for variants 04, 05 and 06
of 0113, 0115 and 0120. The remaining 14 schedules lacked independent
exact PD tier confirmation in this indexed search. Older same-name
plans and off-exchange duplicates cannot fill that gap.

The [commercial status notice](https://www-cd.point32health.org/documents/drug-status-changes-010127-commercial#page=1)
takes effect for fills from January 1, 2027. It includes Core NH in
[the change tables](https://www-cd.point32health.org/documents/drug-status-changes-010127-commercial#page=4).
Check current list and design before applying a change. Neither that
family label nor [the four machine-readable pages](discovery-rx-exact.md)
assigns a specific drug to a cost tier across all nine parents.
