"""Verify the combined homepage against the two inputs, retaining distinct public prefixes."""

import json
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from scripts.rc_pool import CARE, KINDS, PUBLIC, STAGE, read
from scripts.rc_publish import digest, inventory
from scripts.rc_static import PAYERS, STATES, WEB, check, save


def validate(path):
    parts = read(path)
    county = path.parent.name == "county"
    key = path.name.split(".")[0]
    rel = key + "/all" if county else key
    src = CARE / "US" / (rel + ".json")
    market = json.loads(src.read_bytes()) if src.exists() else {}
    totals = {}
    for kind, regions in parts.items():
        if kind not in KINDS:
            raise ValueError(kind)
        for state, (n, median, m, combined, bins, rows) in regions.items():
            record = (
                market.get("all", {}).get(kind, {})
                if county
                else market.get(kind, {}).get(state, {})
            )
            if m != record.get("count", 0):
                raise ValueError((key, state, kind, m, record.get("count")))
            if (
                not n
                or not rows
                or n != sum(bins.values())
                or not rows[0][0] <= median <= rows[-1][0]
            ):
                raise ValueError((path, kind, state))
            if (
                not min(rows[0][0], record.get("low", median))
                <= combined
                <= max(rows[-1][0], record.get("high", median))
            ):
                raise ValueError("combined median")
            for price, abbr, payer, label, fmt, fips, code, name, city, postal in rows:
                if (
                    abbr not in STATES
                    or not price
                    or not label
                    or not name
                    or not re.fullmatch("[0-9]{5}", fips)
                ):
                    raise ValueError(
                        (key, state, kind, price, abbr, payer, fmt, fips, code)
                    )
                if county and fips != key or not county and key not in (code, "all"):
                    raise ValueError(key)
        if not county and regions["US"][0] != sum(
            v[0] for k, v in regions.items() if k != "US"
        ):
            raise ValueError(key)
        totals[kind] = regions["local" if county else "US"][0]
    return totals


def package():
    check()

    def totals(folder):
        files = sorted((PUBLIC / folder).glob("*.json.gz"))
        result = {k: 0 for k in KINDS}
        with ProcessPoolExecutor(10) as pool:
            for p, counts in zip(
                files, pool.map(validate, files, chunksize=25), strict=True
            ):
                if p.name != "all.json.gz":
                    for k, n in counts.items():
                        result[k] += n
        print(folder, len(files), result, flush=True)
        return result

    volumes = validate(PUBLIC / "rates/all.json.gz")
    for folder in ["county", "rates"]:
        if totals(folder) != {k: volumes.get(k, 0) for k in KINDS}:
            raise ValueError(folder)
    plans = {k: read(WEB / "expanded" / k / "index.json.gz") for k in PAYERS}
    codes = sorted({code for k in plans for code in plans[k][0]})
    if set(codes + ["all"]) != {
        p.name.split(".")[0] for p in (PUBLIC / "rates").glob("*.json.gz")
    }:
        raise ValueError("service inventory")
    counties = sorted(p.name[:5] for p in (PUBLIC / "county").glob("*.json.gz"))
    markets = set(json.loads((CARE / "US/LABELS.json").read_bytes())["codes"])
    pin = json.loads(Path("scripts/care_release.json").read_bytes())
    data = {
        "networks": {k: v[1] for k, v in plans.items()},
        "codes": codes,
        "counties": counties,
        "market": pin["version"],
        "workplace": inventory()[0],
        "counts": volumes,
        "pilot": read(WEB / "index.json.gz")["networks"],
    }
    save(PUBLIC / "index.json.gz", data)
    files = {}
    for p in sorted(PUBLIC.rglob("*.json.gz")):
        rel = p.relative_to(PUBLIC).as_posix()
        if p.resolve() != p or not re.fullmatch(
            r"(?:index|[A-Z]{2}|county/\d{5}|rates/(?:all|[A-Z0-9]{5}|MS-DRG-\d{3}))\.json\.gz",
            rel,
        ):
            raise ValueError(p)
        raw = p.read_bytes()
        files[rel] = [len(raw), digest(raw)]
    report = {
        "workplace": volumes,
        "services": len(markets.union(codes)),
        "counties": len(counties),
        "market": pin["version"],
        "objects": len(files),
        "bytes": sum(v[0] for v in files.values()),
    }
    raw = json.dumps(
        {"summary": report, "files": files}, sort_keys=True, separators=(",", ":")
    ).encode()
    (STAGE / "manifest.json").write_bytes(raw)
    market_areas = {
        p.parent.name
        for p in (CARE / "US").glob("*/all.json")
        if json.loads(p.read_bytes()).get("all")
    }
    if len(market_areas) != pin["stats"]["counties"]:
        raise ValueError("Marketplace county inventory")
    release = {
        "summary": report,
        "digest": digest(raw),
        "combined_counties": len(market_areas.union(counties)),
    }
    print(json.dumps(release, sort_keys=True, indent=2))


if __name__ == "__main__":
    package()
