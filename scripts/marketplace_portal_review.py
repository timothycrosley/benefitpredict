"""Review unsupported URLs offline after rank(). No writes to retrieval or admission tables."""

import gzip
import hashlib
import json
import sqlite3
from collections import defaultdict
from compression import zstd
from pathlib import Path

from scripts.national_verify import require
from scripts.wa_storage import ROOT

REPORTS = ROOT / "reports/national-discovery"
OPTUM = "https://transparency-in-coverage.optum.com/"
TRANSPLANT = OPTUM + "?file=CMC_Transplant_MRRF.json&origin=oh"
FL = "https://www.fhcp.com/documents/files/compliance/json/FHCP_INNETWORKRATEFILE.xml"
LA = "https://bcbsla.sapphiremrfhub.com"
ID = "https://bci.sapphiremrfhub.com"
INDEX = {
    OPTUM: (
        "cdb3ade055e06d1062a20ee89371ba900739fd2939630af6e87075196aa0120f",
        "07d1657731731d502badb2c0f7ca34301d834ba1700759268721fc8c5b962ef5",
        "19cbc38859eb9c33d25a476b52d1458f721d73fba2f6a7510fc7bdc137213341",
    ),
    ID: ("e165cb3c423970f59d256510d238140ffc8d2f7cf7d03dd64ba2ff39db2d1f78",),
    LA: (
        "5519a45762af49c07c393df6aea83206ad52d9446333feb1671c1811617d1962",
        "05cb0817f3fa4c66c72bf9b16821ee9ee539f2f46d6d50a7354cfa1740db1a49",
    ),
}
RECEIPT = "e4602944a6530d7f88abc1214e7ff6b0856d5b201930a2b602f83131b23098ab"


def index(db, sha):
    row = db.execute(
        "select path from asset join insurer_index using(sha) where sha=?", (sha,)
    ).fetchone()
    require(row is not None, "Missing insurer index")
    path = Path(row[0])
    require(
        path.resolve()
        == ROOT
        / "archive/blobs"
        / sha[:2]
        / (sha + (".json.zst" if path.suffix == ".zst" else ".gz")),
        "Unexpected archive path",
    )
    if path.suffix == ".zst":
        with zstd.open(path) as f:
            raw = f.read(16_000_001)
    else:
        raw = path.read_bytes()
    require(
        len(raw) <= 16_000_000 and hashlib.sha256(raw).hexdigest() == sha, "Index drift"
    )
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)[
        "reporting_structure"
    ]


def classify(db, url, plans):
    if url == FL:
        history = db.execute(
            "select status,reason,detail from attempts where url=? order by at desc,seq desc",
            (FL,),
        ).fetchall()
        if (
            history
            and history[0][1] == "unsupported format"
            and "HTML" in (history[0][2] or "")
            and any(r[0] == 403 for r in history)
        ):
            return (
                "access restriction",
                "HTML response and earlier HTTP 403. No usable XML evidence. Respect publisher restrictions.",
                [],
            )
        return None
    if url not in INDEX:
        return None
    if url == OPTUM:
        raw = (REPORTS / "unsupported-review-fnx3drv7/attempts.json").read_bytes()
        require(hashlib.sha256(raw).hexdigest() == RECEIPT, "Optum receipt drift")
        (receipt,) = json.loads(raw)
        require(
            receipt["url"] == TRANSPLANT
            and receipt["status"] == 206
            and receipt["content_type"].startswith("text/html")
            and receipt["length"] == "bytes 0-576/577",
            "Unexpected transplant response",
        )
    covered = set()
    portals = set()
    labels = set()
    for sha in INDEX[url]:
        for r in index(db, sha):
            links = r.get("in_network_files", [])
            ids = {
                x["plan_id"]
                for x in r["reporting_plans"]
                if x["plan_market_type"].lower() == "individual"
                and x["plan_id_type"].lower() == "hios"
            }
            if url == OPTUM:
                matching = [x for x in links if x["location"].split("?")[0] == url]
                if matching and all(
                    x["location"] == TRANSPLANT
                    and x["description"] == "Optum Transplant"
                    for x in matching
                ):
                    covered.update(p for p in plans if p[:10] in ids)
            else:
                codes = {x["description"] for x in links if x["location"] == url}
                if codes:
                    labels.update(codes)
                    portals.update(ids)
                # Louisiana splits the same HIOS across multiple reporting structures,
                # including a separate dental file. Only count local medical FFS files.
                for p in ids & plans:
                    if any(
                        x["location"].startswith(url + "/mrfs/")
                        and x["location"]
                        .split("?")[0]
                        .endswith("_ffs_in-network.json.gz")
                        and db.execute(
                            "select 1 from routes join source using(url) join asset using(sha) where plan=? and url=? limit 1",
                            (p, x["location"].split("?")[0]),
                        ).fetchone()
                        for x in links
                    ):
                        covered.add(p)
    if url != OPTUM and not plans.issubset(portals):
        return None
    if plans != covered:
        return None
    if url == OPTUM:
        return (
            "specialty portal",
            "Medica product indexes link Optum Transplant only. Exact public query returned HTML. Seek current medical schedules separately.",
            [*INDEX[url], RECEIPT],
        )
    if len(labels) > 1:
        return (
            "portal",
            "Root reused across "
            + ", ".join(sorted(labels))
            + ". Each routed plan has a separate indexed local disclosure asset. Local pricing still needs verification.",
            INDEX[url],
        )
    return None


def review(db):
    rows = defaultdict(dict)
    for (
        url,
        plan,
        n,
        empty,
    ) in db.execute("""select distinct f.url,r.plan,g.offerings,g.empty from failure f
        join routes r using(url) join gap g using(plan)
        where f.reason='unsupported format' and not exists(select 1 from classification c
        where c.url=f.url and c.category in ('vision','dental','BCBS historical'))"""):
        rows[url][plan] = (n, empty)
    verified = {}
    groups = defaultdict(dict)
    classes = defaultdict(set)
    all_plans = {}
    for url, plans in rows.items():
        result = classify(db, url, set(plans))
        key = "unreviewed"
        if result:
            verified[url] = result
            key = result[0]
        for plan in plans:
            classes[plan].add(key)
        all_plans.update(plans)
    for p, keys in classes.items():
        key = next(iter(keys)) if len(keys) == 1 else "multiple"
        groups[key][p] = all_plans[p]

    def totals(plans):
        return {
            "plans": len(plans),
            "offerings": sum(x[0] for x in plans.values()),
            "empty": sum(x[1] for x in plans.values()),
        }

    return verified, {
        "raw": totals(all_plans),
        "unclassified": totals(
            {p: all_plans[p] for p, keys in classes.items() if "unreviewed" in keys}
        ),
        "exclusive": {k: totals(v) for k, v in sorted(groups.items())},
        "endpoints": {k: totals(v) for k, v in rows.items()},
    }


def apply(db):
    verified, report = review(db)
    db.execute(
        "create table if not exists portal_review(url primary key,category,finding,proof,plans,offerings,empty)"
    )
    db.execute("delete from portal_review")
    for url, (category, finding, proof) in verified.items():
        db.execute(
            "insert into portal_review values(?,?,?,?,?,?,?)",
            (
                url,
                category,
                finding,
                json.dumps(proof),
                *report["endpoints"][url].values(),
            ),
        )
        db.execute(
            """insert into classification values(?,?,?) on conflict(url) do update set
            category=excluded.category,finding=excluded.finding where category in ('portal','specialty portal','access restriction')""",
            (url, category, finding),
        )
    return report


if __name__ == "__main__":
    with sqlite3.connect(
        (REPORTS / "inventory.sqlite").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.execute("pragma temp_store=memory")
        print(json.dumps(review(db), indent=2))
