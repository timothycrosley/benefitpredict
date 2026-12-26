"""Audit NC hospital disclosure samples without extrapolating product rates."""

import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from scripts.discovery_rates import digest, require

LOCAL = Path("build/discovery-nchpt")
PLAN = Path("build/discovery-nc/review.json")
TARGETS = {
    "Wilkes": "37193",
    "Lincoln": "37109",
    "Cleveland": "37045",
    "Gastonia": "37071",
    "Ballantyne": "37119",
}
SOURCES = {
    "atrium.html": "https://atriumhealth.org/for-patients-visitors/open-enrollment/individual-market",
    "caromont.html": "https://caromonthealth.org/patients-visitors/insurance/",
}


def receipt(path, ref):
    raw = path.read_bytes()
    row = json.loads(path.with_suffix(".json").read_bytes())
    m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", row["range"])
    require(m is not None, "Partial content")
    start, end, total = map(int, m.groups())
    require(
        row["status"] == 206
        and start == int(path.stem.partition(".")[2] or 0)
        and end - start + 1 == len(raw) == (8192 if start else 65536)
        and total == int(ref["range"].split("/")[1])
        and row.get("source", row.get("url")) == ref["url"]
        and row["etag"] == ref["etag"]
        and digest(path) == row["sha256"],
        "Source changed",
    )
    return row, raw.decode("utf-8", errors="replace")


def attestations():
    a, c = [
        re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", (LOCAL / f).read_text()))
        for f in SOURCES
    ]
    require(
        "For 2027, the following plans sold on the Individual Health Insurance Marketplace"
        in a
        and "Blue Care Blue Local (with Atrium Health)" in a
        and "Health Insurance Plans 2027" in c,
        "Marketplace drift",
    )
    nc = c.split("Individual and Family Health Insurance Marketplace - NC")[1].split(
        "Individual and Family Health Insurance Marketplace - SC"
    )[0]
    yes, no = nc.split("The following plans do not include CaroMont Health")
    require(
        "Blue Care HMO from BlueCross BlueShield of NC" in yes
        and "Blue Local from BlueCross BlueShield of NC" in no,
        "Check exclusions",
    )
    return {
        "Atrium NC": "2027 individual marketplace lists Blue Local with Atrium and Blue Care",
        "CaroMont NC": "2027 individual marketplace includes Blue Care HMO and excludes Blue Local",
    }


def run():
    files = {
        p.name: digest(p)
        for p in LOCAL.iterdir()
        if p.suffix in (".html", ".txt", ".json", ".headers")
        and p.name != "review.json"
    }
    require(
        hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
        == "0a9fc341ba1e36b045b83599ba949afa6b94903e2f7692f5121d5020dd26a8e0"
        and digest(PLAN)
        == "4457e02efc00630dece9b1d9aa0b5920829188337c17c85f7f3bd3622befdce2",
        "Recheck sources",
    )
    plans = json.loads(PLAN.read_bytes())["plans"]
    sites = {}
    ranges = 0
    counts = Counter()
    for name, county in TARGETS.items():
        ref = json.loads((LOCAL / (name + ".json")).read_bytes())
        head = (LOCAL / (name + ".headers")).read_text()
        require(
            ref["url"] in (LOCAL / ref["index"]).read_text() and ref["etag"] in head,
            "Unlisted file",
        )
        x = {
            "receipt": ref,
            "index": "https://" + ref["index"][:-4] + "/cms-hpt.txt",
            "county_context": county,
            "plan_leads_only": {
                n: [
                    k
                    for k, v in plans.items()
                    if v["network"] == n and county in v["counties"]
                ]
                for n in ("NCN015", "NCN016")
            },
        }
        sites[name] = x
        _, prefix = receipt(LOCAL / (name + ".prefix"), ref)
        if name == "Ballantyne":
            pairs = re.findall(
                '"payer_name": "([^"]+)", "plan_name": "BlueCare"', prefix
            )
            require(set(pairs) == {"BCBSFL"} and len(pairs) == 6, "Check region")
            x["excluded"] = {"BCBSFL BlueCare": len(pairs)}
            x["as_of"] = re.search('"last_updated_on": "([0-9-]+)"', prefix)[1]
            continue
        lines = prefix.splitlines()
        meta = next(csv.reader([lines[1]]))
        x["as_of"] = meta[1]
        x["locations"] = meta[3].split("|")
        x["addresses"] = meta[4].split("|")
        x["npis"] = meta[6].split("|")
        x["payer_plan_samples"] = {}
        for path in [
            LOCAL / (name + ".prefix"),
            *sorted(LOCAL.glob(name + ".*.sample")),
        ]:
            rec, s = receipt(path, ref)
            ranges += path.suffix == ".sample"
            data = (
                s.splitlines()[3:-1]
                if path.suffix == ".prefix"
                else s.splitlines()[1:-1]
            )
            rows = list(csv.DictReader([lines[2], *data]))
            require(
                all(None not in r and r["billing_class"] is not None for r in rows),
                "Incomplete lines",
            )
            labels = Counter(
                (r["payer_name"], r["plan_name"], r["setting"]) for r in rows
            )
            x["payer_plan_samples"][rec["range"]] = {
                "sha256": rec["sha256"],
                "etag": rec["etag"],
                "labels": [[*k, v] for k, v in sorted(labels.items())],
            }
            for r in rows:
                if r["plan_name"] == "Blue Local Individual":
                    require(
                        name == "Wilkes"
                        and r["payer_name"] == "Blue Cross Blue Shield"
                        and r["billing_class"] == "facility"
                        and r["setting"] == "inpatient"
                        and r["count"] == "0"
                        and r["standard_charge|methodology"]
                        == "percent of total billed charges"
                        and r["standard_charge|negotiated_percentage"] == "55.40",
                        "Check terms",
                    )
                    counts[rec["range"]] += 1
    require(ranges == 32 and sum(counts.values()) == 169, "Unexpected sample")
    return {
        "reviewed": "2026-12-25",
        "catalog_sha256": digest(PLAN),
        "pins": files,
        "pages": SOURCES,
        "participation": attestations(),
        "sites": sites,
        "excluded_wilkes_count": counts,
        "prices_added": 0,
        "limitations": "Wilkes Blue Local Individual inpatient facility rows are 55.40% of total charges, zero count, no HIOS or guarantee of 2027 price. BlueCare BCBSFL is out of scope. Only sampled segments reviewed, never infer file-wide absence or site-specific participation from a system page.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
