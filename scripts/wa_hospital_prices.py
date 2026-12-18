"""Publish Washington hospital disclosure examples outside King County."""

import argparse
import csv
import hashlib
import io
import json
import tempfile
import zipfile
from collections import defaultdict
from contextlib import ExitStack
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import ijson

from benefitpredict.regions.wa.state_filings import COUNTIES

if __package__:
    from . import hospital_prices as hpt
else:
    import hospital_prices as hpt

from benefitpredict.regions.wa import wa_data_root

ROOT = wa_data_root()
FILES = Path(__file__).with_name("wa_charge_files.csv")
HOSTS = {
    "providence": "pricetransparency.providence.org",
    "peacehealth": "apim.services.craneware.com",
}


def peacehealth(path, site, wanted):
    # These CMS wide CSV files contain no verified Exchange crosswalk. Limit to
    # cash and strictly match the code, setting, modifier and billing class.
    values = defaultdict(set)
    with ExitStack() as stack:
        if zipfile.is_zipfile(path):
            archive = stack.enter_context(zipfile.ZipFile(path))
            (member,) = archive.infolist()
            if member.file_size > 650_000_000 or not member.filename.endswith(".csv"):
                raise ValueError("Review PeaceHealth archive")
            stream = archive.open(member)
        else:
            stream = path.open("rb")
        reader = csv.reader(
            stack.enter_context(
                io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
            )
        )
        header = next(reader)
        meta = dict(zip(header, next(reader), strict=True))
        if (
            meta["version"] != "3.0.0"
            or meta["license_number|WA"] != site["license"]
            or meta["hospital_address"] != site["addresses"]
        ):
            raise ValueError(f"Review PeaceHealth license or address for {site['key']}")
        fields = next(reader)
        if (
            fields[:13]
            != [
                "description",
                "code|1",
                "code|1|type",
                "code|2",
                "code|2|type",
                "code|3",
                "code|3|type",
                "modifiers",
                "setting",
                "drug_unit_of_measurement",
                "drug_type_of_measurement",
                "standard_charge|gross",
                "standard_charge|discounted_cash",
            ]
            or fields[-1] != "billing_class"
            or any(k.startswith("code|") for k in fields[13:])
        ):
            raise ValueError("Review PeaceHealth CSV columns")
        for row in reader:
            if len(row) != len(fields):
                raise ValueError("Review ragged charge record")
            if (
                row[-1] != "facility"
                or row[7]
                or row[8] not in ("outpatient", "both")
                or not row[12]
            ):
                continue
            codes = [row[i] for i in (1, 3, 5) if row[i + 1] in ("CPT", "HCPCS")]
            if (
                len(codes) == 1
                and codes[0] in wanted
                and (cash := hpt.cents(Decimal(row[12])))
            ):
                values[codes[0], row[8]].add(cash)
    rows = defaultdict(list)
    for (code, setting), amounts in sorted(values.items()):
        rows[code].append(
            {
                "kind": "cash",
                "setting": setting,
                "payer": "",
                "label": "",
                "notes": "",
                "cents": sorted(amounts),
            }
        )
    return {
        "hospital": meta["hospital_name"],
        "sites": meta["location_name"].split("|"),
        "license": site["license"],
        "updated": datetime.strptime(meta["last_updated_on"], "%m/%d/%Y")
        .date()
        .isoformat(),
        "rows": rows,
    }


def validate(site, entry, prior):
    if not entry["sites"] or entry["updated"] < prior.get("updated", ""):
        raise ValueError("Review hospital location or release date")
    for kind in ("cash", "rate"):

        def count(data, kind=kind):
            return sum(
                any(row["kind"] == kind for row in rows)
                for rows in data.get("rows", {}).values()
            )

        minimum = 10 if kind == "cash" or site["exchange"] == "1" else 0
        if count(entry) < max(minimum, count(prior) * 0.9):
            raise ValueError(
                f"Review {kind} coverage for {site['key']} ({count(entry)} codes)"
            )
    if not entry["rows"].get("73721"):
        raise ValueError(f"Review missing MRI disclosure for {site['key']}")


def build(cache, root):
    checked = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    snapshots = {
        name.lower().replace(" ", "-"): {"checked": checked, "hospitals": {}}
        for name in COUNTIES
        if name != "King"
    }
    with (
        FILES.open() as records,
        httpx.Client(timeout=120, follow_redirects=True) as client,
    ):
        for site in csv.DictReader(records):
            county, key, system = site["county"], site["key"], site["system"]
            directory = root / county / "data"
            services = json.loads((directory / "services.json").read_text())["services"]
            wanted = {
                s["codes"][0]
                for s in services
                if s["group"] in hpt.GROUPS and len(s["codes"]) == 1
            }
            index = f"https://www.{system}.org/cms-hpt.txt"
            listing = cache / (system + ".txt")
            if not listing.exists():
                hpt.download(client, index, listing, 1_000_000)
            url = hpt.resolve(
                listing.read_text(encoding="utf-8-sig"),
                site["index_site"],
                HOSTS[system],
            )
            path = cache / key
            limit = 280_000_000
            if not path.exists():
                sha = hpt.download(client, url, path, limit)
            else:
                if path.stat().st_size > limit:
                    raise ValueError("Oversize cached price disclosure")
                with path.open("rb") as f:
                    sha = hashlib.file_digest(f, "sha256").hexdigest()
            if system == "peacehealth":
                entry = peacehealth(path, site, wanted)
            else:
                with path.open("rb") as f:
                    if (
                        "|".join(next(ijson.items(f, "hospital_address")))
                        != site["addresses"]
                    ):
                        raise ValueError(f"Review campuses for {key}")
                entry = hpt.parse(path, site["license"], wanted)
            # The Providence legal entity is shared by multiple hospitals.
            entry["hospital"] = site["index_site"].removesuffix(" - Colby Campus")
            entry.update(index=index, source=url, sha256=sha)
            output = directory / "hospital-prices.json"
            old = json.loads(output.read_text())["hospitals"] if output.exists() else {}
            validate(site, entry, old.get(key, {}))
            snapshots[county]["hospitals"][key] = entry
            print(county, key, entry["updated"], len(entry["rows"]), flush=True)
    for county, snapshot in snapshots.items():
        output = root / county / "data/hospital-prices.json"
        if (
            output.exists()
            and json.loads(output.read_text())["hospitals"].keys()
            - snapshot["hospitals"].keys()
        ):
            raise ValueError(f"Review removed facility in {county}")
    for county, snapshot in snapshots.items():
        output = root / county / "data/hospital-prices.json"
        output.with_suffix(".tmp").write_text(
            json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")) + "\n"
        )
        output.with_suffix(".tmp").replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache",
        type=Path,
        help="One source snapshot only. Start empty for a new refresh.",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        cache = args.cache or Path(tmp)
        cache.mkdir(exist_ok=True, parents=True)
        build(cache, ROOT)
