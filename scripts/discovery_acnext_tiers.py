"""Check dated Caritas Next pharmacy tier families against retained 2027 plans."""

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from scripts.discovery_rates import require

ROOT = Path("/mnt/benefitpredict")
DB = ROOT / "staging/national-coverage/review-bzrm25or/inventory.sqlite"
FILES = {
    "17414NC001": (
        "plan-2faf19b81d1c2c94",
        "7193c38ccd0ecd1355ffc87856c1ac173607231f5849d049ca597200897a5db4",
    ),
    "67926FL001": (
        "plan-0de04eff2a333425",
        "9789e073618d83218b62a719104d5080fe1079e97b4118be26203b09707c8a29",
    ),
    "73107SC001": (
        "plan-8b94f342c82ea93e",
        "634aa430522e9bb224729374bf6a7dee5a321c9b0700166be53e4494a8c5c29a",
    ),
    "11003IN001": (
        "plan-7217d9b9032790d8",
        "47d67a7073f1fbc8e7eaeedf52a906e97f382c5e3e657f5b3cf4b5cd69503261",
    ),
    "10337OH001": (
        "plan-9b955fde95e8ce09",
        "2df101eaa8b18b8870844e50d953961bacb85a6df21564bed890c0948b69609c",
    ),
    "72760DE001": (
        "plan-cf10550138fd44e3",
        "e875ef3b2b037cc99878b59dedab1bfe9717a9d19dc9111ad7883abf7bf99360",
    ),
    "38246LA001": (
        "plan-1b80054596db24f2",
        "7d560623a494cdca1dc5fd0a525c58a4c2523d24a1d620d1df666e094175ef3c",
    ),
}
FOUR = {"GENERIC", "PREFERRED-BRAND", "NON-PREFERRED-BRAND", "SPECIALTY"}
SIX = FOUR | {"NON-PREFERRED-GENERIC", "NON-PREFERRED-SPECIALTY"}
TYPES = {True: "3-MONTH-IN-MAIL", False: "1-MONTH-IN-RETAIL"}


def check_tiers(row):
    tiers = {r["drug_tier"] for r in row["formulary"]}
    require(tiers in (FOUR, SIX), "Unknown tier family")
    require(
        ("Signature" in row["marketing_name"]) == (tiers == FOUR),
        "Issuer category changed",
    )
    missing = {(tier, channel) for tier in tiers for channel in TYPES}
    for r in row["formulary"]:
        key = (r["drug_tier"], r["mail_order"])
        require(type(key[1]) is bool and key in missing, "Duplicate tier or channel")
        missing.remove(key)
        require(
            [c["pharmacy_type"] for c in r["cost_sharing"]] == [TYPES[key[1]]],
            "Unexpected pharmacy channel",
        )
    require(not missing, "Missing tier channel")
    return len(tiers)


def review(db):
    out = {}
    for prefix, (file, pin) in FILES.items():
        path = ROOT / "raw/parity20" / file
        url, sha, location = db.execute(
            "select url,declared_sha,path from directory_file where name=? and kind='plan'",
            (file,),
        ).fetchone()
        require(path == Path(location) and path.stat().st_size < 100000, "File scope")
        b = path.read_bytes()
        require(hashlib.sha256(b).hexdigest() == pin == sha, "Plan file drift")
        library = {
            p: (v, s, f)
            for p, v, s, f in db.execute(
                "select plan,variant,sbc,formulary from library_design where plan glob ?",
                (prefix + "*",),
            )
        }
        leads = {
            r[0]
            for r in db.execute(
                "select plan from directory_lead where year=2027 and name=?", (file,)
            )
        }
        plans = {}
        excluded = []
        for r in json.loads(b):
            if 2027 not in r["years"]:
                continue
            p = r["plan_id"]
            require(
                r["plan_id_type"] == "HIOS-PLAN-ID"
                and p.startswith(prefix)
                and p in leads,
                "HIOS scope",
            )
            leads.remove(p)
            if "Off-Marketplace" in r["marketing_name"]:
                require(p not in library, "Market conflict")
                excluded.append(p)
                continue
            require(
                library.pop(p, None)
                == (p + "-01", r["summary_url"], r["formulary_url"]),
                "Library or market conflict",
            )
            plans[p] = {
                "tiers": check_tiers(r),
                "name": r["marketing_name"],
                "years": r["years"],
                "updated": r["last_updated_on"],
                "sbc": r["summary_url"],
                "formulary": r["formulary_url"],
            }
        require(not leads and not library, "Missing IDs")
        state = prefix[5:7].lower()
        rules = (
            "https://www.firstchoicenext.com"
            if state == "sc"
            else "https://www.amerihealthcaritasnext.com/" + state
        )
        sources = {}
        for year_plan, rx_name, rx_url, rx_digest in db.execute(
            """select distinct l.plan,f.name,f.url,f.declared_sha from directory_lead l join directory_file f using(name) where f.kind='rx' and l.year=2027 and l.issuer=? and l.state=?""",
            (prefix[:5], state.upper()),
        ):
            [family] = [
                n
                for n in (4, 6)
                if rx_url.endswith(f"formulary-{n}T-2026-2027-sep.json")
            ]
            key = sources.setdefault(
                family,
                {"file": rx_name, "url": rx_url, "declared_sha": rx_digest, "ids": []},
            )
            require(
                key["file"] == rx_name and year_plan.startswith(prefix),
                "Unexpected drug source",
            )
            key["ids"].append(year_plan)
        require(
            set(sources) == {4, 6}
            and set(sources[4]["ids"]) == set(sources[6]["ids"])
            and set(plans) <= set(sources[4]["ids"]),
            "Review collisions",
        )
        for v in sources.values():
            v["ids"].sort()
        for pid, row in plans.items():
            row["candidate_file"] = sources[row["tiers"]]["file"]
            row["counties"] = [
                c
                for (c,) in db.execute(
                    "select county from current_basket where plan=? and canonical_plan=? order by county",
                    (pid, pid),
                )
            ]
            require(
                row["counties"] and len(row["counties"]) == len(set(row["counties"])),
                "Missing or duplicate listing",
            )
        out[prefix] = {
            "rule": rules + "/members/find-a-provider-or-pharmacy",
            "effective": "2027-01-01",
            "drug_metadata": sources,
            "rx_only_held": sorted(set(sources[4]["ids"]) - set(plans)),
            "url": url,
            "sha256": pin,
            "plans": plans,
            "excluded": sorted(excluded),
        }
    rows = [r for v in out.values() for r in v["plans"].values()]
    require(
        len(rows) == 59
        and sum(r["tiers"] == 4 for r in rows) == 21
        and sum(len(v["excluded"]) for v in out.values()) == 26
        and sum(len(r["counties"]) for r in rows) == 1101,
        "Snapshot scope",
    )
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, default=DB)
    args = parser.parse_args()
    with closing(
        sqlite3.connect(
            args.inventory.resolve().as_uri() + "?mode=ro&immutable=1", uri=True
        )
    ) as db:
        print(json.dumps(review(db), sort_keys=True, indent=2))
