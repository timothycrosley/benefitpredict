"""Metadata-only 2027 pharmacy collision audit. Never opens a directory payload."""

import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

DB = Path(
    "/mnt/benefitpredict/staging/national-coverage/review-bzrm25or/inventory.sqlite"
)


def listings(db, state, issuer, plan):
    direct = set()
    alias = set()
    for (county,) in db.execute(
        """select county from current_basket indexed by listing_lookup
    where plan=? and state=? and issuer=? and canonical_plan=?""",
        (plan, state, issuer, plan),
    ):
        direct.add(county)
    for (county,) in db.execute(
        """select c.county from identity_change a cross join current_basket c indexed by listing_lookup
        where a.state=? and a.issuer=? and a.plan=? and c.plan=a.original and c.county=a.county
        and c.state=a.state and c.canonical_plan=a.plan and a.original<>a.plan""",
        (state, issuer, plan),
    ):
        alias.add(county)
    if direct & alias:
        raise ValueError("Overlapping canonical county identities")
    return len(direct), len(alias)


def audit(db):
    groups = defaultdict(lambda: defaultdict(set))
    files = {}
    links = defaultdict(set)
    for kind, state, issuer, plan, digest, name, url, n in db.execute("""
        select f.kind,l.state,l.issuer,l.plan,f.declared_sha,f.name,f.url,f.records
        from directory_file f cross join directory_lead l
        where f.kind in ('rx','pharmacies') and l.name=f.name and l.year=2027
        order by 1,2,3,4,5,6"""):
        if (
            not re.fullmatch(r"[0-9a-f]{64}", digest or "")
            or not re.fullmatch(r"[0-9]{5}[A-Z]{2}[0-9]{7}", plan)
            or plan[:7] != issuer + state
        ):
            raise ValueError("Missing digest or invalid HIOS key")
        groups[kind, state, issuer][plan].add(digest)
        files[name] = {"sha256": digest, "kind": kind, "url": url, "records": n}
        links[kind, url].add(digest)
    report = {
        "files": files,
        "markets": {},
        "shared_urls": [
            {"kind": k, "url": url, "digests": sorted(h)}
            for (k, url), h in links.items()
            if len(h) > 1
        ],
    }
    counts = defaultdict(Counter)
    for (kind, state, issuer), plans in groups.items():
        folder = report["markets"][f"{kind}:{state}:{issuer}"] = {}
        known = {
            p
            for (p,) in db.execute(
                """select distinct l.plan from directory_lead l indexed by directory_plan
          join directory_file f using(name) where l.state=? and l.year=2027 and l.issuer=? and f.kind='plan'""",
                (state, issuer),
            )
        }
        c = counts[kind]
        c["issuer_states"] += 1
        for p in sorted(plans.keys() | known):
            h = plans.get(p, set())
            direct, alias = listings(db, state, issuer, p)
            folder[p] = {
                "digests": sorted(h),
                "directory_plan": p in known,
                "direct": direct,
                "alias": alias,
            }
            if not h:
                continue
            c["leads"] += 1
            c["current"] += int(direct + alias > 0)
            c["aliases"] += int(alias > 0)
            c["listings"] += direct + alias
            if len(h) > 1:
                c["multi_digest"] += 1
                c["current_multi_digest"] += int(direct + alias > 0)
                c["multi_digest_listings"] += direct + alias
    report["counts"] = counts
    return report


def main():
    with sqlite3.connect(DB.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        db.execute("pragma temp_store=memory")
        print(json.dumps(audit(db), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
