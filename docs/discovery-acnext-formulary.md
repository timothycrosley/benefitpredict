# ACNext and First Choice Next 2027 drug-list assignments

December 25, 2026. Indexed official member pages and retained plan
metadata only. Each member page specifies the same rule effective
January 1, 2027. **Signature uses four tiers. Other plans use six.**
The issuer links below serve as evidence of this rule. Each state's
plan JSON points both groups at the same BenefitRx URL, so the URL
alone cannot identify the list.

Append the indicated four digits to the product prefix. The marketplace
column uses issuer marketing and summary filename evidence. Verify
availability independently in the applicable 2027 exchange catalog.

| Issuer rule | HIOS prefix | Signature 4T | Other 6T marketplace | Other 6T off marketplace | Prior Silver Premier excluded |
| --- | --- | --- | --- | --- | --- |
| [NC](https://www.amerihealthcaritasnext.com/nc/members/find-a-provider-or-pharmacy) | 17414NC001 | 0007 0008 0009 | 0004 0011 0013 0014 0020 | 0010 0015 0016 0017 | 0012 |
| [FL](https://www.amerihealthcaritasnext.com/fl/members/find-a-provider-or-pharmacy) | 67926FL001 | 0002 0003 0004 | 0001 0006 0008 0009 0015 | 0005 0010 0011 0012 | 0007 |
| [SC](https://www.firstchoicenext.com/members/find-a-provider-or-pharmacy) | 73107SC001 | 0002 0003 0004 | 0001 0006 0008 0009 0015 | 0005 0010 0011 0012 | 0007 |

All nine Signature plans have distinct generic, preferred brand,
nonpreferred brand and specialty tiers. All 27 others add nonpreferred
generic and nonpreferred specialty. Each tier repeats with mail order
true and false. The 36 records include 12 off-marketplace plans.
The 3 excluded Premier records omit 2027 in `years`.
South Carolina's 12 current records explicitly include 2027 and 2027
SBC URLs despite an older last-update field. Preserve that discrepancy.

## Retained evidence

Use `staging/national-coverage/review-89ij5u66/inventory.sqlite` in
read-only immutable mode. Each retained digest matched the bytes, and
2027 plan IDs agreed exactly with `directory_lead` by file name.

| Plan metadata | Last updated | SHA-256 |
| --- | --- | --- |
| [plan-2faf19b81d1c2c94](https://www.amerihealthcaritasnext.com/content/dam/amerihealth-caritas/acnext/json/plans/amerihealthcaritas_north_carolina_inc_plans.json) | 2026-09-11 | `7193c38ccd0ecd1355ffc87856c1ac173607231f5849d049ca597200897a5db4` |
| [plan-0de04eff2a333425](https://www.amerihealthcaritasnext.com/content/dam/amerihealth-caritas/acnext/json/plans/amerihealthcaritas_florida_inc_plans.json) | 2026-09-09 | `9789e073618d83218b62a719104d5080fe1079e97b4118be26203b09707c8a29` |
| [plan-8b94f342c82ea93e](https://www.firstchoicenext.com/content/dam/first-choice/next/json/select_health_of_south_carolina_inc_plans.json) | 2025-09-05 | `634aa430522e9bb224729374bf6a7dee5a321c9b0700166be53e4494a8c5c29a` |

Offline replay from the mounted volume root using the pinned plan files.

```python
import json
from pathlib import Path

base = {"GENERIC", "PREFERRED-BRAND", "NON-PREFERRED-BRAND", "SPECIALTY"}
extra = {"NON-PREFERRED-GENERIC", "NON-PREFERRED-SPECIALTY"}
for source in ("2faf19b81d1c2c94", "0de04eff2a333425", "8b94f342c82ea93e"):
    for r in json.loads(Path("raw/parity20/plan-" + source).read_bytes()):
        if 2027 not in r["years"]:
            continue
        assert r["plan_id_type"] == "HIOS-PLAN-ID"
        assert "/2027/" in r["summary_url"]
        signature = "Signature" in r["marketing_name"].split()
        assert signature == ("-signature-" in r["summary_url"])
        off = "Off-Marketplace" in r["marketing_name"]
        assert ("-off-marketplace" if off else "-on.pdf") in r["summary_url"]
        tiers = base if signature else base | extra
        pairs = [(v["drug_tier"], v["mail_order"]) for v in r["formulary"]]
        assert len(pairs) == 2 * len(tiers)
        assert set(pairs) == {(t, m) for t in tiers for m in (True, False)}
        print(r["plan_id"], "off" if off else "on", len(tiers))
```

No claim about specific covered drugs, NDCs, prices or medical networks
follows from this assignment.
