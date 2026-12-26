"""Cross-check Texas HCSC product routes against 2027 plan and provider files."""

import csv
import hashlib
import json
import re
import sys
import tempfile
from collections import defaultdict
from compression import zstd
from functools import lru_cache
from pathlib import Path

import duckdb

from scripts.national_breadth import STAGE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

BASE = "https://www.bcbstx.com/aca-json/tx/"
RAW = ROOT / "raw/parity20"
MANIFEST = "d326fc2827437f6463ce01f93e14425ddf768daead1cace866d9ff88b4e51701"
IDX = "e3ebe2e31063248f2df32e17b379f43f94fbed4a487bc9f9fcedcd25efaa1516"
PANELS = {
    "BAV": (
        "Blue Advantage",
        "BLUE-ADVANTAGE-HMO",
        "Blue Advantage HMO",
        "df66315f2ff7fbf24509",
        "394f3e05937e4a478c79515e4f112c93514f24ed910d9e3560021de1e93c5092",
    ),
    "BFT": (
        "MyBlueHealth",
        "MYBLUE-HEALTH",
        "MyBlue Health HMO",
        "7c0ad5dc8ae4265f179a",
        "e1241201dc652bb7d7ac2fb6115041689a4f550576a5905c60f64956566a3d62",
    ),
}
ENTITY = "Blue Cross and Blue Shield of Texas"


def routes():
    raw = zstd.open(ROOT / "archive/blobs/e3" / (IDX + ".json.zst"), "rb").read()
    require(hashlib.sha256(raw).hexdigest() == IDX, "Index checksum")
    idx = json.loads(raw)
    require(
        idx["reporting_entity_name"] == ENTITY
        and idx["last_updated_on"] == "2026-11-20",
        "Index month",
    )
    products = defaultdict(set)
    for row in idx["reporting_structure"]:
        for pl in row["reporting_plans"]:
            if (
                pl.get("plan_id") not in ("33602TX046", "33602TX087")
                or pl.get("plan_id_type") != "HIOS"
                or pl.get("plan_market_type") != "individual"
                or pl.get("issuer_name") != ENTITY
            ):
                continue
            for file in row.get("in_network_files", []):
                for panel, (_, _, header, _, _) in PANELS.items():
                    if file["description"] == header + " in-network file":
                        day = "15" if panel == "BAV" else "16"
                        path = (ENTITY + "_" + header).replace(" ", "-")
                        url = f"https://app0004702110a5prdnc685.blob.core.windows.net/output/2026-11-{day}_{path}_in-network-rates.json.gz"
                        require(url == file["location"], "Review URL")
                        products[panel].add(pl["plan_id"])
    require(
        products == {"BAV": {"33602TX046", "33602TX087"}, "BFT": {"33602TX046"}},
        "Product drift",
    )
    return products


def plans(d, records):
    products = routes()
    by_id = defaultdict(list)
    for x in records:
        if (
            x["years"] == [2027]
            and x["plan_id_type"] == "HIOS-PLAN-ID"
            and x["last_updated_on"] == "2026-12-02"
        ):
            by_id[x["plan_id"]].append(x)
    listings = d.execute(
        """select distinct plan_id,name,network_name,network from read_parquet(?) where year=2027 and starts_with(plan_id,'33602TX') and carrier=? and evidence='network-name match'""",
        [str(STAGE / "TX/plans.parquet"), ENTITY],
    ).fetchall()
    require(len(listings) == 551, "Plan count")
    result = {}
    for pid, name, label, network in listings:
        (panel,) = [
            k for k, (l, _, _, n, _) in PANELS.items() if l == label and network == n
        ]
        rows = by_id[pid]
        require(
            pid[:10] in products[panel]
            and rows
            and all(x["network"] == [{"network_tier": PANELS[panel][1]}] for x in rows),
            "Tier conflict " + pid,
        )
        names = sorted({x["marketing_name"] for x in rows})
        require(name.replace("℠", "") in names, "Plan name drift " + pid)
        result[pid] = {
            "panel": panel,
            "network": network,
            "names": names,
            "hold": len(names) != 1,
        }
    return result


@lru_cache(maxsize=32)
def plan_vector(raw, panel):
    rows = json.loads(raw)
    allowed = PANELS[panel][1]
    require(
        all(
            r["plan_id_type"] == "HIOS-PLAN-ID" and r["network_tier"] == allowed
            for r in rows
        ),
        "Mixed tiers",
    )
    return frozenset(r["plan_id"] for r in rows if 2027 in r["years"])


def parse_line(line, panel, kind):
    # Collapse repeated plan arrays only when byte-identical. Reparse every
    # unique array and reject syntax changes to the issuer's line framing.
    start = line.index(b'"plans":[') + 8
    end = line.index(b"]}]", start) + 3
    vector = plan_vector(line[start:end], panel)
    row = json.loads(line[:start] + b"[]" + line[end:])
    require(row["type"] == kind and row["plans"] == [], "Wrong provider type")
    return vector, row


def rows(path, checksum, panel, kind, expected):
    h = hashlib.sha256()
    with path.open("rb") as f:
        line = next(f)
        require(line.strip() == b"[", "Invalid file start")
        h.update(line)
        comma = False
        for line in f:
            h.update(line)
            if comma and line.strip() == b"]":
                require(not f.read(1), "Unexpected suffix")
                break
            if comma:
                require(line.strip() == b",", "Missing separator")
                comma = False
                continue
            ids, r = parse_line(line, panel, kind)
            require(expected <= ids, "Incomplete plan set " + path.name)
            comma = True
            if not (
                "2025-12-25" <= r["last_updated_on"] <= "2026-12-25"
                and re.fullmatch("1[0-9]{9}", r["npi"])
            ):
                continue
            for a in r["addresses"]:
                if a["state"] == "TX":
                    yield (
                        panel,
                        kind,
                        r["npi"],
                        r["last_updated_on"],
                        a["zip"][:5],
                        a["city"].strip().upper(),
                        a["address"],
                        path.name,
                    )
        else:
            raise ValueError("Truncated directory")
    require(h.hexdigest() == checksum, "Directory drift")


def run(manifest):
    require(hashfile(manifest) == MANIFEST, "Manifest drift")
    with manifest.open() as f:
        files = {
            r["source"]: r for r in csv.DictReader(f) if r["source"].startswith(BASE)
        }

    def verified(name):
        item = files[BASE + name]
        p = RAW / item["name"]
        require(hashfile(p) == item["sha256"], "Changed metadata")
        return json.loads(p.read_bytes())

    idx = verified("index_tx.json")
    require(idx["plan_urls"] == [BASE + "plan_tx-1.json"], "Plan URL drift")
    with duckdb.connect(
        config={"threads": 2, "memory_limit": "2GB", "max_temp_directory_size": "0GB"}
    ) as d:
        catalog = plans(d, verified("plan_tx-1.json"))
        print(
            "Plans",
            len(catalog),
            "held",
            sum(x["hold"] for x in catalog.values()),
            flush=True,
        )
        urls = [
            u for u in idx["provider_urls"] if u.startswith(BASE + "medical_provider_")
        ]
        require(len(urls) == len(set(urls)) == 119, "Missing directory shards")
        data = []
        for i, url in enumerate(urls, 1):
            kind, panel = re.fullmatch(
                r"medical_provider_(INDIVIDUAL|GROUP|FACILITY)_TX1_(BAV|BFT)_[0-9]+\.json",
                url.removeprefix(BASE),
            ).groups()
            item = files[url]
            data.extend(
                rows(
                    RAW / item["name"],
                    item["sha256"],
                    panel,
                    kind,
                    {pid for pid, x in catalog.items() if x["panel"] == panel},
                )
            )
            if i % 10 == 0:
                print("Files", i, "addresses", len(data), flush=True)
        with reservation(400_000_000):
            out = Path(
                tempfile.mkdtemp(
                    prefix="bcbstx-",
                    dir=data_directory(ROOT / "reports/national-discovery"),
                )
            )
            print(out, flush=True)
            with tempfile.TemporaryDirectory(dir=out) as tmp:
                path = Path(tmp) / "rows.csv"
                with path.open("w", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(
                        [
                            "panel",
                            "kind",
                            "npi",
                            "as_of",
                            "postal",
                            "city",
                            "address",
                            "shard",
                        ]
                    )
                    w.writerows(data)
                dest = out / "directory.parquet"
                d.execute(
                    """copy (select distinct * from read_csv(?,all_varchar=true) order by panel,kind,npi,city,postal,address,shard,as_of) to ? (compression zstd)""",
                    [str(path), str(dest)],
                )
                print(
                    d.execute(
                        "select panel,kind,count(*),count(distinct npi) from read_parquet(?) group by all",
                        [str(dest)],
                    ).fetchall(),
                    flush=True,
                )
            (out / "evidence.json").write_text(
                json.dumps(
                    {
                        "plans": catalog,
                        "manifest": MANIFEST,
                        "index": IDX,
                        "files": {
                            url: files[url]["sha256"]
                            for url in urls
                            + idx["plan_urls"]
                            + [BASE + "index_tx.json"]
                        },
                        "directory": hashfile(dest),
                    },
                    indent=2,
                )
            )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
