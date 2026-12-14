"""Monthly review of unresolved public indexes. Never publish candidate prices."""

import argparse
import gzip
import json
from datetime import date
from pathlib import Path

import httpx
import ijson
from national_rates import US

from benefitpredict.warehouse import download_mrf

MMO = "https://mrf.healthsparq.com/mmo-egress.nophi.kyruushsq.com/prd/mrf/MMO_I/MMO/latest_metadata.json"
PENDING = {
    "80627OH": MMO,
    "46944AL": "https://d3oz7y1cwsecds.cloudfront.net/member-prod/bcbsal",
    "18558KS": "https://mrf.secure.bcbsks.com/api/filedownloadhttptrigger?name=table-of-contents&ext=json",
    "26065SC": "https://d2vbl1kcu4hfid.cloudfront.net/bcbssc_index.json",
}


def entries(path, healthsparq):
    with path.open("rb") as fh:
        compressed = fh.read(2) == b"\x1f\x8b"
    with gzip.open(path) if compressed else path.open("rb") as stream:
        if healthsparq:
            for row in ijson.items(stream, "files.item"):
                if (
                    row["fileSchema"] == "IN_NETWORK_RATES"
                    and row["reportingEntityName"] == "Medical Mutual Of Ohio"
                ):
                    for p in row["reportingPlans"]:
                        if (
                            p["planMarketType"] == "individual"
                            and p["planIdType"].lower() == "hios"
                        ):
                            yield p["planId"], row["lastUpdatedOn"]
        else:
            for row in ijson.items(stream, "reporting_structure.item"):
                if not any(f.get("location") for f in row.get("in_network_files", [])):
                    continue
                for p in row["reporting_plans"]:
                    if (
                        p["plan_market_type"] == "individual"
                        and p["plan_id_type"].lower() == "hios"
                    ):
                        yield p["plan_id"], None


def compare(rows, catalog):
    ids, exact, products, dates = set(), set(), set(), set()
    for pid, day in rows:
        if day:
            dates.add(day)
        ids.add(pid)
        if pid in catalog:
            exact.add(pid)
        elif len(pid) == 10 and any(plan.startswith(pid) for plan in catalog):
            products.add(pid)
    status = (
        "Review matching IDs and network labels"
        if exact or products
        else "No matching plan or product ID"
        if ids
        else "Review index format or missing individual files"
    )
    return {
        "status": status,
        "catalogPlans": len(catalog),
        "individualIdsWithFiles": len(ids),
        "exact": sorted(exact),
        "productOnly": sorted(products),
        "fileDates": sorted(dates),
    }


def review(cache, download, site=US):
    folder = cache / "rate-review"
    folder.mkdir(parents=True, exist_ok=True)
    report = {}
    for prefix, url in PENDING.items():
        state = prefix[5:7]
        catalog = {
            p["id"]
            for path in (site / "data" / state).glob("*.json")
            for p in json.loads(path.read_bytes())["plans"]
            if p["id"].startswith(prefix)
        }
        if not catalog:
            report[prefix] = {
                "url": url,
                "status": "No current catalog plans for this issuer prefix",
            }
            continue
        path = folder / prefix
        try:
            if download:
                download_mrf(url, path, force=True)
            result = compare(entries(path, url == MMO), catalog)
        except FileNotFoundError:
            result = {"status": "No cached file available for this check"}
        except httpx.HTTPStatusError as error:
            result = {
                "status": f"Index download returned HTTP {error.response.status_code}"
            }
        except httpx.HTTPError as error:
            result = {"status": "Index download failed · " + type(error).__name__}
        except (
            ijson.JSONError,
            KeyError,
            gzip.BadGzipFile,
            EOFError,
            TypeError,
        ) as error:
            result = {"status": "Review changed index format · " + type(error).__name__}
        report[prefix] = {"url": url, "catalogPlans": len(catalog), **result}
        print(prefix, result["status"], flush=True)
    output = folder / "report.json"
    output.write_text(
        json.dumps({"checked": date.today().isoformat(), "indexes": report}, indent=2)
        + "\n"
    )
    print("Review candidate networks in", output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    review(args.cache, args.download)
