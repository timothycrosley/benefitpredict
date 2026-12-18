"""Publish selected hospital facility charges separately from plan estimates."""
import argparse
import hashlib
import json
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
import ijson

from benefitpredict.regions.wa import wa_data_root

DATA = wa_data_root() / "king/data"
# Match one reviewed campus per file. Swedish also covers Ballard, Redmond and Mill Creek.
SITES = {
    "swedish": ("https://www.swedish.org/cms-hpt.txt", "Swedish Medical Center - First Hill Campus",
                "pricetransparency.providence.org", "HAC.FS.00000001", 280_000_000),
    "overlake": ("https://www.overlakehospital.org/cms-hpt.txt", "Overlake Hospital Medical Center",
                 "hospitalpricedisclosure.com", "HAC.FS.00000131", 100_000_000),
}
GROUPS = {"imaging", "procedure", "lab"}


def resolve(index, location, host):
    selected = False
    urls = set()
    for line in index.splitlines():
        key, _, value = line.strip().partition(":")
        if key == "location-name":
            selected = value.strip() == location
        elif selected and key == "mrf-url":
            urls.add(value.strip())
    url, = urls
    if urlparse(url).scheme != "https" or urlparse(url).netloc != host:
        raise ValueError(f"Review changed hospital URL for {location}")
    return url


def download(client, url, target, limit):
    digest = hashlib.sha256()
    with client.stream("GET", url) as r, target.open("wb") as out:
        r.raise_for_status()
        if int(r.headers.get("Content-Length", 0)) > limit:
            raise ValueError(f"Review large file from {url}")
        for part in r.iter_bytes(chunk_size=65_536):
            if out.tell() + len(part) > limit:
                raise ValueError(f"Download exceeds byte limit for {url}")
            digest.update(part)
            out.write(part)
    return digest.hexdigest()


def cents(value):
    if not isinstance(value, (Decimal, int)) or isinstance(value, bool) or value <= 0:
        return None
    amount = value * 100
    if int(amount) != amount:
        raise ValueError("Review sub-cent charge")
    return int(amount)


def extract(records, wanted):
    """Single procedure code, single unmodified facility charge. Keep settings distinct."""
    rows = defaultdict(lambda: defaultdict(set))
    for row in records:
        codes = [v["code"] for v in row["code_information"] if v["type"] in {"HCPCS", "CPT"}]
        if len(codes) != 1 or codes[0] not in wanted:
            continue
        code = codes[0]
        for charge in row["standard_charges"]:
            setting = charge["setting"]
            if (setting not in {"outpatient", "both"} or charge.get("billing_class") != "facility"
                    or charge.get("modifier_code")):
                continue
            if cash := cents(charge.get("discounted_cash")):
                rows[code][("cash", setting, "", "", "")].add(cash)
            for payer in charge.get("payers_information", ()):
                if "exchange" not in payer["plan_name"].lower() or payer["methodology"] != "fee schedule":
                    continue
                if price := cents(payer.get("standard_charge_dollar")):
                    rows[code][("rate", setting, payer["payer_name"], payer["plan_name"],
                                payer.get("additional_payer_notes", ""))].add(price)
    return {code: [dict(kind=k, setting=s, payer=p, label=l, notes=n, cents=sorted(prices))
                   for (k, s, p, l, n), prices in sorted(groups.items())]
            for code, groups in sorted(rows.items())}


def parse(path, license_id, wanted):
    def field(key):
        with path.open("rb") as f:
            return next(ijson.items(f, key))
    license_info = field("license_information")
    if (field("version") != "3.0.0" or license_info["state"] != "WA"
            or set(license_info["license_number"].split("|")) != {license_id}):
        raise ValueError("Review the hospital schema and license")
    with path.open("rb") as f:
        rows = extract(ijson.items(f, "standard_charge_information.item"), wanted)
    return dict(hospital=field("hospital_name"), sites=field("location_name"),
                license=license_id, updated=date.fromisoformat(field("last_updated_on")).isoformat(), rows=rows)


def validate(old, new):
    for name in SITES:
        entry = new["hospitals"][name]
        before = old.get("hospitals", {}).get(name, {})
        if entry["updated"] < before.get("updated", "") or not entry["sites"]:
            raise ValueError(f"Review dates and locations for {name}")
        for kind in ("cash", "rate"):
            def count(item):
                return sum(any(r["kind"] == kind for r in group) for group in item.get("rows", {}).values())
            if count(entry) < max(1, count(before) * .9):
                raise ValueError(f"Review {kind} coverage for {name}")
        if not any(r["kind"] == "rate" for r in entry["rows"].get("73721", [])):
            raise ValueError(f"Review missing MRI rates for {name}")


def refresh(out, local=None):
    services = json.loads((DATA / "services.json").read_text())["services"]
    wanted = {s["codes"][0] for s in services if s["group"] in GROUPS and len(s["codes"]) == 1}
    result = dict(checked=datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat(), hospitals={})
    with TemporaryDirectory(dir=out.parent) as tmp, httpx.Client(timeout=90, follow_redirects=True) as client:
        for name, (index, site, host, license_id, limit) in SITES.items():
            path = Path(tmp) / name
            if local:
                path = local / name
                if path.stat().st_size > limit:
                    raise ValueError("Oversized fixture")
                url = resolve((local / (name + ".txt")).read_text(), site, host)
                with path.open("rb") as f:
                    sha = hashlib.file_digest(f, "sha256").hexdigest()
            else:
                directory = path.with_suffix(".txt")
                download(client, index, directory, 1_000_000)
                url = resolve(directory.read_text(encoding="utf-8-sig"), site, host)
                sha = download(client, url, path, limit)
            data = parse(path, license_id, wanted)
            result["hospitals"][name] = dict(data, index=index, source=url, sha256=sha)
            print(name, data["updated"], len(data["rows"]), "service codes")
        validate(json.loads(out.read_text()) if out.exists() else {}, result)
        target = Path(tmp) / "snapshot.json"
        target.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
        target.replace(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DATA / "hospital-prices.json")
    parser.add_argument("--local", type=Path, help="Previously downloaded index (.txt) and raw JSON (no extension) by hospital key")
    args = parser.parse_args()
    refresh(args.out, args.local)
