"""Read only pinned networks and retain office term references, never tax numbers."""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from tempfile import mkdtemp

import ijson

from scripts.discovery_rates import digest, require
from scripts.wa_storage import ROOT, data_directory, reservation

SOURCES = {
    "IDCN": (
        "e350788206e86af578ddde7e03b466becf19593fae0d6eac1caac4c35fd88cb5",
        "Idaho Individual Connect Network",
        5894,
    ),
    "IPPO": (
        "64805571c50a3ce9097f19a20bbda796dba242a77201c512970933481a71b304",
        "Idaho PPO Network",
        7400,
    ),
    "MVP": (
        "b0922dbc523012d41fa8f31351d22853d20d206037ec17a0191dd584a99d6c20",
        None,
        5427,
    ),
}
OFFICE = {
    "99202",
    "99203",
    "99204",
    "99205",
    "99211",
    "99212",
    "99213",
    "99214",
    "99215",
    "99385",
    "99386",
    "99395",
    "99396",
    "99397",
    "90791",
    "90832",
    "90834",
    "90837",
    "90847",
    "97110",
    "97112",
    "97140",
    "97530",
    "97161",
    "98940",
    "98941",
    "98942",
    "11102",
    "17000",
    "17110",
    "92004",
    "92014",
    "93000",
    "93306",
    "81002",
    "85025",
    "80053",
    "80061",
    "83036",
    "84443",
    "36415",
    "90471",
    "20610",
    "96372",
}


def header(path, label):
    _, network, n = SOURCES[label]
    with gzip.open(path, "rb") as f:
        prefix = f.read(4700000)
    pos = prefix.index(b'"in_network":')
    obj = json.loads(prefix[:pos].rstrip().removesuffix(b",") + b"}")
    refs = obj.pop("provider_references")
    target = (
        ("MVP Health Care, Inc", "2026-12-01", "1.3.1")
        if label == "MVP"
        else ("Cambia Health Solutions", "2026-11-11", "2.0.0")
    )
    require(
        (obj["reporting_entity_name"], obj["last_updated_on"], obj["version"])
        == target,
        "Header",
    )
    ids = {x["provider_group_id"]: x for x in refs}
    require(len(ids) == len(refs) == n, "Group count")
    if network:
        require(all(x["network_name"] == [network] for x in refs), "Shared network")
    return obj, ids


def term(p, legacy):
    if p.get("billing_class") != "professional" or "11" not in p.get(
        "service_code", []
    ):
        return False
    if legacy:
        if p.get("setting") is not None:
            return False
    elif p.get("setting") not in ("both", "outpatient"):
        return False
    if p.get("billing_code_modifier") or p.get("additional_information"):
        return False
    if p["negotiated_type"] not in ("negotiated", "fee schedule"):
        return False
    v = p["negotiated_rate"] * 100
    return v > 0 and v == int(v)


def scan(label):
    sha, network, n = SOURCES[label]
    path = ROOT / "archive/blobs" / sha[:2] / (sha + ".gz")
    require(digest(path) == sha, "Disclosure hash")
    obj, refs = header(path, label)
    out = []
    totals = Counter()
    exclusions = Counter()
    with gzip.open(path, "rb") as f:
        for idx, item in enumerate(ijson.items(f, "in_network.item"), 1):
            if item["billing_code_type"] != "CPT" or item["billing_code"] not in OFFICE:
                continue
            code = item["billing_code"]
            totals[code] += 1
            if (
                item["negotiation_arrangement"] != "ffs"
                or item.get("bundled_codes")
                or item.get("covered_services")
            ):
                exclusions["non-FFS or bundle"] += 1
                continue
            for ridx, r in enumerate(item["negotiated_rates"]):
                for pidx, p in enumerate(r["negotiated_prices"]):
                    if not term(p, label == "MVP"):
                        exclusions["other scope or term"] += 1
                        continue
                    gids = sorted(set(r["provider_references"]))
                    require(
                        all(g in refs for g in gids), "Unexpected provider reference"
                    )
                    out.append(
                        {
                            "item_number": idx,
                            "rate_offset": ridx,
                            "price_offset": pidx,
                            "code": code,
                            "setting": p.get("setting"),
                            "places": p["service_code"],
                            "basis": p["negotiated_type"],
                            "expires": p["expiration_date"],
                            "cents": int(p["negotiated_rate"] * 100),
                            "refs": gids,
                        }
                    )
    require(idx == (20943 if label == "MVP" else 23205), "Scope drift")
    return {
        "source_sha256": sha,
        "header": obj,
        "groups": n,
        "network": network,
        "items": idx,
        "counts": totals,
        "exclusions": exclusions,
        "terms": out,
    }


def save(labels):
    dest = None
    for label in labels:
        result = scan(label)
        body = json.dumps(result, separators=(",", ":")).encode()
        require(len(body) < 30_000_000, "Review size")
        with reservation(len(body) + 200000) as root:
            base = data_directory(root / "reports/national-coordination/discovery")
            if dest is None:
                dest = Path(mkdtemp(prefix="office-terms-", dir=base))
            path = data_directory(dest) / (label + ".json")
            with path.open("xb") as f:
                f.write(body)
        print(
            path,
            digest(path),
            len(body),
            len(result["terms"]),
            Counter(t["expires"] for t in result["terms"]).most_common(10),
            flush=True,
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("labels", choices=list(SOURCES), nargs="+")
    save(cli.parse_args().labels)
