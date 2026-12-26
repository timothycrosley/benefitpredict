"""Inspect UHC maternity opportunities with conservative holds. Never admit rates."""

import csv
import hashlib
import json
import re
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts.marketplace_admission_screen import screen
from scripts.marketplace_al_plans import MEMBER, NPPES
from scripts.marketplace_maternity import CMS_SHA, ENROLL, LINK_SHA, SOURCE
from scripts.marketplace_uhc_sites import DIRECTORIES, MATCH, MATCHSHA, Reader
from scripts.national_address import street_keys
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

LINKS = ROOT / "reports/national-discovery/admission-links-3i9iwul7"
DIRECTORY = ROOT / "reports/national-discovery/facility-directory-jqhgoes4"
ALIAS_SHA = "d3470d583a71ba2bc5ec22441f054b2f26e8de788f3e068ff9df40f33f6b6fe9"


def setup(d):
    for path, sha in [
        (
            LINKS / "audit.json",
            "7491dc7125ff2a7f75582c30660308f5e1d369b5aa09bf59335cc1f6de586fe9",
        ),
        (
            DIRECTORY / "audit.json",
            "84c0ef2ceb3963cd9a818462a5e5cda93e9bf549843755eacf07ff781a9ca106",
        ),
        (MATCH, MATCHSHA),
        (SOURCE / "cms.csv", CMS_SHA),
        (ENROLL / "links.json", LINK_SHA),
    ]:
        require(hashfile(path) == sha, "Source drift " + path.name)
    screen(d, LINKS)
    manifest = json.loads((DIRECTORY / "audit.json").read_bytes())
    files = []
    for state, meta in manifest.items():
        if state == "KS":
            continue
        path = DIRECTORY / (state + ".parquet")
        require(hashfile(path) == meta["file"], "Directory snapshot drift")
        files.append(str(path))
    d.read_parquet(str(MATCH)).create_view("site")
    d.read_parquet(files).create_view("plan")
    d.read_csv(str(SOURCE / "cms.csv"), all_varchar=True).create_view("measures")
    d.execute("""create temp table sites as
    with scope as (select distinct state,county,sha,code,network,plan_id from offerings where basket_unit and not prior and code in ('MS-DRG-788','MS-DRG-807') and state!='KS')
    select distinct r.state,r.county,r.npi,r.provider_group_id gid,r.members,r.names,r.exact_name,r.organization,r.business_name,s.ccn,s.street,m.Score,
    r.sha,r.code,r.cents,t.plan_id,p.tier
    from reviewed r join scope t on t.state=r.state and t.county=r.county and t.sha=r.sha and t.network=r.route and t.code=r.code
    left join site s on s.state=r.state and s.county=r.county and s.npi=r.npi
    left join measures m on s.ccn=m."Facility ID" and m."Measure ID"='SM_7'
    left join plan p on p.state=r.state and p.county=r.county and p.npi=r.npi and p.plan_id=t.plan_id and p.code=r.code and p.sha=r.sha and p.cents=r.cents and p.route=r.route and p.routed""")


def key(text):
    return re.sub("[^A-Z0-9]", "", (text or "").upper())


def names(row, aliases):
    billed = key(row["business_name"])
    if not billed:
        return "missing"
    if row["exact_name"]:
        return "legal"
    if billed in {key(a[0]) for a in aliases}:
        return "alias"
    if re.sub(r"(LLC|INC|CORPORATION|LTD|LP)$", "", key(row["organization"])) == billed:
        return "suffix"
    if len(billed) >= 20 and key(row["organization"]).startswith(billed):
        return "truncated"
    return "conflict"


def aliases(d):
    wanted = {
        n.encode() for (n,) in d.execute("select distinct npi from sites").fetchall()
    }
    results = defaultdict(list)
    with ZipFile(NPPES) as z:
        require(z.getinfo(MEMBER).file_size < 60000000, "Member size")
        data = z.read(MEMBER)
        require(hashlib.sha256(data).hexdigest() == ALIAS_SHA, "Alias member drift")
        for line in data.splitlines():
            if line.split(b",", 1)[0].strip(b'"') in wanted:
                n, name, kind, date = next(csv.reader([line.decode()]))
                results[n].append((name, kind, date))
    return results


def candidates(d):
    setup(d)
    other = aliases(d)
    table = d.execute(
        """select state,county,npi,gid,members,names,exact_name,organization,business_name,ccn,street,Score as capability,sha,code,cents,list(distinct plan_id order by plan_id) plans,list(distinct plan_id order by plan_id) filter (tier='NON-PREFERRED') as matched from sites group by all order by state,npi,gid,code,cents"""
    )
    fields = [x[0] for x in table.description]
    rows = []
    for values in table.fetchall():
        row = dict(zip(fields, values, strict=True))
        row["aliases"] = other[row["npi"]]
        row["identity"] = names(row, row["aliases"])
        rows.append(row)
    return rows


def facilities(state, wanted):
    ident, sha = DIRECTORIES[state]
    records = defaultdict(list)
    with (ROOT / "raw/parity20" / ("clinicians-" + ident)).open("rb") as f:
        reader = Reader(f)
        for item in ijson.items(reader, "item"):
            if item["type"] != "FACILITY" or item["npi"] not in wanted:
                continue
            records[item["npi"]].append(
                {
                    "name": item["facility_name"],
                    "types": item["facility_type"],
                    "date": item["last_updated_on"],
                    "addresses": [
                        [
                            a.get(k)
                            for k in ("address", "address_2", "city", "state", "zip")
                        ]
                        for a in item["addresses"]
                    ],
                    "plans": sorted(
                        {
                            (p["plan_id"], p["network_tier"])
                            for p in item["plans"]
                            if p["plan_id_type"] == "HIOS-PLAN-ID"
                            and 2027 in p["years"]
                        }
                    ),
                }
            )
        require(reader.h.hexdigest() == sha, "UHC directory drift")
    return records


from scripts.marketplace_admission_screen import check_raw
from scripts.marketplace_maternity import eligible
from scripts.marketplace_workers import admissions

NEW = ROOT / "raw/national-coverage/maternal-enrollment-rr41b3zo"
RECEIPT_SHA = "8e0acc855846ce8da472e9e5ae7a376b1b6ec9f152dbf2bd6251e600ba2f9da2"
DIRECTORIES = {
    **DIRECTORIES,
    "OK": (
        "40f5d9390d8c6729",
        "a185709c5d77907411aad98cba97c9e6ec5185614e3373ff564f5bc11400f9c0",
    ),
}


def enrollments():
    require(hashfile(NEW / "receipt.jsonl") == RECEIPT_SHA, "Receipt drift")
    files = {}
    for line in (NEW / "receipt.jsonl").read_text().splitlines():
        r = json.loads(line)
        path = NEW / r["filename"]
        require(hashfile(path) == r["sha256"], "Enrollment response drift")
        files[path.stem] = json.loads(path.read_bytes())
    for k, meta in json.loads((ENROLL / "links.json").read_bytes())["queries"].items():
        path = ENROLL / (k + ".json")
        if path.is_file():
            require(hashfile(path) == meta["sha256"], "Enrollment drift")
            files[k] = json.loads(path.read_bytes())
    for row in files.pop("MO"):
        for k in ("CCN", "NPI"):
            files.setdefault(row[k], []).append(row)
    return files


def capability():
    profiles = defaultdict(list)
    with (SOURCE / "cms.csv").open(encoding="utf-8-sig") as f:
        for m in csv.DictReader(f):
            profiles[m["Facility ID"]].append(m)
    return profiles


def exact_facility(records, reg):
    if len(records) != 1:
        return False
    r = records[0]
    if (
        r["types"] != ["ACUTE CARE HOSPITAL"]
        or len(r["addresses"]) != 1
        or r["date"] != "2026-12-15"
    ):
        return False
    street, suite, city, state, postal = r["addresses"][0]
    return (
        key(r["name"])
        in {key(reg["ORGANIZATION NAME"]), key(reg["DOING BUSINESS AS NAME"])}
        and not suite
        and (city.upper(), state, postal)
        == (reg["CITY"], reg["STATE"], reg["ZIP CODE"][:5])
        and bool(
            set(street_keys(street)).intersection(street_keys(reg["ADDRESS LINE 1"]))
        )
    )


def replay(d, state, npi, ccn, gid):
    ids = enrollments()
    identity = ids[npi]
    require(
        eligible(npi, ccn, identity, ids[ccn], capability()[ccn]),
        "Enrollment or service scope",
    )
    fac = facilities(state, {npi})[npi]
    require(exact_facility(fac, identity[0]), "Wrong facility or mixed campuses")
    (item,) = [r for r in admissions() if r["state"] == state]
    ((name, tin, members, labels, legal, street, county, sha),) = d.execute(
        """select distinct r.business_name,r.tin,r.members,r.names,r.organization,s.street,r.county,r.sha from reviewed r join site s using(state,npi,county) where state=? and npi=? and ccn=? and provider_group_id=?""",
        [state, npi, ccn, gid],
    ).fetchall()
    require(
        sha == item["digest"]
        and members == labels == 1
        and key(legal) == key(identity[0]["ORGANIZATION NAME"])
        and key(name) in {key(legal), key(identity[0]["DOING BUSINESS AS NAME"])}
        and set(street_keys(street)).intersection(
            street_keys(identity[0]["ADDRESS LINE 1"])
        ),
        "Billing ambiguity",
    )
    rows = d.execute(
        "select distinct code,cents,plan_id,tier from sites where state=? and npi=? and gid=?",
        [state, npi, gid],
    ).fetchall()
    prices = {}
    matches = defaultdict(set)
    held = set()
    for code, cents, pid, tier in rows:
        require(prices.setdefault(code, cents) == cents, "Rate conflict")
        if tier == "NON-PREFERRED" and [t for p, t in fac[0]["plans"] if p == pid] == [
            tier
        ]:
            matches[pid].add(code)
        else:
            held.add(pid)
    require(
        len(prices) == 2
        and all(codes == prices.keys() for codes in matches.values())
        and not held.intersection(matches),
        "Coverage conflict",
    )
    require(check_raw(item, {gid: (npi, name, tin, prices)}) == 2, "Raw rate conflict")
    return {
        "county": county,
        "state": state,
        "npi": npi,
        "ccn": ccn,
        "gid": gid,
        "legal": legal,
        "billed": name,
        "plans": sorted(matches),
        "exclude": sorted(held),
        "prices": prices,
        "source": item["source"],
        "sha": sha,
        "directory": fac,
        "directory_sha": DIRECTORIES[state][1],
        "admitted": False,
    }


TARGETS = {"TN": ("1114033628", "440184", 1384), "OK": ("1205846037", "370228", 978)}


def report(d):
    rows = candidates(d)
    en = enrollments()
    measures = capability()
    counts = Counter()
    units = set()
    for r in rows:
        n, c = r["npi"], r["ccn"]
        reasons = []
        if not c:
            reasons.append("missing CCN or registry street")
        elif r["capability"] != "Yes":
            reasons.append("no affirmative SM_7")
        if not r["matched"]:
            reasons.append("missing matching plan and locality")
        if r["names"] != 1:
            reasons.append("multiple billing names")
        if r["members"] != 1:
            reasons.append("multiple group members")
        if n not in en or c not in en:
            reasons.append("unverified enrollment")
        elif not eligible(n, c, en[n], en[c], measures[c]):
            reasons.append("failed enrollment or capability")
        elif key(r["business_name"]) == key(en[n][0]["DOING BUSINESS AS NAME"]) and key(
            r["organization"]
        ) == key(en[n][0]["ORGANIZATION NAME"]):
            r["identity"] = "enrolled DBA"
        if r["identity"] not in {"legal", "alias", "enrolled DBA"}:
            reasons.append("billing " + r["identity"])
        if (n, c, r["gid"]) != TARGETS.get(r["state"]):
            reasons.append("raw location and terms unverified")
        r["holds"] = reasons or ["independent product review"]
        counts.update(r["holds"])
        units.update((p, r["county"], r["code"]) for p in r["plans"])
    return {
        "units": len(units),
        "sites": len({r["npi"] for r in rows}),
        "hold_rows": dict(counts),
        "rows": rows,
        "admitted": 0,
    }


if __name__ == "__main__":
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "600MB", "max_temp_directory_size": "0GB"}
    ) as db:
        summary = report(db)
        print({k: v for k, v in summary.items() if k != "rows"}, flush=True)
        checks = {s: replay(db, s, *target) for s, target in TARGETS.items()}
    with reservation(2000000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="maternity-review-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        for name, data in [("gaps", summary), ("checks", checks)]:
            path = folder / (name + ".json")
            path.write_text(json.dumps(data, sort_keys=True))
            print(path, hashfile(path))
