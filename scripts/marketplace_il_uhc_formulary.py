"""Offline Illinois UHC 2027 formulary audit, restricted to exact parent HIOS IDs."""

import hashlib
import json
import re
from collections import Counter

from scripts.national_verify import require
from scripts.wa_storage import ROOT

FILE = ROOT / "raw/parity20/rx-79cf0ef530545e3b"
SHA = "9d9fb16e3da4e5a174474b18b0d2ef45c1f36a930b8f04475c4ea05a01e11d2a"
SIZE = 20_826_506
SOURCE = "https://legacy.providerlookuponline.com/mrf/optumrx/drugs/2877216/JSON_Drugs_UHCILEX_HIX.json"
SUPPLY = "35e26f593fd3992bafecfbb28bc7af245bc2119e0f4615941aa103a4d6fcd9a7"
FLAGS = ("prior_authorization", "step_therapy", "quantity_limit")
MEDICAL = "MEDICAL-SERVICE-DRUGS"
TIERS = {
    "PREFERRED-GENERIC",
    "PREFERRED-BRAND",
    "NON-PREFERRED-BRAND",
    "ZERO-COST-SHARE-PREVENTIVE",
    "SPECIALTY",
    MEDICAL,
}
SCOPE = (
    "2027 parent plan IDs only. Retrieval and update dates are unknown. The source has no plan names or CSR variants. "
    "Tiers and restriction flags are publisher labels. Verify the exact drug and pharmacy before use. "
    "Preventive labels do not establish eligibility or a zero dollar cost."
)


def plans(db):
    rows = [
        tuple(row)
        for row in db.execute("""select county,plan,name,metal,sha,submission from official_supply
       where state='IL' and plan like '42529IL%' order by plan,county""")
    ]
    require(
        hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()
        == SUPPLY,
        "Illinois UHC supply drift",
    )
    titles = {pid: (name, metal) for _, pid, name, metal, *_ in rows}
    require(
        len(titles) == 18
        and Counter(row[1] for row in rows) == dict.fromkeys(titles, 31),
        "Illinois filing roster",
    )
    cross = {}
    for pid, detail in db.execute(
        "select plan,detail from preliminary_plan where state='IL' and issuer='42529'"
    ):
        obj = json.loads(detail)
        require(
            all(
                obj.get(k) == v
                for k, v in {
                    "hios_id": pid,
                    "issuer": "42529",
                    "product": pid[:10],
                    "state": "IL",
                    "year": "2027",
                    "exchange": "Both",
                    "published": "Yes",
                    "validation": "Issuer Validated",
                    "effective": "2027-01-01",
                    "expiration": "2027-12-31",
                    "network": "ILN011",
                    "service_area": "ILS011",
                }.items()
            ),
            "Illinois plan eligibility mismatch",
        )
        cross[pid] = (obj["name"], obj["metal"])
    require(cross == titles, "Illinois plan name or metal mismatch")
    return sorted(titles)


def filter_rows(rows, ids):
    """A single shared view requires identical terms for every eligible plan."""
    expected = set(ids)
    require(
        expected
        and len(expected) == len(ids)
        and all(re.fullmatch(r"42529IL00[78][0-9]{4}", p) for p in ids),
        "Invalid parent HIOS roster",
    )
    drugs = {}
    held = {}
    medical = []
    seen = set()
    total = 0
    for row in rows:
        require(set(row) == {"rxnorm_id", "drug_name", "plans"}, "Unknown drug fields")
        rx, name = row["rxnorm_id"], row["drug_name"]
        require(
            isinstance(rx, str)
            and re.fullmatch(r"[1-9][0-9]*", rx)
            and rx not in seen
            and isinstance(name, str)
            and name.strip()
            and name.isprintable(),
            "Invalid drug name or duplicate RxNorm",
        )
        seen.add(rx)
        terms = {pid: [] for pid in ids}
        for link in row["plans"]:
            total += 1
            require(
                set(link) == {"plan_id", "plan_id_type", "years", "drug_tier", *FLAGS}
                and link["plan_id_type"] == "HIOS-PLAN-ID"
                and link["plan_id"] in expected
                and link["years"] == [2027]
                and type(link["years"][0]) is int
                and link["drug_tier"] in TIERS
                and all(type(link[k]) is bool for k in FLAGS),
                "Invalid HIOS, year, tier or restriction",
            )
            terms[link["plan_id"]].append(tuple(link[k] for k in ("drug_tier", *FLAGS)))
        require(all(terms.values()), "Incomplete plan coverage")
        variants = {t for group in terms.values() for t in group}
        if len(variants) != 1 or any(len(group) != 1 for group in terms.values()):
            # Never resolve competing tiers or permissions by order or majority.
            held[rx] = terms
            continue
        (common,) = variants
        if common[0] == MEDICAL:
            medical.append(rx)
            continue
        drugs[rx] = {
            "drug_name": name,
            **dict(zip(("drug_tier", *FLAGS), common, strict=True)),
        }
    require(seen, "Empty drug file")
    return drugs, {
        "raw_rows": total,
        "distinct_rxnorm": len(seen),
        "conflicts": held,
        "medical": sorted(medical),
        "tiers": dict(Counter(row["drug_tier"] for row in drugs.values())),
        "restrictions": {k: sum(row[k] for row in drugs.values()) for k in FLAGS},
    }


def formulary(db):
    ids = plans(db)
    with FILE.open("rb") as f:
        payload = f.read(SIZE + 1)
    require(
        len(payload) == SIZE and hashlib.sha256(payload).hexdigest() == SHA,
        "Illinois OptumRx file drift",
    )
    drugs, info = filter_rows(json.loads(payload), ids)
    require(
        info["raw_rows"] == 69336
        and info["distinct_rxnorm"] == 3851
        and len(drugs) == 3849
        and info["medical"] == ["2717203"]
        and set(info["conflicts"]) == {"1191307"}
        and all(
            sorted(v)
            == [
                ("PREFERRED-BRAND", False, False, False),
                ("PREFERRED-BRAND", False, False, True),
            ]
            for v in info["conflicts"]["1191307"].values()
        ),
        "Illinois tier or restriction conflict drift",
    )
    info.update(plans=ids, year=2027, date=None, source=SOURCE, sha=SHA, scope=SCOPE)
    return drugs, info


def compact(db):
    drugs, info = formulary(db)
    out = {
        k: info[k]
        for k in ("plans", "year", "date", "source", "sha", "scope", "medical")
    }
    out["held"] = sorted(info["conflicts"])
    out["drugs"] = [
        (rx, row["drug_name"], row["drug_tier"], *(row[k] for k in FLAGS))
        for rx, row in sorted(drugs.items())
    ]
    return out


def stage(db):
    """Record the issuer feed separately from dated formulary evidence."""
    from scripts.marketplace_oscar_ga_hold import isolated

    isolated(db)
    rx = compact(db)
    plan_drugs = len(rx["plans"]) * len(rx["drugs"])
    require(plan_drugs==69282 and rx["year"]==2027 and rx["date"] is None,"Unexpected Illinois formulary scope")
    with db:
        db.execute("create table if not exists illinois_formulary(payload text)")
        db.execute("delete from illinois_formulary")
        db.execute("insert into illinois_formulary values(?)",(json.dumps(rx,separators=(",",":")),))
    return {**{k:v for k,v in rx.items() if k!="drugs"},"plan_drugs":plan_drugs}
