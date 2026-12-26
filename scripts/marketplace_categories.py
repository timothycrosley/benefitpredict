"""Literal formulary labels from an exact issuer and standard variant link match."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date

import duckdb

from scripts.marketplace_acnext_rules import FED
from scripts.marketplace_hcsc_rules import read
from scripts.national_verify import require
from scripts.wa_storage import ROOT

SCOPE = "Issuer drug categories for matching 2027 standard summary and formulary links. Special categories may appear. No numbered tier, individual drug, channel or cost claims."


def classify(pid, name, details, rows):
    sbc = details["source"]
    form = details["formulary"]
    candidates = [r for r in rows if r.get("summary_url") == sbc]
    if len(candidates) != 1:
        return "summary missing or ambiguous"
    r = candidates[0]
    if (
        details["id"] != pid + "-01"
        or r.get("plan_id") != pid
        or r.get("plan_id_type") != "HIOS-PLAN-ID"
        or r["years"] != [2027]
        or type(r["years"][0]) is not int
    ):
        return "year or identifier"
    if (
        not all(
            x.startswith("https://") and "?" not in x and "#" not in x
            for x in (sbc or "", form or "")
        )
        or r.get("formulary_url") != form
    ):
        return "formulary or URL scope"
    title = r["marketing_name"]
    if pid.startswith("29678NE"):
        if not title.endswith(" ON"):
            return "exchange suffix"
        title = title[:-3]
    if name.casefold().split() != title.casefold().split():
        return "title mismatch"
    labels = [t["drug_tier"] for t in r["formulary"]]
    if (
        not labels
        or len(labels) != len(set(labels))
        or not all(re.fullmatch("[A-Z0-9-]+", t) for t in labels)
    ):
        return "ambiguous labels"
    updated = r["last_updated_on"]
    if not date(2026, 1, 1) <= date.fromisoformat(updated) <= date(2026, 12, 25):
        return "date"
    return {
        "variant": pid + "-01",
        "name": name,
        "issuer_name": r["marketing_name"],
        "labels": sorted(labels),
        "updated": updated,
        "sbc": sbc,
        "formulary": form,
    }


PINS = {
    "18350HI": (
        "plan-4a907c06d0336f2d",
        "d10d8bdd84252f95756d1bdb8e14e2830978003c44485e3f8f7c7c0c70212e0f",
        "https://hmsa.com/plans-2027.json",
    ),
    "37758TX": (
        "plan-5f4511297f4d8b69",
        "def2583c45d3a9ed5b8764d00072229a6f8950521abc060a063d1f083fe899ac",
        "https://assets.harborhealth.com/qhp/mrf/plans.json",
    ),
    "87416WI": (
        "plan-68b5c2d5f2d97351",
        "1dd563275b63e583ca56853b0956e02186316889e008b41ef6b01f255dec2bb6",
        "https://www.caresource.com/vendor/cms/data/20261219/plans_WI.json",
    ),
    "26065SC": (
        "plan-8336f2dfec612694",
        "1a22ceaadd981042a2486408cf24e464a989ce54dd8422b7f6784a3a352fedd9",
        "https://www.southcarolinablues.com/web/data/sc/bluecross-plans.json",
    ),
    "11819TX": (
        "plan-898f51a3aebe09a1",
        "eeec1374bf69deb4e209afe280bebc6e5c7b6ded4adc6496e66e56780476a7a1",
        "https://api.antidotehealth.ai/antidote-plan-tx-2027.json",
    ),
    "98780LA": (
        "plan-a6ba95a815133ed9",
        "57c9a771a23aec89ea89fdcaaca96e7fa3d9429c5d7e08b8b393fb7d562fd95e",
        "https://chppayment.christushealth.org/workfiles/json/LAPlans2027.json",
    ),
    "66252TX": (
        "plan-ccc0a6a251e5c82b",
        "8a3f3e244728e081dfef965a3ff8fca2e11bb300c18e972633709adac276f34a",
        "https://chppayment.christushealth.org/workfiles/json/TXPlans2027.json",
    ),
    "29678NE": (
        "plan-cf50a7d269bd0989",
        "02d1f4ea985c3c35bb0e9134baa64e1c12a88ff1c49d3adf48edc7e32e30797a",
        "https://cms.Nebraskablue.com/bcbsne-plans-2027.json",
    ),
}


def compact(db):
    plans = {}
    holds = {}
    reviewed = []
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "300MB",
            "temp_directory": "",
            "max_temp_directory_size": "0GB",
        }
    ) as q:
        for prefix, (file, sha, url) in PINS.items():
            state = prefix[5:]
            path = ROOT / "raw/parity20" / file
            require(
                db.execute(
                    "select count(*) from directory_file where name=? and path=? and declared_sha=? and url=? and kind='plan' and reason is null",
                    (file, str(path), sha, url),
                ).fetchone()[0]
                == 1,
                "Issuer source drift",
            )
            rows = defaultdict(list)
            for row in read(path, sha):
                if 2027 in row["years"]:
                    rows[row["plan_id"]].append(row)
            designs = {
                p: (v, h, s, f)
                for p, v, h, s, f in db.execute(
                    "select plan,variant,terms_sha,sbc,formulary from library_design where state=? and plan glob ?",
                    (state, prefix + "*"),
                )
            }
            remaining = {
                (p, c)
                for p, c in db.execute(
                    "select plan,county from canonical_offering where state=? and issuer=?",
                    (state, prefix[:5]),
                )
            }
            require(
                {p for p, _ in remaining} == designs.keys() <= rows.keys(),
                "Issuer roster mismatch",
            )
            packages = q.execute(
                """select plan_id,name,min(standard_terms),county,count(distinct age_band),count(*)
            from read_parquet(?) where year=2027 and state=? and starts_with(plan_id,?) group by all
            having min(standard_terms)=max(standard_terms) and count(standard_terms)=count(*) order by plan_id,county""",
                [str(FED / state / state / "individual.parquet"), state, prefix],
            ).fetchall()
            titles = {}
            for pid, title, terms, county, bands, total in packages:
                require(
                    (pid, county) in remaining
                    and bands == total == 51
                    and titles.setdefault(pid, title) == title,
                    "Plan county drift",
                )
                remaining.remove((pid, county))
                v, h, s, f = designs[pid]
                require(
                    hashlib.sha256(terms.encode()).hexdigest() == h
                    and v == pid + "-01",
                    "Variant drift",
                )
                if pid not in plans and pid not in holds:
                    details = json.loads(terms)
                    require(
                        (details["id"], details["source"], details["formulary"])
                        == (v, s, f),
                        "Link drift",
                    )
                    result = classify(pid, title, details, rows[pid])
                    reviewed.append((sha, pid, "category_review"))
                    if isinstance(result, str):
                        holds[pid] = result
                    else:
                        plans[pid] = dict(result, sha=sha, source=url, counties=[])
                if pid in plans:
                    plans[pid]["counties"].append(county)
            require(not remaining, "Missing county")
    summary = {
        "plans": len(plans),
        "pairs": sum(len(x["counties"]) for x in plans.values()),
        "holds": holds,
        "by_state": dict(Counter(p[5:7] for p in plans)),
        "sha": hashlib.sha256(json.dumps(plans, sort_keys=True).encode()).hexdigest(),
    }
    return {"plans": plans, "summary": summary, "reviewed": reviewed, "scope": SCOPE}
