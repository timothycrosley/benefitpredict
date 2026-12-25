"""Cross-check Centene against existing Ohio and Tennessee CMS address evidence."""

import csv
import hashlib
import json
import os
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path

import duckdb

from scripts.discovery_centene_office import DAC, TAX, norm, office, products, roles
from scripts.discovery_centene_targets import (
    CONFIG,
    DEST,
    DIRECTORY,
    EVIDENCE,
    ROOT,
    TIC_SHA,
    projected,
    provider_table,
    save,
    unique_rows,
)
from scripts.discovery_rates import digest, require
from scripts.national_address import street_keys

F = Path("build/discovery-census")
O = Path("build/discovery-oscar")
PIN = {
    F
    / "oscar-range.json": "e767f5fd5ff0a5ab52d03aad6ca9b3792114966db462d548dd625c4f8c458649",
    F
    / "oscar_dac.json": "826a13aa2eca15158802400415a22f30ce6e07cd66b6d6a3a1b60ee3d66794a2",
    F / "centene_dac.json": DAC,
    F / "centene_tax.json": TAX,
    O
    / "OH_evidence.csv": "475565600e2096f29bf54d868ae1c83889ca9555569148edbcc9f3474bfe703a",
    O
    / "TN_evidence.csv": "a897b5b51f64ff405c758694de27b6026903e28f29815fd369fa5856d403d80b",
    DIRECTORY / "evidence.json": EVIDENCE,
}
STATES = {
    "OH": (
        "41047",
        "ambetter-oh-4bo8w_eu",
        "ea84e859b05a95bfe43d14316a1d04ec5ee81a5824c2cfaf8b2f21eacf6684a0",
        "8cef3cafa3f287d822dfa902b378b264933d3483959ff3682a0970e07405e65e",
        ["39159"],
    ),
    "TN": (
        "70111",
        "ambetter-tn-fncy3jnf",
        "3fac2c5b438ca07a1578d4534fe816de8b40b8d2dc22a4e39c25449f411b7005",
        "3ac58bf7a42ba21c3f72b3f989f746e42962f1985d7d5fda966ddc90085bbb4c",
        ["47039", "47055", "47119", "47189"],
    ),
}


def proof(db):
    require(
        all(digest(path) == sha for path, sha in PIN.items()),
        "Changed local projection",
    )
    d = json.loads((DIRECTORY / "evidence.json").read_bytes())
    require(
        d["tier"] == "PREFERRED"
        and d["type"] == "INDIVIDUAL"
        and d["year"] == 2027
        and all(digest(DIRECTORY / k) == v for k, v in d["files"].items()),
        "Roster drift",
    )
    with zstd.open(ROOT / "archive/blobs/e8" / (TIC_SHA + ".json.zst"), "rb") as f:
        raw = f.read()
    require(hashlib.sha256(raw).hexdigest() == TIC_SHA, "Index drift")
    index = json.loads(raw)
    out = {}
    for st, (iss, dirname, h, th, areas) in STATES.items():
        folder = DEST / dirname
        require(digest(folder / "evidence.json") == h, "Catalog proof drift")
        m = json.loads((folder / "evidence.json").read_bytes())
        cat = folder / "catalog.parquet"
        require(
            digest(cat) == m["files"][cat.name]
            and m["directory_hash"] == EVIDENCE
            and m["index"] == TIC_SHA,
            "Catalog drift",
        )
        titles = products(
            st,
            iss,
            index,
            m["url"],
            db.execute(
                "select plan_id,name from read_parquet(?) where county in (from unnest(?)) group by 1,2 having count(distinct county)=? order by 1",
                [str(cat), areas, len(areas)],
            ).fetchall(),
        )
        sets = defaultdict(set)
        for k, pid in db.execute(
            "from read_parquet(?) where starts_with(plan_id,?)",
            [str(DIRECTORY / "memberships.parquet"), iss + st],
        ).fetchall():
            sets[k].add(pid)
        require(
            len(titles) == 19
            and len(sets) == 1
            and set(titles) == next(iter(sets.values())),
            "Partial plan set",
        )
        out[st] = {
            "issuer": iss,
            "catalog": h,
            "plans": titles,
            "network": m["network"],
            "plan_set": next(iter(sets)),
            "areas": areas,
            "label": "Exchange " + st,
            "url": m["url"],
            "sha256": m["sha256"],
            "source": m["source"],
            "typed": th,
        }
    return out


def sites(db, meta):
    geo = json.loads((F / "oscar-range.json").read_bytes())["geo"]
    idx = defaultdict(list)
    for i, v in enumerate(geo):
        if v["county"] and not v["uncertain"] and v["face"]:
            idx[v["postal"]].append((i, v))
    people = defaultdict(dict)
    for p in ("oscar_dac.json", "centene_dac.json"):
        for a in json.loads((F / p).read_bytes())["rows"]:
            if a["postal"] in idx:
                people[a["npi"]][a["row"]] = a
    taxonomy = {
        (n, st, z, city): t
        for n, st, z, city, t in json.loads((F / "centene_tax.json").read_bytes())[
            "rows"
        ]
    }
    primary = set()
    for st in STATES:
        with (O / f"{st}_evidence.csv").open() as f:
            for r in csv.DictReader(f):
                if r["role"] == "primary":
                    primary.add((r["npi"], st, r["postal"]))
    rows = db.execute(
        """select state,npi,city,postal,street,suite,as_of::varchar as_of,accepting,plan_set,shard from read_parquet(?) where postal in (from unnest(?)) and npi in (from unnest(?)) and state in ('OH','TN') order by all""",
        [str(DIRECTORY / "addresses.parquet"), sorted(idx), sorted(people)],
    )
    keys = [x[0] for x in rows.description]
    out = defaultdict(list)
    for row in rows.fetchall():
        s = dict(zip(keys, row))
        st, n, city, z = row[:4]
        require(
            s["as_of"] == "2026-12-11" and s["plan_set"] == meta[st]["plan_set"],
            "Unexpected membership",
        )
        d = office(s, people[n].values())
        if not d:
            continue
        hits = [
            (i, v["county"])
            for i, v in idx[z]
            if set(street_keys(s["street"])) & set(street_keys(v["street"]))
            and v["county"] in meta[st]["areas"]
        ]
        out[st].append(
            {
                "site": s,
                "dac": d,
                "geo": hits[0] if len(hits) == 1 else None,
                "registry_primary_role": (n, st, z) in primary,
                "taxonomy": taxonomy.get((n, st, z, city)),
            }
        )
    return out


def screen(db, meta, targets):
    p = Path(meta["source"])
    require(digest(p / "evidence.json") == meta["typed"], "Typed manifest changed")
    m = json.loads((p / "evidence.json").read_bytes())
    require(
        m["inputs"]["date"] == "2026-12-02"
        and m["inputs"]["digest"] == meta["sha256"]
        and all(digest(p / k) == v for k, v in m["hashes"].items()),
        "Typed data drift",
    )
    groups = {
        int(k): v for k, v in json.loads((p / "groups.json").read_bytes()).items()
    }
    provider_table(db, p, sorted({a["site"]["npi"] for a in targets}))
    terms = projected(db, p, groups)
    active = unique_rows(
        db, {k: g for k, g in terms.items() if meta["label"] in groups[k]}
    )
    pooled = unique_rows(db, terms)
    found = []
    for i, a in enumerate(targets):
        n = a["site"]["npi"]
        b = a["dac"]
        for t in active[n]:
            if norm(t["business_name"]) != norm(b["business"]):
                continue
            for role in t["roles"]:
                if a["taxonomy"]:
                    if role not in roles(t, a["taxonomy"].split(), b["specialty"]):
                        continue
                    status = "typed registry"
                elif (
                    a["registry_primary_role"]
                    and role == "primary"
                    and b["specialty"]
                    in {
                        "PHYSICIAN ASSISTANT",
                        "NURSE PRACTITIONER",
                        "INTERNAL MEDICINE",
                        "FAMILY PRACTICE",
                        "GENERAL PRACTICE",
                        "PEDIATRIC MEDICINE",
                    }
                ):
                    status = "retained primary role only"
                else:
                    continue
                found.append(
                    {
                        "site_index": i,
                        "term": t,
                        "role": role,
                        "status": status,
                        "unopposed_across_labels": t in pooled[n],
                    }
                )
    return found


if __name__ == "__main__":
    os.umask(0o077)
    with duckdb.connect(config=CONFIG) as db:
        info = proof(db)
        address = sites(db, info)
        print({k: len(v) for k, v in address.items()})
        for st, m in info.items():
            m["sites"] = address[st]
            m["links"] = screen(db, m, address[st])
            print(
                st,
                len(m["links"]),
                Counter(
                    (v["term"]["billing_code"], v["unopposed_across_labels"])
                    for v in m["links"]
                    if address[st][v["site_index"]]["geo"]
                ),
            )
    save(
        F / "ambetter-oh-tn.json.gz",
        {
            "states": info,
            "pins": {str(k): v for k, v in PIN.items()},
            "checked": "2026-12-25",
            "index": TIC_SHA,
            "scope": "Individual PREFERRED 2027 membership. Product-inferred only. No cross-payer price or participation. Geography is street-only. Hold unresolved, competing, unverified role and age restrictions.",
        },
    )
