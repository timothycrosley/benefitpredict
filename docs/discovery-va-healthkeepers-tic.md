# Virginia HealthKeepers 88380 medical disclosures

December 25, 2026. Existing indexed metadata and public issuer search
results only. No rate files opened, new transfers or endpoint retries.

[Anthem's disclosure page](https://www.anthem.com/machine-readable-file)
describes monthly updates. The [file search](https://www.anthem.com/machine-readable-file/search//)
separates employer and out-of-area results. The retained Anthem Inc
index is dated December 1, 2026, with declared SHA-256
`67b414c8b950d64ebd2f7a595e1089e5f3c5316a3c7d848590fc0f249f96c755`.
No separately indexed Carelon, HealthKeepers or other delegated
issuer file tied explicitly to 88380 individual coverage was found.

## Retained routes

Use immutable `staging/national-coverage/review-89ij5u66/inventory.sqlite`.
For each of 15 plans, the 407 exact URLs resolve to the same set of
20 recorded SHA-256 values. Check the URL-level detail on
`88380VA0990015` and `88380VA0990054` to compare the two networks.

```sql
select r.plan, count(distinct r.url), count(distinct s.sha)
from routes r join source s on s.url = r.url
where r.plan glob '88380VA*' and r.basis = 'exact'
group by r.plan;

select sha, count(distinct plan)
from evidence
where plan glob '88380VA*' and basis = 'exact'
group by sha;
```

For each direct URL in the 0015 set, filter `routes` by the full URL
and exact basis, grouping by the first seven plan characters. These
counts describe the staged inventory only.

| Anthem direct file stem | Parts | Issuer-state prefixes per part | Plans per part |
| --- | ---: | ---: | ---: |
| VA_HXCGMED0000 | 9 | 1 | 15 |
| VA_HXDHMED0000 | 1 | 1 | 15 |
| VA_JBKYMEDTR00 | 1 | 1 | 15 |
| VA_BCPIMEDD316 | 9 | 10 | 94 |

Prioritize the first eleven files for retained label and contract
checks. For 0015, each of the nine VA_BCPIMEDD316 parts matches
the recorded digest of the same numbered December 425_61B0 part
on 43 BCBS hosts. Those 387 URLs add no independent file.
The tenth 425_61B0 part has recorded SHA-256
`7213109453c0abb46ef406a5a5c91f3182040740856ee675389680411a05e01d`
and no 88380 evidence row. Do not attach it by ordinal. Other
same-HIOS references requiring year review remain outside this count.

The [issuer launch bulletin](https://files.providernews.anthem.com/3264/VABCBS-CM-044792-23-EXPRESS-VA-Pathway-X-Dec-NL-Artcl_FINAL.pdf#page=1)
describes the use of an existing network for the 2024 tiered offering.
It cannot establish current tier designation. The
[2027 contract checks](discovery-va-tiered.md) preserve separate
designated PCP and hospital requirements. Shared hashes do not
distinguish VAN001 and VAN002 or resolve provider participation,
billing entity, payment terms or conflicts. No new prices credited.
