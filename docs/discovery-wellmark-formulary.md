# Wellmark retained formulary references

December 25, 2026. The two small issuer indexes each contain two
distinct formulary references. Both references collapse to the same
sanitized address within each state. No raw drug files were opened.

| Index in raw/parity20 | SHA-256 |
| --- | --- |
| mr25896IA-e7aeb02924574ab0 | `778fc530d5313660a3300682914293d2f16fd332994a43de763870d8225c3356` |
| mr50305SD-4e07de3471cd2250 | `5d67ac4b157c6f5f05258c3323b6b91f4e7a681f20b7e07d9bedc5d2c28859e8` |

For each original string in the index's formulary list compute
`"drug-" + sha256(value.encode()).hexdigest()[:16]` locally.
Use this as `directory_file.name` and join `directory_lead` on name
in `staging/national-coverage/review-89ij5u66/inventory.sqlite`.
Keep year and full plan ID as separate keys. Ordinals below are
one-based source positions only. No address contents are reproduced.

| Prefix | Position | Retained name | Plan suffixes present in both 2026 and 2027 |
| --- | ---: | --- | --- |
| 25896IA037 | 1 | drug-1841a53284283fe6 | 0002 0003 0005 0006 0010 0011 |
| 25896IA037 | 2 | drug-479c4e06a09a64fa | 0012 0013 0014 0015 |
| 50305SD031 | 1 | drug-e93d0da44ba08d9e | 0001 0002 0003 0004 0008 0009 0010 0011 |
| 50305SD031 | 2 | drug-196c798ee6a87958 | 0005 0006 0007 0012 0013 0014 |

Recorded file digests from the inventory in the same order, without
recomputing from the drug data.

```text
c19ada876ae9d573f506083e5e6e40d983a6fd7e4a24663fe3e6d26b601698cc
6fa4e4afaed3ecfe9dc4218de2690b44a448433e80da502864852e54e65401ad
14ed6569819daf19cab7139e9f5e27cd64ae8d4af5198527509ab4499f3dc874
49752c80ce888bae8e047d9a2c48b150ee20a4e211acd3f4ce2b2d261be5974c
```

The 24 explicit plan IDs are disjoint by file in each year. No HIOS
identifier was found in the original formulary references themselves.
The companion provider and plan entries have retained status 403 and
were not revisited. Use only the recorded plan-year evidence. No
unlisted design, tier, exchange status, drug coverage or price follows
from list order or a shared address.
