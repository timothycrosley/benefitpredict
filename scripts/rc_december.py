"""WA-only December 2026 direct carrier supplement to the RateCommons pilot."""

import gzip
import hashlib
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

from scripts.rc_providers import BASE, check

ROOT = BASE.parent / "sync"
PRE = "https://mrf.healthsparq.com/premera-egress.nophi.kyruushsq.com/prd/mrf/PREMERA_I/PREMERA/"
ANT = "https://antm-pt-prod-dataz-nogbd-nophi-us-east1.s3.amazonaws.com/anthem/2026-12-01_anthem_index.json.gz"
UHC = "https://huggingface.co/datasets/ratecommons/raw-manifests/resolve/bbbba01f1b7dac5ec2b150936a947bec5709fed1/entries/2026-12-02/uhc.jsonl.gz"
WA = re.compile(
    r"SEATTLE|SPOKANE|TACOMA|WASHINGTON.STATE.MEDICAL|WENATCHEE|BELLINGHAM|PUGET.SOUND|MICROSOFT|T.MOBILE.USA|WALLA.WALLA|YAKIMA|KIRKLAND.WA|TRI.CITIES.WA|OLYMPIA.WA|BREMERTON|BAINBRIDGE.ISLAND|SNOHOMISH|PIERCE.COUNTY.WA|KITSAP|ISSAQUAH|REDMOND.WA|RICHLAND.WA|WASHOUGAL|WHIDBEY|BOTHELL|KENT.WA|EVERETT.WA|WENATCHEE|WHATCOM|SKAGIT|KING.COUNTY.WA|BELLEVUE.WA|FEDERAL.WAY|RENTON.WA|KENNEWICK|PORT.ANGELES|PUYALLUP|ELLENSBURG|LYNNWOOD|WENATCHEE|WASH(INGTON)?.ST.UNIV|VANCOUVER.WA|WASHINGTON.STATE.UNIVERSITY|COSTCO.WHOLESALE|BOEING.COMPANY|NORDSTROM.INC|STARBUCKS.CORP|EXPEDIA.GROUP|ALASKA.AIRLINES|ZILLOW.GROUP|AMAZON.COM|FRED.HUTCH",
    re.IGNORECASE,
)


def read(path):
    data = path.read_bytes()
    return json.loads(gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data)


def download(url, path, limit=30000000):
    if path.exists():
        return
    tmp = path.with_suffix(path.suffix + ".partial")
    subprocess.run(
        [
            "curl",
            "-fsSL",
            "-C",
            "-",
            "--retry",
            "3",
            "--retry-all-errors",
            "--max-filesize",
            str(limit),
            url,
            "-o",
            tmp,
        ],
        check=True,
    )
    tmp.rename(path)


def index_files():
    check()
    (ROOT / "toc").mkdir(parents=True, exist_ok=True)
    download(UHC, ROOT / "uhc.gz")
    download(PRE + "latest_metadata.json", ROOT / "premera.json")
    items = read(ROOT / "premera.json")["files"]
    groups = {
        p["planId"]
        for r in items
        if re.search("_W000(05|08|19|20)_ffs", r["fileName"])
        for p in r["reportingPlans"]
        if p["planIdType"] == "ein"
    }
    urls = {
        r["fileName"]: PRE + r["filePath"]
        for r in items
        if r["fileSchema"] == "TABLE_OF_CONTENTS"
        and any(p["planId"] in groups for p in r["reportingPlans"])
    }
    with gzip.open(ROOT / "uhc.gz") as f:
        for r in map(json.loads, f):
            if (
                r["kind"] == "toc"
                and WA.search(r["name"])
                and urlsplit(r["url"]).hostname == "transparency-in-coverage.uhc.com"
            ):
                urls[r["name"]] = r["url"]

    def get(pair):
        name, url = pair
        if Path(name).name != name or not name.startswith("2026-12-"):
            raise ValueError(name)
        dest = ROOT / "toc" / name
        try:
            download(url, dest)
            data = read(dest)
            return name, [
                url,
                data["last_updated_on"],
                hashlib.sha256(dest.read_bytes()).hexdigest(),
            ]
        except ValueError, KeyError, subprocess.CalledProcessError, OSError:
            print("Unavailable", name, flush=True)
            return name, None

    with ThreadPoolExecutor(4) as pool:
        results = dict(pool.map(get, urls.items()))
    (ROOT / "toc.json").write_text(json.dumps(results, indent=2))
    print(len(results), sum(bool(v) for v in results.values()))


def direct():
    """Only medically relevant WA Premera fee schedules and exact WA candidate UHC links."""
    with gzip.open(ROOT / "uhc.gz") as stream:
        uhc = {
            e["url"]: e["size"]
            for e in map(json.loads, stream)
            if e["kind"] == "in_network"
        }
    pre = {
        PRE + e["filePath"]
        for e in read(ROOT / "premera.json")["files"]
        if e["fileSchema"] == "IN_NETWORK_RATES"
    }
    for name, entry in read(ROOT / "toc.json").items():
        if not entry:
            continue
        _index, date, digest = entry
        path = ROOT / "toc" / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(name)
        doc = read(path)
        if date != doc["last_updated_on"]:
            raise ValueError(name)
        for record in doc["reporting_structure"]:
            for item in record.get("in_network_files", []):
                url = item["location"]
                filename = urlsplit(url).path.split("/")[-1]
                if (
                    url in uhc
                    and urlsplit(url).hostname == "transparency-in-coverage.uhc.com"
                    and name.endswith(".json")
                    and filename.startswith("2026-12-01_")
                ):
                    yield "uhc", url, uhc[url], record["reporting_plans"], name, date
                elif (
                    url in pre
                    and name.endswith(".json.gz")
                    and re.fullmatch(
                        "2026-12-02_(W000(05|08|18|19|20)|C000(01|55))_ffs_in-network[.]json[.]gz",
                        filename,
                    )
                ):
                    yield "bcbs", url, None, record["reporting_plans"], name, date


def fetch_rates(skip=()):
    import shutil

    check()
    if shutil.disk_usage(ROOT).free < 850_000_000_000:
        raise RuntimeError("Input and scratch reserve")
    (ROOT / "raw").mkdir(exist_ok=True)
    targets = {
        url: size for _, url, size, *_ in direct() if not any(s in url for s in skip)
    }

    def get(url):
        name = url.split("/")[-1]
        path = ROOT / "raw" / name
        download(url, path, 18_000_000_000)
        if targets[url] and path.stat().st_size != targets[url]:
            raise ValueError(name)
        print(name, path.stat().st_size, flush=True)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(get, sorted(targets, key=lambda u: targets[u] or 0)))


BLUE = [
    "2026-12_430_65B0_in-network-rates_" + str(i) + "_of_4.json.gz" for i in range(1, 5)
] + ["2026-12_932_67B0_in-network-rates.json.gz"]
TAGS = {
    "W00008": "Heritage",
    "W00019": "Heritage Prime",
    "W00020": "Heritage Signature and Dental Choice",
}
LABELS = {
    "W00005": "Premera PAR",
    "W00008": "Premera Heritage PPO",
    "W00019": "Premera Heritage Prime",
    "W00020": "Premera Heritage Signature",
    "W00018": "WA ABA",
    "C00001": "Microsoft contracts",
    "C00055": "Microsoft active employees only",
}


def normalize(name):
    check()
    src = ROOT / "raw" / name
    dest = ROOT / "norm" / name
    tag = "BlueCard PPO" if name in BLUE else TAGS.get(name.split("_")[1])
    if not (dest / "meta.json").exists():
        dest.mkdir(exist_ok=True, parents=True)
        args = [
            ROOT / "cargo/release/benefitpredict-ingest",
            "--npi-list",
            ROOT / "wa.txt",
            "-i",
            src,
            "-o",
            dest,
        ]
        if tag:
            args += ["--expected-network", tag, "--filter-network"]
        with (dest / "ingest.log").open("w") as log:
            subprocess.run(args, stderr=log, check=True)
    meta = read(dest / "meta.json")
    if name in BLUE:
        if meta["last_updated_on"] not in ("2026-11-15", "2026-11-10"):
            raise ValueError(name)
    elif meta["last_updated_on"] != name[:10]:
        raise ValueError((name, meta))
    with src.open("rb") as stream:
        meta["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    meta["bytes"] = src.stat().st_size
    meta["tag"] = tag
    (dest / "audit.json").write_text(json.dumps(meta))
    print("Normalized", name, meta["rate_rows"], flush=True)


def normalize_all():
    import time

    todo = {url.split("/")[-1]: size for _, url, size, *_ in direct()}
    todo.update(dict.fromkeys(BLUE))
    failed = []
    with ThreadPoolExecutor(3) as pool:
        jobs = {}
        while todo:
            for name, size in list(todo.items()):
                path = ROOT / "raw" / name
                if not path.exists():
                    continue
                if size and size != path.stat().st_size:
                    raise ValueError(name)
                jobs[name] = pool.submit(normalize, name)
                del todo[name]
            if todo:
                time.sleep(10)
        for name, job in jobs.items():
            if job.exception():
                failed.append((name, str(job.exception())))
    if failed:
        raise ValueError(failed)


def prepare():
    from scripts.rc_providers import REGISTRY, connect

    check()
    with connect() as db:
        db.execute(f"""copy (select distinct npi from '{REGISTRY}' where state='WA')
            to '{ROOT}/wa.txt' (format csv,header false)""")
    subprocess.run(
        [
            "cargo",
            "build",
            "--release",
            "--offline",
            "--locked",
            "--manifest-path",
            "ingest/Cargo.toml",
            "--target-dir",
            ROOT / "cargo",
        ],
        check=True,
    )


if __name__ == "__main__":
    import argparse

    actions = {
        "indexes": index_files,
        "rates": fetch_rates,
        "prepare": prepare,
        "normalize": normalize_all,
    }
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=actions)
    actions[parser.parse_args().action]()
