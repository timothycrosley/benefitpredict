"""Verify Idaho and Vermont exchange identity across filing years before pricing."""

import csv
import gzip
import json
from compression import zstd
from zipfile import ZipFile

from scripts.discovery_cdphp import ARCHIVE, MEMBERS
from scripts.discovery_continuity import historical
from scripts.discovery_households import checked_plans
from scripts.discovery_ky import rows
from scripts.discovery_rates import digest, require
from scripts.wa_storage import ROOT

RAW = ROOT / "raw/parity20"
PUF = {
    "ID": (
        "idahosbepuf2026.zip",
        "e983caa820967b0131706714186cce40700e2486a9b970b531448e29bd45c157",
    ),
    "VT": (
        "vermontsbepuf2026.zip",
        "a16f28e7d50ecf93c1d92335f116dd272cffbfc5c261088459bb866cc4aa6342",
    ),
}
INDEXES = {
    "mvp": (
        "9bca38cd9e9770eb06b6c270a070d7170659fc327bba101c72dc17b3bbab4eae",
        "https://mrf.healthsparq.com/mvp-egress.nophi.kyruushsq.com/prd/mrf/MVP_I/MVP/2026-12-01/tableOfContents/2026-12-01_MVP_index.json.gz",
    ),
    "blue": (
        "f8801351ba91881ed353debe0cff21814c44cc1ea4580c7b8ffc8e036932f0bb",
        "https://www.bluecrossvt.org/documents/toc-json",
    ),
}
EVIDENCE = "e35233978150bba661b0f10ce9d146170f3acecedf6b7c1835efb0d375d751f6"
ROUTES = "7cbc44c57c1f274f8e6dda40e5e548bbbf9d537070096d3a8164bd3cebbfeb97"
AUDIT = "966c96cf198e010e02126b1c84f3b01c371dcd40f28ce3f08359a1b2a255ed09"
BC = "7330fb6a0495d8332b7e3b524d2dc8af44c15d4a5688abd4394760938f34ef8f"
BCURL = "https://mrfhosting.bcbsvt.nasco.com/2026-11-01_BCBSVT_0020_PPO_QHP_EPO_in-network-rates.json.gz"
PILOT = "77566VT0040001"


def pinned(path, sha):
    require(digest(path) == sha, "Changed evidence " + path.name)
    return json.loads(path.read_bytes())


def earlier(state):
    name, sha = PUF[state]
    path = RAW / name
    require(digest(path) == sha, "Prior exchange file")
    return historical(path, state, {"44648", "77566", "13627"})


def continuity(pid, plan, counties, history):
    plans, networks, areas = history
    prev = plans[pid]
    issuer = pid[:5]
    area = plan["Service Area ID"]
    nid = plan["Network ID"]
    require(
        prev["NETWORK ID"] == nid
        and prev["SERVICE AREA ID"] == area
        and prev["PLAN TYPE"] == plan["Plan Type"]
        and prev["HIOS PRODUCT ID"] == plan["HIOS Product ID"] == pid[:10]
        and prev["PLAN ID"] == pid + "-01"
        and plan["HIOS Plan ID"] == pid
        and prev["ISSUER ID"] == issuer
        and plan[r"QHP\Non QHP"] == "Both",
        "Changed plan, product, network, area or exchange",
    )
    face = {k[2]: v for k, v in areas.items() if k[:2] == (issuer, area)}
    expected = {"*"} if pid[5:7] == "VT" else set(counties)
    require(face.keys() == expected and not any(face.values()), "Changed geography")
    return {
        "network": nid,
        "area": area,
        "network_2026": networks[issuer, nid]["NETWORK NAME"],
        "plan_type": prev["PLAN TYPE"],
        "name_2026": prev["PLAN MARKETING NAME"].strip(),
        "name_2027": plan["Plan Marketing Name"].strip(),
        "counties": sorted(counties),
    }


def vermont_sources(sources):
    hashes = {}
    with (
        ZipFile(ARCHIVE) as outer,
        outer.open("2026-10-20-RBIS.zip") as member,
        ZipFile(member) as rb,
    ):
        areas = [
            r
            for r in rows(rb, "ISSUER_SERVICE_AREA", hashes)
            if r["HIOS Issuer ID"] in {"13627", "77566"}
            and r["Market"] == "Individual"
            and r["Service Area ID"] == "VTS001"
        ]
    require(
        len(areas) == 2
        and {r["HIOS Issuer ID"] for r in areas} == {"13627", "77566"}
        and all(
            r["State"] == "Yes"
            and r["Partial County"] == "No"
            and not r["County Name"]
            and not r["Service Area Zip Code (s) "]
            for r in areas
        )
        and list(hashes.values())
        == [MEMBERS["RBIS.ISSUER_SERVICE_AREA_20261020163407"]],
        "Vermont statewide scope",
    )
    plans = {}
    for label, (sha, url) in INDEXES.items():
        path = (
            ROOT
            / "archive/blobs"
            / sha[:2]
            / (sha + (".gz" if label == "mvp" else ".json.zst"))
        )
        with (gzip.open if label == "mvp" else zstd.open)(path, "rb") as f:
            body = f.read(12_000_000)
        import hashlib

        require(
            digest(path) == sha or hashlib.sha256(body).hexdigest() == sha,
            "TOC checksum",
        )
        doc = json.loads(body)
        for ordinal, group in enumerate(doc["reporting_structure"]):
            eligible = [
                p
                for p in group["reporting_plans"]
                if p.get("plan_market_type") == "individual"
                and p["plan_id_type"] == "hios"
                and p["plan_id"][:7] in {"13627VT", "77566VT"}
            ]
            if not eligible:
                continue
            files = group["in_network_files"]
            if label == "mvp":
                (p,) = eligible
                pid = p["plan_id"]
                (f,) = files
                u = f["location"]
                require(
                    pid.startswith("77566VT004")
                    and pid not in plans
                    and sorted(
                        (q["plan_id"], q["plan_market_type"])
                        for q in group["reporting_plans"]
                    )
                    == [(pid, "group"), (pid, "individual")]
                    and u
                    == url.split("tableOfContents/")[0]
                    + "inNetworkRates/2026-12-01_"
                    + pid
                    + "_MVP-Health-Care,-Inc.json.gz",
                    "MVP scope",
                )
                plans[pid] = {
                    "label": "MVP",
                    "url": u,
                    "market": "individual and group named separately",
                    "ordinal": ordinal,
                    "toc_name": p["plan_name"],
                }
            else:
                require(
                    doc["last_updated_on"] == "2026-11-01"
                    and len(eligible) == 18
                    and len(files) == 286
                    and ordinal == 4,
                    "Blue structure",
                )
                require(
                    [f["location"] for f in files if "nasco.com/" in f["location"]]
                    == [BCURL],
                    "Blue host ambiguity",
                )
                for p in eligible:
                    key = p["plan_id"]
                    plans.setdefault(
                        key,
                        {
                            "label": "BCBSVT",
                            "url": BCURL,
                            "ordinal": ordinal,
                            "market": "individual product, 285 host links excluded",
                            "toc_name": [],
                        },
                    )["toc_name"].append(p["plan_name"])
    require(
        len(plans) == 17 and "77566VT0040013" not in plans, "Review changed Plan IDs"
    )
    records = {}
    with sources.open() as f:
        for r in csv.DictReader(f):
            u = r["source_without_query"]
            if u in {p["url"] for p in plans.values()}:
                require(
                    records.setdefault(u, r["sha256"]) == r["sha256"],
                    "Ambiguous digest",
                )
    for p in plans.values():
        p["source_sha256"] = records[p["url"]]
    require(records[BCURL] == BC, "BCBSVT schedule")
    return plans, areas


def check(idaho, household, sources):
    links = pinned(household / "evidence.json", EVIDENCE)["VT"]
    prelim = checked_plans(json.loads((household / "manifest.json").read_bytes()))
    routes = pinned(idaho / "routes.json", ROUTES)
    review = pinned(idaho / "audit.json", AUDIT)
    byid = {v["hios_id"]: (k, v) for k, v in review["plans"].items()}
    identity = {}
    prev = earlier("ID")
    for label in ["IDCN", "IPPO"]:
        route = routes["routes"][label]
        for pid, names in route["ids_in_both_index_and_cms"].items():
            cid, r = byid[pid]
            link = continuity(pid, prelim[pid], r["counties"], prev)
            require(
                [link["name_2026"]] == names
                and link["counties"] == sorted(route["county_scope"])
                and link["area"] == route["service_area"]
                and link["network"] == route["network"]
                and r["category"] == "Renewing"
                and pid not in identity,
                "Regence plan link",
            )
            identity[pid] = dict(
                **link,
                label=label,
                local_id=cid,
                url=route["url"],
                source_sha256=route["source_sha256"],
            )
    require(len(identity) == 9, "Regence cohort")
    maps, areas = vermont_sources(sources)
    prev = earlier("VT")
    for pid, x in links["links"].items():
        if not x["local_id"]:
            continue
        link = continuity(pid, prelim[pid], links["existing_counties"], prev)
        key = pid if pid.startswith("77566") else pid[:10]
        identity[pid] = dict(
            **link, **maps[key], local_id=x["local_id"], disclosed_id=key
        )
    require(len(identity) == 35, "Identity scope")
    return {
        "reviewed": "2026-12-25",
        "prior": PUF,
        "indexes": dict(**INDEXES, regence=routes["indexes"]["44648"]),
        "statewide": areas,
        "plans": identity,
        "identity_controls": [AUDIT, ROUTES, EVIDENCE],
        "limits": "2026 exchange -01 plans matched by HIOS to preliminary 2027 identity and public local eligibility. No directory or 2027 price claim. MVP both markets, BCBSVT product only. Exclude two Regence peers and MVP Secure.",
    }
