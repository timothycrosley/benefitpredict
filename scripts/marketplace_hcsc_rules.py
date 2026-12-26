"""Cross-check 2027 HCSC standard plan tier labels without reading drug files."""

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.marketplace_acnext_rules import FED
from scripts.national_verify import require
from scripts.wa_storage import ROOT

PINS = {
    "TX": (
        "33602",
        "plan-52d4091201880b68",
        "47b852ac2b060752b9c3b190b1fb2673552e6dce9e221c88fcb6949d87e02c43",
        "5f3f00cdbe78429e30ae5e89d0f8b1dc2a0c9a4e560d78331b8493a3129b6ca2",
        "5edf9ed33430ff9e187e1a32f6db97e1a113d0fcc6b2d0fb10ae11e51658a231",
    ),
    "OK": (
        "87571",
        "plan-884cd987ddfa1413",
        "800a72bdfcbc952e7aa4d0cfaddd81944049f6525ade4bf03202f5811bdfbdd7",
        "63a2ada93dbd6113d9fa38ccf9c1d6982042f8fa1f1feabe04d3b51e11226d3e",
        "f9da6ad599e61fd387701cad2b694d99d93bc0aceaad29ca5957bd5f9e93ca37",
    ),
    "MT": (
        "30751",
        "plan-575da7a6b15fb562",
        "3c095c783d84679e494846c36df2c8dee27a8801d3cc707c73e6588dcb27f7d6",
        "9625fc0f9819b16396463cfbd407823e838f2115d87288d7bed5e4deece83ace",
        "68b38f43aedd6227aa9397c7e8f0e24950c7eabc8df6f8b7717430a405471ba1",
    ),
}
FOUR = ["GENERIC", "PREFERRED-BRAND", "NON-PREFERRED-BRAND", "SPECIALTY"]
SIX = [
    f"{kind}-{group}"
    for group in ("GENERIC", "BRAND", "SPECIALTY")
    for kind in ("PREFERRED", "NON-PREFERRED")
]
PRIME = "https://www.myprime.com/content/dam/prime/memberportal/WebDocs/2027/Formularies/HIM/"
UPDATED = "2026-12-02"
SCOPE = (
    "2027 standard (-01) designs only. Issuer plan labels agree with the linked formulary family "
    "and the number of retail rows in existing SBC extracts. "
    "No individual drug, dispensing, pharmacy participation, CSR or price claims."
)


def read(path, digest):
    with path.open("rb") as f:
        raw = f.read(3_000_001)
    require(
        len(raw) <= 3_000_000 and hashlib.sha256(raw).hexdigest() == digest,
        "HCSC input drift",
    )
    return json.loads(raw)


def title(value):
    return " ".join(value.translate(str.maketrans("", "", "℠®™")).split())


def family(row):
    tiers = row["formulary"]
    labels = {x["drug_tier"] for x in tiers}
    require(
        len(labels) == len(tiers) and all(x["mail_order"] is True for x in tiers),
        "Duplicate or changed HCSC entry",
    )
    require(labels in (set(FOUR), set(SIX)), "Unknown HCSC tier labels")
    return FOUR if len(labels) == 4 else SIX


def select(pid, name, details, rows, retail):
    state = pid[5:7]
    require(
        details["id"] == pid + "-01"
        and re.fullmatch(PINS[state][0] + state + "[0-9]{7}", pid),
        "HCSC variant",
    )
    sbc = details["source"]
    require(
        "/2027/" in sbc
        and sbc.startswith("https://www.bcbs" + state.lower() + ".com/"),
        "HCSC SBC scope",
    )
    require(
        rows
        and all(
            r["plan_id"] == pid
            and r["plan_id_type"] == "HIOS-PLAN-ID"
            and r["years"] == [2027]
            and type(r["years"][0]) is int
            and r["last_updated_on"] == UPDATED
            for r in rows
        ),
        "HCSC plan scope",
    )
    candidates = [r for r in rows if r["summary_url"] == sbc]
    require(
        len(candidates) == 1 and title(candidates[0]["marketing_name"]) == title(name),
        "HCSC title or SBC mismatch",
    )
    labels = family(candidates[0])
    require(all(family(r) == labels for r in rows), "Conflicting issuer tier families")
    require(
        details["formulary"] == PRIME + f"2027_{state}_{len(labels)}T_HIM.pdf"
        and len(retail.get(sbc, [])) == len(labels)
        and all(len(x) == 2 for x in retail[sbc]),
        "HCSC crosswalk conflict",
    )
    return {
        "name": name,
        "issuer_name": candidates[0]["marketing_name"],
        "variant": pid + "-01",
        "labels": labels,
        "tiers": len(labels),
        "sbc": sbc,
        "formulary": details["formulary"],
        "updated": UPDATED,
    }


def verify(db, q, st):
    issuer, file, sha, retail_sha, manifest = PINS[st]
    path = ROOT / "raw/parity20" / file
    [(url, actual, source)] = db.execute(
        "select url,declared_sha,path from directory_file where name=? and kind='plan' and reason is null",
        (file,),
    ).fetchall()
    require(actual == sha and Path(source) == path, "HCSC receipt mismatch")
    raw = read(path, sha)
    retail = read(Path("site/us/rx/retail") / (st + "2027.json"), retail_sha)["hcsc"]
    rows = defaultdict(list)
    for r in raw:
        if 2027 in r["years"]:
            rows[r["plan_id"]].append(r)
    require(
        set(rows)
        == {
            p
            for (p,) in db.execute(
                "select plan from directory_lead where year=2027 and name=?", (file,)
            )
        },
        "Issuer roster drift",
    )
    designs = {
        p: (v, t, s, f)
        for p, v, t, s, f in db.execute(
            "select plan,variant,terms_sha,sbc,formulary from library_design where state=? and plan glob ? and manifest=?",
            (st, issuer + st + "*", manifest),
        )
    }
    offered = [
        tuple(r)
        for r in db.execute(
            "select plan,county from canonical_offering where state=? and issuer=?",
            (st, issuer),
        )
    ]
    require(
        len(offered) == len(set(offered))
        and {p for p, _ in offered} == designs.keys() <= rows.keys(),
        "Plan roster mismatch",
    )
    remaining = set(offered)
    out = {}
    packages = q.execute(
        """select plan_id,name,min(standard_terms),county,count(distinct age_band),count(*)
       from read_parquet(?) where year=2027 and state=? and starts_with(plan_id,?) group by all having min(standard_terms)=max(standard_terms) and count(standard_terms)=count(*) order by plan_id,county""",
        [str(FED / st / st / "individual.parquet"), st, issuer + st],
    ).fetchall()
    for pid, name, terms, county, bands, total in packages:
        require(
            (pid, county) in remaining and bands == total == 51, "HCSC listing mismatch"
        )
        remaining.remove((pid, county))
        require(
            hashlib.sha256(terms.encode()).hexdigest() == designs[pid][1],
            "Standard design changed",
        )
        if pid not in out:
            details = json.loads(terms)
            require(
                (details["id"], details["source"], details["formulary"])
                == (designs[pid][0], *designs[pid][2:]),
                "Standard links changed",
            )
            rec = select(pid, name, details, rows[pid], retail)
            out[pid] = dict(rec, source=url, sha=sha, counties=[])
        require(out[pid]["name"] == name, "Inconsistent county plan title")
        out[pid]["counties"].append(county)
    require(not remaining, "Missing HCSC listings")
    return out


def compact(db):
    plans = {}
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "300MB",
            "temp_directory": "",
            "max_temp_directory_size": "0GB",
        }
    ) as q:
        for st in PINS:
            plans.update(verify(db, q, st))
    summary = {
        "plans": len(plans),
        "pairs": sum(len(r["counties"]) for r in plans.values()),
    }
    for n, key in ((4, "four"), (6, "six")):
        selected = [r for r in plans.values() if r["tiers"] == n]
        summary[key + "_tier"] = len(selected)
        summary[key + "_pairs"] = sum(len(r["counties"]) for r in selected)
    require(
        summary["plans"] == 683
        and summary["pairs"] == 5925
        and summary["four_tier"] == 246,
        "HCSC scope drift",
    )
    return {"plans": plans, "summary": summary, "scope": SCOPE}
