"""Oscar South Carolina 2027 panel and launch gap. No price or directory ingestion."""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

import pdfplumber
import pypdfium2

from scripts.discovery_ky import digest, require
from scripts.discovery_mmo import records
from scripts.discovery_panels import PUFS
from scripts.discovery_va import BROKERS, INDEX, INDEX_SHA, VARIANTS

DATA = {
    "issuer.json": (
        "https://d3ul0st9g52g6o.cloudfront.net/ffm/cms-data-index.json",
        "4f6bf9672b76cb949014f068cb1d475975fa26a4e6f2e3ba9d6f00c240d020fc",
    ),
    "network.pdf": (
        "https://cdn.sanity.io/files/jnbz686p/hioscar_production/e8ba989857caa55059a1f122f01cd6dcf7da985f.pdf",
        "f4c08f7c7061753a5dcc5d95e136498282d8fb3ec3ea4c1208197b0a64792a7b",
    ),
    "grid.pdf": (
        "https://cdn.sanity.io/files/jnbz686p/hioscar_production/90723f5026808b8a6f69cfaf9fbfc2fd12e540b6.pdf",
        "8262e40144f2ed0725c4a00a740773920ded20514d97167596234cc46ae4cafe",
    ),
    "forms.html": (
        "https://www.hioscar.com/forms/2027/sc",
        "a8f9aee19c94c88b5ef761ee3bcc1c5eb9181d6932f3e3e0539a4b2834d02a0d",
    ),
    "plan-96efab37396cbdec": (
        "https://d3ul0st9g52g6o.cloudfront.net/ffm/plans.json",
        "4d83095b40aafcf72ec6ea3f6a3c63750116da6f77c1218ae38344c11ca6121e",
    ),
    "59798SC-69d8ea48cbf01dd7": (INDEX, INDEX_SHA),
    "oscar.html": (
        BROKERS,
        "0be5a0c369c090e82b94719f6e42e85bb7e3d8af42bed43c9862064d3b8d66a8",
    ),
}


def classify(lines, names):
    result = defaultdict(list)
    zone = None
    for line in lines:
        if line == "hioscar.com":
            break
        if line in names:
            zone = names[line]
        else:
            require(zone and line.strip(), "Missing county label")
            result[zone].append(line)
    return dict(result)


def audit(raw, folder, broker):
    for name, (_, sha) in DATA.items():
        base = broker if name == "oscar.html" else raw if "." not in name else folder
        require(digest(base / name) == sha, "Changed " + name)

    def rows(key):
        name = key + "-puf.zip"
        require(digest(raw / name) == PUFS[name][1], "Changed federal input")
        for r in records(raw / name):
            if (
                r["BusinessYear"],
                r["StateCode"],
                r["IssuerId"],
                r["MarketCoverage"],
                r["DentalOnlyPlan"],
            ) == ("2027", "SC", "59798", "Individual", "No"):
                yield r

    (panel,) = rows("network")
    require(
        panel["NetworkId"] == "SCN001"
        and panel["NetworkURL"]
        == "https://www.hioscar.com/search/?networkId=075&year=2027",
        "Changed network",
    )
    counties = set()
    for r in rows("service-area"):
        require(
            r["PartialCounty"] == "No"
            and not r["ZipCodes"]
            and r["ServiceAreaId"] == "SCS001",
            "Check partial county",
        )
        counties.add(r["County"])
    links = json.loads((folder / "issuer.json").read_bytes())
    require(links["plan_urls"] == [DATA["plan-96efab37396cbdec"][0]], "Changed roster")
    plans = {
        p["plan_id"]: p["marketing_name"]
        for p in json.loads((raw / "plan-96efab37396cbdec").read_bytes())
        if p["plan_id"].startswith("59798SC001")
        and p["years"] == [2027]
        and p["plan_id_type"] == "HIOS-PLAN-ID"
        and p["network"] == [{"network_tier": "PREFERRED"}]
    }
    forms = (folder / "forms.html").read_text()
    grid = {}
    with pdfplumber.open(folder / "grid.pdf", pages=range(2, 8)) as doc:
        for p in doc.pages:
            table = p.extract_table()
            require(table[0][0] == "SC | 2027 | On-Exchange Plans", "Incorrect market")
            for n, heading in enumerate(table[1][1:], 1):
                name = " ".join(heading.split())
                require(
                    name not in grid
                    and table[3][n].splitlines()[-1] == "Oscar South Carolina",
                    "Grid name conflict",
                )
                grid[name] = [p.page_number, n]
    designs = {}
    for r in rows("plan-attributes"):
        pid = r["StandardComponentId"]
        key = r["PlanId"]
        variant = key[-2:]
        if variant not in VARIANTS:
            continue
        name = plans[pid]
        url = r["URLForSummaryofBenefitsCoverage"]
        require(
            r["NetworkId"] == "SCN001"
            and r["ServiceAreaId"] == "SCS001"
            and r["PlanType"] == "HMO"
            and r["PlanMarketingName"] == name
            and url in forms
            and key.replace("-", "") in url,
            "SBC or area conflict",
        )
        candidates = [
            k
            for k in grid
            if k.replace(VARIANTS[variant], "") == name
            and (not VARIANTS[variant] or VARIANTS[variant] in k)
        ]
        (exact,) = candidates
        designs[key] = {"name": exact, "sbc": url, "page_column": grid.pop(exact)}
    require(
        not grid and len(plans) == 14 and len(counties) == 6 and len(designs) == 29,
        "Changed panel",
    )
    broker_page = (broker / "oscar.html").read_text()
    require(
        all(DATA[name][0] in broker_page for name in ("network.pdf", "grid.pdf")),
        "Different broker links",
    )
    with pypdfium2.PdfDocument(folder / "network.pdf") as doc:
        first, second = [page.get_textpage().get_text_bounded() for page in doc]
    require(
        "Individual South Carolina" in first
        and "Our 2027 Participating Hospital List" in second,
        "Check hospital list",
    )
    names = {
        v[0].removesuffix(" County"): k
        for k, v in json.loads(Path("site/us/data/SC.json").read_bytes()).items()
    }
    hospitals = classify(
        second.split("Our 2027 Participating Hospital List")[1].strip().splitlines(),
        names,
    )
    require(
        sum(map(len, hospitals.values())) == 15 and len(hospitals) == 9,
        "Unexpected hospitals",
    )
    index = (raw / "59798SC-69d8ea48cbf01dd7").read_bytes()
    require(
        b"59798SC" not in index and not re.search(rb"oscar-075-in-network", index),
        "Review new source",
    )
    return {
        "year": 2027,
        "issuer": "59798",
        "network": panel,
        "counties": sorted(counties),
        "designs": designs,
        "hospital_names_by_location": hospitals,
        "listed_hospital_counties_outside_service_area": sorted(
            hospitals.keys() - counties
        ),
        "offered_counties_without_named_hospital": sorted(counties - hospitals.keys()),
        "sources": DATA,
        "pufs": PUFS,
        "status": "hold_075_absent_in_december_index",
        "new_prices": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("raw", "folder", "broker"):
        parser.add_argument(name, type=Path)
    print(json.dumps(audit(**vars(parser.parse_args())), sort_keys=True, indent=2))
