"""Check local Census street ranges for split-ZIP directory addresses, never suite identity."""

import json
import re
import struct
import zipfile
from collections import defaultdict
from pathlib import Path

from scripts.discovery_centene_sites import ROOT, digest, require, zipareas
from scripts.national_address import street_keys

BASE = ROOT / "raw/national-discovery/tiger25"


def records(path):
    with zipfile.ZipFile(path) as z:
        name = path.stem + ".dbf"
        require(
            z.namelist().count(name) == 1 and z.getinfo(name).file_size < 90_000_000,
            "dbf",
        )
        with z.open(name) as f:
            n, h, l = struct.unpack_from("<IHH", f.read(32), 4)
            require(
                h >= 65 and h % 32 == 1 and h + n * l <= z.getinfo(name).file_size,
                "size",
            )
            desc = f.read(h - 32)
            keys = [
                desc[i : i + 11].rstrip(b"\0").decode()
                for i in range(0, len(desc) - 1, 32)
            ]
            fmt = struct.Struct("<c" + "".join(str(x) + "s" for x in desc[16::32]))
            require(
                fmt.size == l and desc[-1] == 13 and len(set(keys)) == len(keys),
                "fields",
            )
            for i in range(n):
                flag, *vals = fmt.unpack(f.read(l))
                require(flag == b" ", "deleted")
                yield i + 1, dict(zip(keys, (v.strip().decode("latin1") for v in vals)))
            require(f.read() in (b"\x1a", b""), "tail")


import sys

from scripts.discovery_oscar_dac import DAC, DIR, ROSTER, TERMS, match, norm


def road(street):
    m = re.fullmatch(r"([1-9][0-9]*) +([a-zA-Z0-9 .]+)", street.strip())
    if not m:
        return None
    return int(m[1]), street_keys("1 " + m[2])[-1]


def side(row, s, num):
    a, b = row[s + "FROMHN"], row[s + "TOHN"]
    if not a.isascii() or not b.isascii() or not a.isdigit() or not b.isdigit():
        return None
    lo, hi = sorted([int(a), int(b)])
    if not lo <= num <= hi:
        return False
    if (
        lo % 2 != hi % 2
        or row["PARITY" + s] != "EO"[lo % 2]
        or row["OFFSET" + s] != "N"
    ):
        return None
    return num % 2 == lo % 2


def read(county, kind, files):
    p = BASE / f"tl_2025_{county}_{kind}.zip"
    meta = json.loads(p.with_suffix(".json").read_bytes())
    require(
        meta["url"]
        == f"https://www2.census.gov/geo/tiger/TIGER2025/{kind.upper()}/{p.name}"
        and digest(p) == meta["sha256"],
        "Source",
    )
    files[p.name] = meta
    return records(p)


def locate(addresses):
    z = zipareas()
    needed = defaultdict(set)
    targets = defaultdict(set)
    hits = defaultdict(set)
    conflicts = set()
    files = {}
    for postal, street in addresses:
        if not (r := road(street)):
            continue
        num, key = r
        require(len(z[postal]) >= 2, "Split ZIP expected")
        for county in z[postal]:
            needed[county].add(postal)
        targets[postal, key].add((num, street))
    for county in sorted(needed):
        for i, row in read(county, "addrfeat", files):
            for s in "LR":
                postal = row["ZIP" + s]
                if postal not in needed[county]:
                    continue
                key = street_keys("1 " + row["FULLNAME"])[-1]
                for num, street in targets.get((postal, key), ()):
                    ok = side(row, s, num)
                    if ok is None:
                        conflicts.add((postal, street))
                    if ok:
                        hits[postal, street].add(
                            (
                                county,
                                i,
                                s,
                                row["TFID" + s],
                                row["TLID"],
                                row["FULLNAME"],
                                row[s + "FROMHN"],
                                row[s + "TOHN"],
                                row["PARITY" + s],
                            )
                        )
    faces = {}
    choices = {
        k: next(iter(v)) for k, v in hits.items() if len(v) == 1 and k not in conflicts
    }
    for county in sorted({row[0] for row in choices.values()}):
        if not (BASE / f"tl_2025_{county}_faces.zip").exists():
            continue
        for i, row in read(county, "faces", files):
            k = county, row["TFID"]
            require(k not in faces, "face duplicate")
            if (
                row["STATEFP"] + row["COUNTYFP"]
                == row["STATEFP20"] + row["COUNTYFP20"]
                == county
                and row["LWFLAG"] == "L"
            ):
                faces[k] = i, row["ZCTA5CE20"]
    out = []
    for postal, street in sorted(addresses):
        k = postal, street
        v = choices.get(k)
        face = faces.get((v[0], v[3])) if v else None
        out.append(
            {
                "postal": postal,
                "street": street,
                "candidates": sorted(z[postal]),
                "hits": sorted(hits[k]),
                "uncertain": k in conflicts,
                "face": face,
                "county": v[0] if face and face[1] == postal else None,
            }
        )
    return out, files


def suite(s, rows, normalize=norm):
    relevant = [
        x
        for x in rows
        if all(s[k] == x[k] for k in ("state", "npi", "postal"))
        and norm(s["city"]) == norm(x["city"])
        and set(street_keys(s["street"])) & set(street_keys(x["street"]))
    ]
    return bool(relevant) and all(
        not x.get("suppressed_suite") and normalize(s["suite"]) == normalize(x["suite"])
        for x in relevant
    )


def run(postals):
    inputs = {}
    for p, sha in [
        (
            DIR / "dac.json",
            "6637de9a2db9a7aace87565222c216e05fd820dfb63ed63d42f81d496f846a5c",
        ),
        (DIR / "preferred.json", ROSTER),
        (DIR / "terms.json", TERMS),
        (DIR.parent / "discovery-census/oscar_dac.json", DAC),
    ]:
        require(digest(p) == sha, "Source drift")
        inputs[p.name] = sha
    links = json.loads((DIR / "dac.json").read_bytes())["links"]
    byrow = {
        r["row"]: r
        for r in json.loads(
            (DIR.parent / "discovery-census/oscar_dac.json").read_bytes()
        )["rows"]
    }
    sites = json.loads((DIR / "preferred.json").read_bytes())["states"]
    terms = json.loads((DIR / "terms.json").read_bytes())["states"]
    chosen = {
        i: r
        for i, r in enumerate(links)
        if r["primary_confirmed"] and r["site"]["postal"] in postals
    }
    geo, files = locate(
        {(r["site"]["postal"], r["site"]["street"]) for r in chosen.values()}
    )
    result = []
    for i, r in chosen.items():
        s = r["site"]
        st = s["state"]
        d = byrow[r["dac_row"]]
        require(
            match(s, d) and norm(r["term"]["business"]) == norm(d["business"]),
            "DAC mismatch",
        )
        good = suite(s, byrow.values()) and suite(s, sites[st]["sites"])
        g = next(
            j
            for j, v in enumerate(geo)
            if (v["postal"], v["street"]) == (s["postal"], s["street"])
        )
        c = geo[g]["county"]
        gap = c in terms[st]["gaps"] and c in terms[st]["county"]
        result.append(
            {
                "link": i,
                "address": g,
                "suite_consistent": good,
                "empty": gap,
                "review": r["single_tier_plans"]
                if good and gap and s["accepting"] == "accepting"
                else [],
            }
        )
    return {
        "inputs": inputs,
        "files": files,
        "geo": geo,
        "results": result,
        "scope": "Zero-based dac.json links and geo offsets, one-based DBF records. Hits give county file, record, side, TFID, TLID, road, endpoints, parity. Range corroboration only. Blank suites do not prove unit identity. Product-level December disclosure only.",
    }


if __name__ == "__main__":
    report = run(set(sys.argv[2:]))
    with Path(sys.argv[1]).open("x") as f:
        json.dump(report, f, sort_keys=True, indent=2)
    print(len(report["results"]), sum(bool(x["review"]) for x in report["results"]))
    for a in report["geo"]:
        print(a["postal"], a["county"], [v[0] for v in a["hits"]], a["uncertain"])
