"""Audit UPMC's 2027 Pennsylvania individual issuer migration against local evidence.

The state approved a consumer crosswalk. Applying any 2026 facility disclosure
to the successor issuer remains an inference. No fetches or publication.
"""

import argparse
import csv
import hashlib
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.discovery_continuity import historical, load_areas, unique
from scripts.discovery_rates import SHA, URL, digest, require

PA = "https://www.pa.gov/content/dam/copapwp-pagov/en/insurance/documents/posted-filings-reports-orders/aca-health-rate-filings/plan-year-2027/individual-market/upmchn-rate-change-decision-indv-mkt.pdf"
FILING = "sbc-705e8fc80b45f122"
FILING_SHA = "94bcbc6c5bdf9598452ec1af25d9bb7776fd0baa0a1e3fb7dfecdccfcd330cd6"
INDEX = "https://content.upmchp.com/publicweb/table-of-contents/2026-12-01_UPMC-Health-Plan_index.json"
INDEX_SHA = "de2af84cb0b593b0b47d2d13418d90af5c8143cf69841a96c5ff1a72f9bf9e2f"
DAY = "2026-11-23"
PERRY = "42099"
OLD = "16322"
NEW = "16481"
NETWORKS = {
    "PAN006": ("Partner", "PAS004", "EPO", "16322PA005", "16481PA012"),
    "PAN007": ("Select", "PAS005", "EPO", "16322PA005", "16481PA012"),
    "PAN008": ("Premium", "PAS007", "PPO", "16322PA004", "16481PA005"),
    "PAN009": ("Premium", "PAS006", "PPO", "16322PA004", "16481PA005"),
}
CODES = {"43235", "43239", "45380", "45385"}


def pages(path, first, last):
    return subprocess.check_output(
        ["pdftotext", "-layout", "-f", str(first), "-l", str(last), path, "-"],
        text=True,
    )


def plan_changes(lines):
    """Table 10. Several discontinued plans can map into one new ID."""
    mapped = defaultdict(list)
    old = set()
    for line in lines:
        text = " ".join(line.split())
        if not re.match(r"Plan \d+ ", text) or " On/Off " not in text:
            continue
        (pid,) = re.findall(r"16481PA\d{7}", text)
        prior = re.findall(r"16322PA\d{7}", text)
        if " DM " in text:
            require(
                len(prior) == 1 and prior[0] not in old,
                "Missing or duplicate prior plan",
            )
            old.add(prior[0])
            require(pid not in mapped or mapped[pid], "Mapped and new plan conflict")
            mapped[pid].append(prior[0])
        else:
            require(
                " N " in text and not prior and pid not in mapped, "Invalid new plan"
            )
            mapped[pid] = []
    return dict(mapped)


def covered(lines, names):
    """Page 67. County names wrap onto the preceding line for long lists."""
    result = {}
    for i, line in enumerate(lines):
        pid = line[:14]
        if not re.fullmatch(r"16481PA\d{7}", pid) or "On/Off" not in line[110:130]:
            continue
        prefix = lines[i - 1][193:].strip()
        counties = (prefix if prefix.endswith(",") else "") + line[193:].strip()
        values = [names[k.strip().lower()] for k in counties.split(",")]
        require(
            pid not in result and len(values) == len(set(values)),
            "Duplicate county summary",
        )
        result[pid] = set(values)
    return result


def perry(path, plans):
    """Read unformatted cells only under Perry, aligned to p. 68 ID centers."""

    def words(page):
        xml = subprocess.check_output(
            ["pdftotext", "-bbox", "-f", str(page), "-l", str(page), path, "-"]
        )
        return [
            (float(w.get("xMin")), float(w.get("yMin")), w.text)
            for w in ET.fromstring(xml).findall(".//{*}word")
        ]

    rows = [(y, t) for _, y, t in words(68) if t in plans]
    page = words(70)
    ((x0, y0),) = [(x, y) for x, y, t in page if t == "Perry"]
    result = {}
    for x, y, text in page:
        if y <= y0 or abs(x - x0) >= 8:
            continue
        require(re.fullmatch(r"\d+\.\d{1,2}", text), "Unexpected Perry value")
        nearby = [pid for yy, pid in rows if abs(y - yy) < 0.2]
        if not nearby:
            continue
        (pid,) = nearby
        require(
            pid not in result and plans[pid]["network"] == "PAN009",
            "Unexpected premium",
        )
        result[pid] = int(Decimal(text) * 100)
    return result


def catalog(site, offers, plans, inputs):
    """Validate before treating a missing cell as a plan availability lead."""

    def read(f):
        inputs[str(f)] = digest(f)
        return json.loads(f.read_bytes())

    names = {
        r[0].removesuffix(" County").lower(): c
        for c, r in read(site / "data/PA.json").items()
    }
    rows = {}
    for c in sorted({c for pid, c in offers}):
        data = read(site / "data/PA27" / (c + ".json"))
        require(data["year"] == 2027, "Changed Pennsylvania catalog year")
        for r in data["plans"]:
            pid = r["id"]
            if not pid.startswith(NEW + "PA"):
                continue
            kind = plans[pid]["network"]
            require(
                (pid, c) not in rows
                and r["issuer"] == "UPMC Health Network"
                and r["name"].replace("and Vison", "and Vision") == plans[pid]["name"]
                and r["type"] == plans[pid]["plan_type"]
                and r["network"] == NETWORKS[kind][0] + " Network",
                "Catalog identity mismatch",
            )
            rows[pid, c] = r
    return rows, names


def check_perry(premiums, rows, offers):
    require(
        {(pid, PERRY) for pid in premiums} == offers.keys() - rows.keys()
        and not rows.keys() - offers.keys(),
        "Unexpected catalog differences",
    )
    for pid, amount in premiums.items():
        require(offers[pid, PERRY]["rating_area"] == "9", "Perry area")
        schedules = [rows[pid, c]["rates"]["9"] for c in ("42041", "42043", "42075")]
        band = schedules[0]
        require(
            all(b == band for b in schedules)
            and len(band) == 51
            and sorted(band) == band
            and band[7] == amount > 0,
            "Perry schedule mismatch",
        )


def index_routes(index, history, sources):
    require(
        index["reporting_entity_name"] == "UPMC Health Plan"
        and index["last_updated_on"][:10] == DAY,
        "Unexpected UPMC index",
    )
    linked = {}
    for g in index["reporting_structure"]:
        for p in g["reporting_plans"]:
            if p["plan_id_type"] != "HIOS" or p["plan_market_type"] != "individual":
                continue
            prior = p["plan_id"]
            require(not prior.startswith(NEW + "PA"), "Recheck direct successor IDs")
            if prior not in history:
                continue
            h = history[prior]
            label, _, _, product, _ = NETWORKS[h["NETWORK ID"]]
            require(
                p["issuer_name"] == "UPMC Health Options"
                and prior.startswith(product)
                and p["plan_name"].endswith(" - " + label + " Network")
                and " - " + label + " Network" in h["PLAN MARKETING NAME"]
                and prior not in linked,
                "Index plan mismatch",
            )
            (file,) = g["in_network_files"]
            source = file["location"]
            require(
                re.fullmatch(
                    r"https://content\.upmchp\.com/publicweb/2026-12-01/in-network-rates/\d+-in-network-rates\.json",
                    source,
                ),
                "Network URL",
            )
            (hsh,) = sources[source]
            linked[prior] = {
                "source": source,
                "sha256": hsh,
                "network_label": label,
                "benefit_label_changed": p["plan_name"] != h["PLAN MARKETING NAME"],
            }
    return linked


def facilities(site, linked, raw_dir, inputs):
    """Verify only retained outpatient endoscopy summaries. Ignore office records."""
    facilities = {}
    used = defaultdict(set)
    counts = Counter()
    for file in sorted((site / "prices/networks").glob("42*.json")):
        county = file.stem
        for r in json.loads(file.read_bytes()):
            if not r.get("schedule", "").startswith("UPMC"):
                continue
            inputs[str(file)] = digest(file)
            require(
                r["index"] == INDEX
                and r["date"] == DAY
                and r["organizationNpi"]
                and r["facilityOnly"]
                and r["outpatientVerified"]
                and r["prices"] == r["related"],
                "Facility setting",
            )
            (h,) = {linked[k]["sha256"] for k in r["plans"]}
            for pid in r["plans"]:
                src = linked[pid]
                require(
                    src["source"] == r["source"]
                    and src["network_label"] + " Network" in r["networkName"]
                    and (pid, county) not in facilities,
                    "Facility plan link",
                )
                facilities[pid, county] = set(r["prices"])
            for service, values in r["prices"].items():
                code, suffix = service.split("-")
                med, n, lo, hi = values
                require(
                    code in CODES
                    and suffix in ("ASC", "HOSP")
                    and n >= 1
                    and 0 < lo <= hi
                    and med > 0,
                    "Facility prices",
                )
                # Quartiles are selected observations. The median can be interpolated.
                for amount in (lo, hi):
                    used[h].add((code, round(amount * 100)))
                    counts["quartile_cells"] += 1
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "110MB",
            "temp_directory": "",
            "max_temp_directory_size": "0GB",
        }
    ) as db:
        for h, values in used.items():
            path = raw_dir / h / "rates.parquet"
            inputs[str(path)] = digest(path)
            amounts = set(
                db.execute(
                    """select distinct billing_code,round(negotiated_rate*100)::bigint
               from read_parquet(?) where billing_code in (select unnest(?)) and billing_code_type='CPT'
               and billing_class='institutional' and negotiated_type='negotiated' and modifiers=''
               and service_codes in ('','CSTM-00')""",
                    [str(path), sorted(CODES)],
                ).fetchall()
            )
            require(values <= amounts, "Summary amount absent in retained file")
            counts["unique_code_amounts"] += len(values)
    return facilities, counts


def run(root, site, sources, rbis, out):
    old = root / "raw/parity20/pennsylvaniasbepuf2026.zip"
    filing = root / "raw/parity20" / FILING
    inputs = {str(p): digest(p) for p in (old, filing, rbis / "manifest.json", sources)}
    require(
        inputs[str(filing)] == FILING_SHA
        and "16322) to the legal entity UPMC Health Network, Inc. (HIOS Issuer ID 16481), effective 1/1/2027."
        in " ".join(pages(filing, 15, 15).split()),
        "Review migration terms",
    )
    plans, offers = load_areas(rbis, {NEW})
    history, networks, areas = historical(old, "PA", {OLD})
    changes = plan_changes(pages(filing, 35, 36).splitlines())
    require(
        changes.keys() == plans.keys()
        and {k for ids in changes.values() for k in ids} == history.keys(),
        "Crosswalk coverage",
    )
    current, names = catalog(site, offers, plans, inputs)
    counties = covered(pages(filing, 67, 67).splitlines(), names)
    require(
        {(pid, c) for pid, cs in counties.items() for c in cs} == offers.keys(),
        "Filing and Plan Finder disagree",
    )
    rates = perry(filing, plans)
    check_perry(rates, current, offers)
    with sources.open() as f:
        refs = defaultdict(set)
        for r in csv.DictReader(f):
            refs[r["source_without_query"]].add(r["sha256"])
    raw = subprocess.check_output(
        ["zstdcat", root / "archive/blobs/de" / (INDEX_SHA + ".json.zst")]
    )
    require(
        hashlib.sha256(raw).hexdigest() == INDEX_SHA and refs[INDEX] == {INDEX_SHA},
        "Disclosure revision",
    )
    linked = index_routes(json.loads(raw), history, refs)
    normalized = root / "normalized/national-20261220"
    for h in {r["sha256"] for r in linked.values()}:
        path = normalized / h / "meta.json"
        inputs[str(path)] = digest(path)
        require(
            json.loads(path.read_bytes())["last_updated_on"] == DAY, "Price snapshot"
        )
    local, checks = facilities(site, linked, normalized, inputs)
    rows = []
    stats = Counter()
    for (pid, c), a in sorted(offers.items()):
        p = plans[pid]
        network = p["network"]
        name, area, kind, product, successor = NETWORKS[network]
        prior_name = networks[OLD, network]["NETWORK NAME"]
        require(
            a["state"] == "PA"
            and p["product"] == successor
            and p["plan_type"] == kind
            and p["service_area"] == area
            and name in prior_name
            and " - " + name + " Network" in p["name"]
            and not a["zips"]
            and areas[OLD, area, c] == [],
            "Network or service area",
        )
        ids = sorted(changes[pid])
        for k in ids:
            prior = history[k]
            require(
                prior["HIOS PRODUCT ID"] == product
                and prior["NETWORK ID"] == network
                and prior["SERVICE AREA ID"] == area
                and prior["PLAN TYPE"] == kind,
                "Predecessor conflict",
            )
        explicit = [k for k in ids if k in linked]
        scope = (
            "new plan"
            if not ids
            else "mapped plan without exact index ID"
            if not explicit
            else "mapped plan with exact predecessor index ID"
        )
        services = {code for k in explicit for code in local.get((k, c), set())}
        review = (
            "inferred outpatient endoscopy only"
            if services
            else "no exact local screen"
        )
        stats[scope] += 1
        stats[review] += 1
        stats["plan_county_services"] += len(services)
        rows.append(
            dict(
                **a,
                prior_name=prior_name,
                prior_key="|".join(ids),
                scope=scope,
                level="issuer migration, 2027 prices unverified",
                screen_codes=len(services),
                review=review,
                index_ids="|".join(explicit),
                services="|".join(sorted(services)),
                catalog_match=int((pid, c) in current),
                perry_age21_cents=rates[pid] if c == PERRY else "",
            )
        )
    require(
        len(unique(rows, lambda r: (r["hios_id"], r["county"]))) == len(offers),
        "Duplicate keys",
    )
    out.mkdir(parents=True, exist_ok=False)
    csv_path = out / "opportunities.csv"
    with csv_path.open("x", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    report = {
        "inputs": inputs,
        "filing": PA,
        "filing_sha": FILING_SHA,
        "migration_page": 15,
        "crosswalk_pages": [35, 36],
        "county_page": 67,
        "perry_pages": [68, 70],
        "source": URL,
        "source_sha": SHA,
        "index": INDEX,
        "index_sha": INDEX_SHA,
        "price_date": DAY,
        "prior_routes": linked,
        "changes": changes,
        "perry_age21_cents": rates,
        "amount_checks": checks,
        "summary": stats,
        "files": {csv_path.name: digest(csv_path)},
        "limits": [
            "The filing maps prior customers to the new issuer. Benefits and provider participation can change. No 2027 prices verified.",
            "Only explicit predecessor IDs with retained outpatient endoscopy summaries are screened. Professional office records have setting conflicts and are excluded.",
            "Retained institutional code and quartile amounts agree at the file level. This does not verify individual facilities.",
            "Perry is missing from the reviewed local catalog. Its unformatted approved age-21 rates equal area 9 in three neighboring catalog counties.",
        ],
    }
    (out / "manifest.json").write_text(
        json.dumps(report, sort_keys=True, indent=2) + "\n"
    )
    print(stats, checks, rates)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "site", "sources", "rbis", "out"):
        parser.add_argument(key, type=Path)
    run(**vars(parser.parse_args()))
