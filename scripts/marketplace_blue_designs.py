"""Audit same-name Blue Plus exchange designs. Never reassign summary IDs."""

import csv
import hashlib
import json
from collections import defaultdict
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.marketplace_connecticut import URR, URR_SHA, URR_URL
from scripts.marketplace_extensions import validate_files
from scripts.marketplace_minnesota_hp import PRIOR
from scripts.national_release import hashfile
from scripts.national_verify import require

BLUE = PRIOR.parent / "mn2027blue-6km6ivo0"
RBIS = PRIOR.parent / "rbis-benefits-x4mn7_zp"
PINS = {
    PRIOR: "d34c82f8d88d9f3617dd26d3a39a4c80d3018d4b88a085a9f9de763157fd1625",
    BLUE: "7a31870749f62565eea04b9e1759c18c6cc6d81550d08ee4a5ad8a2993ca508e",
    RBIS: "b46fa4c58183e74657e5a3ba33f463dbf087a66c4eaf3b5db893276b7842ae54",
}
NETWORKS = {
    "MNN012": "Blue Plus Minnesota Value Network",
    "MNN005": "Blue Plus Metro MN Network",
    "MNN007": "Blue Plus Southeast MN Network",
}


def filings():
    require(hashfile(URR) == URR_SHA, "CMS review archive")
    result = {}
    with ZipFile(URR) as z:
        (file,) = [n for n in z.namelist() if n.startswith("PUF_WKSH2_")]
        with TextIOWrapper(z.open(file), encoding="cp1252") as stream:
            for r in csv.DictReader(stream):
                if (
                    r["SUB_TRK_NUM"] != "URR-57129MN-2027-10"
                    or r["EXCHANGE"] != "Yes"
                    or r["PLAN_CAT"] not in {"New", "Renewing"}
                ):
                    continue
                pid = r["PLAN_ID"]
                require(
                    pid not in result and r["EFF_DT_PLAN"] == "01/01/2027",
                    "Duplicate or stale annual filing",
                )
                result[pid] = {
                    k: r[k]
                    for k in (
                        "PLAN_NAME",
                        "METAL",
                        "AV_METAL",
                        "PLAN_TYPE",
                        "ADJ_FACT_AV_CS",
                        "ADJ_FACT_CSR_LD",
                        "ADJ_FACT_NON_EHB",
                        "TEMPLATE_ID",
                    )
                }
    return result


def collect(d):
    groups = defaultdict(dict)
    for name, count in (
        ("base", 1),
        ("variants", 1),
        ("services", 45),
        ("coverage", 15),
        ("limits", 6),
    ):
        t = d.read_parquet(str(RBIS / (name + ".parquet"))).filter(
            "left(plan_id,5)='57129'"
        )
        rows = defaultdict(list)
        for values in t.fetchall():
            item = dict(zip(t.columns, values))
            pid = item.pop("plan_id")
            item.pop("source_line", None)
            rows[pid].append(item)
        require(
            len(rows) == 95 and all(len(v) == count for v in rows.values()),
            "Incomplete " + name,
        )
        for pid, v in rows.items():
            groups[pid][name] = sorted(v, key=lambda r: json.dumps(r, sort_keys=True))
    return groups


def verify_group(members, reviewed, source):
    anchors = members.keys() & reviewed.keys()
    require(len(anchors) == 1, "Need one direct summary")
    anchor = next(iter(anchors))
    doc = reviewed[anchor]
    reference = members[anchor]
    require(all(entry == reference for entry in members.values()), "Mixed CMS terms")
    base = reference["base"][0]
    variant = reference["variants"][0]
    require(
        doc["variant"] == "01"
        and doc["name"] == variant["variant_name"]
        and doc["sha256"] == source[doc["source"]],
        "SBC identity",
    )
    require(
        [x * 100 for x in doc["deductible"] + doc["maximum"]]
        == [
            base[k + "_cents"]
            for k in ("ded_individual", "ded_family", "oop_individual", "oop_family")
        ],
        "Limit mismatch",
    )
    return anchor, hashlib.sha256(
        json.dumps(reference, sort_keys=True).encode()
    ).hexdigest()


def apply(db, folder):
    if folder is None:
        saved = db.execute(
            "select version from imported where name='blue_designs'"
        ).fetchone()
        if not saved:
            return
        folder = saved[0]
    require(
        Path(folder) == BLUE
        and db.execute("select version from imported where name='minnesota'").fetchone()
        == (str(PRIOR),),
        "Unexpected Blue Plus package",
    )

    metadata = {}
    for path, pin in PINS.items():
        require(hashfile(path / "metadata.json") == pin, "Review input changes")
        metadata[path] = json.loads((path / "metadata.json").read_bytes())
        validate_files(path, metadata[path]["files"])
    reviewed = json.loads((BLUE / "benefits.json").read_bytes())
    submitted = filings()
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "500MB", "max_temp_directory_size": "0GB"}
    ) as d:
        profiles = collect(d)
        q = d.execute
        d.read_parquet(str(PRIOR / "plans.parquet")).filter(
            "left(plan_id,5)='57129'"
        ).create_view("plans")
        rows = q(
            "select distinct plan_id,name,filing_name,network_name,metal,submission,easy_compare from plans"
        ).fetchall()
        require(
            len(rows) == 95
            and {r[0] for r in rows} == submitted.keys() == profiles.keys(),
            "MNsure ID alignment",
        )
        groups = defaultdict(dict)
        for pid, name, filing, network, metal, submission, standard in rows:
            p = profiles[pid]
            p["filing"] = submitted[pid]
            p["mnsure"] = [name, network, standard]
            b = p["base"][0]
            v = p["variants"][0]
            require(
                submission == "URR-57129MN-2027-10"
                and filing == submitted[pid]["PLAN_NAME"]
                and metal == b["metal"] == v["metal"]
                and metal.removeprefix("Expanded ") == submitted[pid]["METAL"],
                "Filing name or metal",
            )
            require(
                b["candidate_2027"]
                and b["published"] == "Yes"
                and b["lifecycle"] == "Published"
                and v["variant"] == "Exchange variant (no CSR)"
                and network == NETWORKS[b["network_id"]],
                "Exchange scope",
            )
            groups[v["variant_name"]][pid] = p
        links = []
        for title, members in groups.items():
            anchor, digest = verify_group(
                members, reviewed, metadata[BLUE]["source_urls"]
            )
            for pid in members:
                links.append((pid, title, anchor, pid == anchor, digest))
        require(len(groups) == 19 and len(links) == 95, "Unexpected design count")
        q(
            "create table designs(plan_id varchar,variant_name varchar,representative_id varchar,exact_summary boolean,comparison_sha varchar)"
        )
        d.executemany("insert into designs values (?,?,?,?,?)", links)
        q("""create table candidates as select plan_id,county,network_name,variant_name,representative_id,exact_summary,easy_compare,
    not exact_summary and not easy_compare as needs_confirmation,comparison_sha from plans join designs using(plan_id)""")
        stats = q(
            """select count(*),count(distinct plan_id),count(distinct variant_name),countif(exact_summary),countif(needs_confirmation),count(distinct plan_id) filter(needs_confirmation) from candidates"""
        ).fetchone()
        require(stats == (793, 95, 19, 168, 418, 55), "County counts")

        areas = q(
            "select plan_id,county,name,network_name from plans order by 1,2"
        ).fetchall()
        supply = db.execute("""select s.plan,s.county,s.name,o.name from official_supply s join offering o using(state,plan,county)
   where s.state='MN' and s.plan like '57129MN%' order by 1,2""").fetchall()
        require(areas == supply, "Blue Plus area identity")
        counties = defaultdict(list)
        for pid, county, _, _ in areas:
            counties[pid].append(county)
        output = []
        for pid, title, anchor, exact, digest in links:
            profile = profiles[pid]
            standard = profile["mnsure"][2]
            proof = {
                "scope": "Variant-level corroboration only. Benefits, premiums and document identity remain plan-specific.",
                "inputs": {str(k): v for k, v in PINS.items()},
                "urr_sha": URR_SHA,
                "urr_url": URR_URL,
                "rbis": metadata[RBIS]["source"],
                "members": sorted(groups[title]),
                "counties": counties[pid],
                "compared": profile,
            }
            if exact:
                proof["exact_source"] = reviewed[pid]["source"]
                proof["exact_sha"] = reviewed[pid]["sha256"]
            output.append(
                (
                    pid,
                    title,
                    digest,
                    exact,
                    standard,
                    len(counties[pid]),
                    json.dumps(proof, sort_keys=True),
                )
            )
    with db:
        db.execute(
            """create table if not exists blue_design_corroboration(plan primary key,variant_name,comparison_sha,exact_summary,easy_compare,county_count,detail)"""
        )
        db.execute("delete from blue_design_corroboration")
        db.executemany(
            "insert into blue_design_corroboration values(?,?,?,?,?,?,?)", output
        )
        db.execute("replace into imported values('blue_designs',?)", (str(BLUE),))
