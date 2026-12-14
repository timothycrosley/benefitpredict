"""Individual-market schedules with an explicit network on each provider reference."""

import argparse
import csv
import io
import json
import os
import re
import shutil
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile

from national_alliant_rates import alliant_rates
from national_anthem_rates import anthem_rates
from national_arkansas_rates import arkansas_rates
from national_avera_rates import avera_rates
from national_bcbsnc_rates import nc_rates
from national_bci_rates import bci_rates
from national_bsca_rates import bsca_rates
from national_christus_rates import christus_rates
from national_excellus_rates import exc_rates
from national_florida_rates import florida_rates
from national_hcsc_rates import hcsc_rates
from national_lablue_rates import lablue_rates
from national_mclaren_rates import mclaren_rates
from national_michigan_rates import michigan_rates
from national_moda import records
from national_northeast_rates import northeast_rates
from national_partner_rates import partner_rates
from national_premera_rates import premera_rates
from national_rates import CODES, URGENT, US, save
from national_sparq_rates import mvp_rates, ne_rates
from national_specialties import specialty_key
from national_tennessee_rates import tennessee_rates
from national_uhc_rates import FACILITY, uhc_rates
from national_upmc_rates import upmc_rates
from national_wellmark_rates import wellmark_rates
from national_wellpoint_rates import wellpoint_rates

from benefitpredict.warehouse import download_mrf, run_rust_ingest

OSCAR = "https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/"
CIGNA = "https://www.cigna.com/static/mrf/latest.json"
CLOUD = "https://d25kgz5rikkq4n.cloudfront.net/cost_transparency/mrf/"
CHLIC = "Cigna Health Life Insurance Company"


def schedules(index, month, oscar):
    expected = "oscar" if oscar else CHLIC
    if index["reporting_entity_name"] != expected or index["last_updated_on"] != month:
        raise ValueError(f"Verify {expected} index entity and month")
    compact = month.replace("-", "")
    result = defaultdict(set)
    seen = {}
    for item in index["reporting_structure"]:
        for plan in item["reporting_plans"]:
            if (
                plan["plan_market_type"] != "individual"
                or plan["plan_id_type"].lower() != "hios"
            ):
                continue
            pid = plan["plan_id"]
            if not re.fullmatch(
                r"\d{5}[A-Z]{2}" + (r"\d{3}" if oscar else r"\d{7}"), pid
            ):
                raise ValueError(pid)
            if oscar:
                prefix = f"{OSCAR}negotiated_rates/{compact}/oscar/{compact}-oscar-"
                pattern = re.escape(prefix) + r"(\d+)-in-network\.json"
            else:
                if plan["issuer_name"] != CHLIC:
                    continue
                prefix = f"{CLOUD}in-network-rates/reporting_month={month[:7]}/{month}_cigna-health-life-insurance-company_"
                pattern = re.escape(prefix) + r"([a-z0-9-]+)_in-network-rates\.json\.gz"
            links = set()
            for entry in item.get("in_network_files", []):
                url = entry["location"]
                match = re.fullmatch(pattern, url.partition("?")[0])
                if match:
                    links.add((url, match[1]))
            if not links:
                continue  # e.g. vision, behavioral subcontractors and allowed amounts
            if len(links) != 1:
                raise ValueError(f"Multiple medical files for {pid}")
            ((url, number),) = links
            name = plan["plan_name"] if oscar else number.replace("-", " ").upper()
            key = (pid, name if oscar and pid[5:7] not in {"NJ", "PA"} else None)
            if seen.setdefault(key, url) != url:
                raise ValueError(f"Ambiguous network for {pid}")
            result[pid[5:7], name, url, number].add(pid)
    if not result:
        raise ValueError(f"No {expected} individual medical files")
    return result


def oscar_labels(cache):
    """Join 2027 network URLs by state, issuer and Oscar network number."""
    labels = {}
    with (
        ZipFile(cache / "network-puf.zip") as federal,
        (cache / "ga/NTWRK.csv").open(encoding="utf-8-sig") as ga,
    ):
        cms = io.TextIOWrapper(federal.open("network-puf.csv"), encoding="utf-8-sig")
        for src in (cms, ga):
            for row in csv.DictReader(src):
                match = re.fullmatch(
                    r"https://www\.hioscar\.com/search/\?networkId=(\d{3})&year=2027",
                    row["NetworkURL"] or "",
                )
                if (
                    not match
                    or row["BusinessYear"] != "2027"
                    or row["MarketCoverage"] != "Individual"
                    or row["DentalOnlyPlan"] != "No"
                ):
                    continue
                key = (row["StateCode"], row["IssuerId"], match[1])
                if labels.setdefault(key, row["NetworkName"]) != row["NetworkName"]:
                    raise ValueError(f"Conflicting Oscar network labels {key}")
    if not labels:
        raise ValueError("Review Oscar network URLs")
    return labels


def market_rates(cache, download, site, month):
    root = cache / "market"
    root.mkdir(parents=True, exist_ok=True)

    def fetch(url, path, refresh=False):
        if download:
            download_mrf(url, path, force=refresh)
        return path

    compact = month.replace("-", "")
    oscar_url = OSCAR + compact + "_oscar_index.json"
    oscar = json.loads(
        fetch(oscar_url, root / (compact + "_oscar_index.json")).read_bytes()
    )
    latest = json.loads(fetch(CIGNA, root / "latest.json", True).read_bytes())
    archive = month + "_cigna-partners-toc-collection.zip"
    (link,) = {
        f["url"]
        for m in latest["mrfs"]
        if m["kind"] == "TOC"
        for f in m["files"]
        if f["file_name"] == archive
        and f["url"].startswith(CLOUD + "table-of-contents-zip/")
    }
    with ZipFile(fetch(link, root / archive)) as z:
        cigna = json.load(
            z.open(month + "_cigna-health-life-insurance-company_index.json")
        )
    labels = oscar_labels(cache)
    for is_oscar, index in [(True, oscar), (False, cigna)]:
        count = 0
        for (state, network, url, number), ids in sorted(
            schedules(index, month, is_oscar).items()
        ):
            # Require a network match where the catalog has a network field.
            # Only allow a product alone in single-network NJ and PA catalogs.
            supplement = (site / "data" / (state + "27")).is_dir()
            directory = site / "data" / (state + "27" if supplement else state)
            roster = [
                p
                for path in directory.glob("*.json")
                for p in json.loads(path.read_bytes())["plans"]
                if (p["id"][:10] if is_oscar else p["id"]) in ids
            ]
            required = None
            if is_oscar and (
                state not in {"NJ", "PA"} or any(p.get("network") for p in roster)
            ):
                (required,) = {
                    labels.get((state, pid[:5], number), network) for pid in ids
                }
            if not any(not required or p.get("network") == required for p in roster):
                print("Unmatched", state, network, flush=True)
                continue
            path = fetch(url, root / Path(urlsplit(url).path).name)
            with TemporaryDirectory(dir=root) as tmp:
                folder = Path(tmp)
                stats = run_rust_ingest(
                    path, folder, codes=list(CODES), expected_network=network
                )
                entity = "Oscar Health" if is_oscar else CHLIC
                if (
                    stats["reporting_entity_name"] != entity
                    or stats["last_updated_on"] != month
                    or not stats["provider_rows"]
                ):
                    raise ValueError(path)
                code = ("OSC" if is_oscar else "CIG") + state + number
                n = 0
                for fips, summary, groups in records(
                    folder,
                    cache,
                    state,
                    ids,
                    site,
                    product=is_oscar,
                    supplement=supplement,
                    required_network=required,
                    universal=True,
                    fee_schedule=not is_oscar,
                    urgent=True,
                ):
                    if not summary["related"]:
                        continue
                    summary.update(
                        schedule=code,
                        date=month,
                        networkName=network,
                        index=oscar_url if is_oscar else CIGNA,
                        carrier="Oscar" if is_oscar else "Cigna · Fee schedule",
                    )
                    if is_oscar:
                        summary["source"] = url
                        if required and required != network:
                            summary["networkDirectory"] = (
                                f"https://www.hioscar.com/search/?networkId={number}&year=2027"
                            )
                    else:
                        summary["feeSchedule"] = True
                    yield fips, summary, groups
                    n += 1
                print(state, network, n, flush=True)
                count += n
        if not count:
            raise ValueError(
                "No matched counties for " + index["reporting_entity_name"]
            )


DISPLAY_CODES = CODES | FACILITY | URGENT


def compact(groups):
    """Store only rows and codes visible to groupRows. Keep summary medians intact."""
    related = defaultdict(list)
    for specialty, indices in groups["related"].items():
        for i in indices:
            related[i].append(specialty)
    rows, schedules, contacts = [], {}, {}
    lookup = defaultdict(list)
    for i, (name, city, postal, idx) in enumerate(groups["rows"]):
        labels = related.get(i)
        if not labels:
            continue
        rates = tuple(
            sorted(
                (c, amount)
                for c, amount in groups["schedules"][idx].items()
                if specialty_key(DISPLAY_CODES[c]) in labels
            )
        )
        if not rates:
            continue
        new = len(rows)
        for label in sorted({specialty_key(DISPLAY_CODES[c]) for c, _ in rates}):
            lookup[label].append(new)
        if contact := groups.get("contacts", {}).get(str(i)):
            contacts[str(new)] = contact
        rows.append([name, city, postal, schedules.setdefault(rates, len(schedules))])
    result = {
        "rows": rows,
        "schedules": [dict(key) for key in schedules],
        "related": lookup,
    }
    if contacts:
        result["contacts"] = contacts
    return result


def build(cache, download, month, site=US, only=None):
    feeds = {
        "avera": (avera_rates, ("AVERA",)),
        "bsca": (bsca_rates, ("BSCA",)),
        "wellmark": (wellmark_rates, ("WMK",)),
        "wellpoint": (wellpoint_rates, ("WPE",)),
        "mclaren": (mclaren_rates, ("MCLMI",)),
        "bci": (bci_rates, ("BCI",)),
        "lablue": (lablue_rates, ("LABLUE",)),
        "christus": (christus_rates, ("CHP",)),
        "excellus": (exc_rates, ("EXC",)),
        "mvp": (mvp_rates, ("MVP",)),
        "ne": (ne_rates, ("BCBSNE",)),
        "uhc": (uhc_rates, ("UHC",)),
        "upmc": (upmc_rates, ("UPMC",)),
        "premera": (premera_rates, ("PREMERAAK",)),
        "arkansas": (arkansas_rates, ("ARBLUE",)),
        "alliant": (alliant_rates, ("ALLIANT",)),
        "anthem": (anthem_rates, ("ANT",)),
        "partners": (partner_rates, ("BCBSRI", "HPART")),
        "northeast": (northeast_rates, ("FIDNY", "HPHC")),
        "market": (market_rates, ("OSC", "CIG")),
        "mi": (michigan_rates, ("BCBSMI",)),
        "tn": (tennessee_rates, ("BCBSTN",)),
        "fl": (florida_rates, ("FLBLUE",)),
        "nc": (nc_rates, ("BCBSNC",)),
        "hcsc": (hcsc_rates, ("HCSC",)),
    }
    if only:
        feeds = {only: feeds[only]}
    prefixes = tuple(p for _, tags in feeds.values() for p in tags)
    target = site / "prices/networks"
    catalog = site / "prices/index.json"
    with TemporaryDirectory(dir=cache) as tmp:
        stage = Path(tmp)
        rows = defaultdict(list)
        for county, summary, groups in (
            row
            for feed, _ in feeds.values()
            for row in feed(cache, download, site, month)
        ):
            path = stage / "groups" / summary["schedule"] / f"{county}.json"
            if path.exists():
                raise ValueError(f"Duplicate schedule {path}")
            save(path, compact(groups))
            rows[county].append(summary)
        # A second --only import may have finished while this one streamed.
        # Lock only the short publish phase and read the latest county files.
        with catalog.open("rb") as stream:
            if os.name == "posix":
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX)
            index = json.load(stream)
            if not CODES.keys() <= index["codes"].keys() <= DISPLAY_CODES.keys():
                raise ValueError("Rebuild rate catalog first")
            for county in index["networks"]:
                previous = json.loads((target / f"{county}.json").read_bytes())
                keep = [
                    row for row in previous if not row["schedule"].startswith(prefixes)
                ]
                if keep:
                    rows[county][:0] = keep
            used = {
                code
                for entries in rows.values()
                for entry in entries
                for code in entry["prices"]
            }
            index["codes"] = CODES | {
                code: info
                for code, info in (FACILITY | URGENT).items()
                if code in used or (code in URGENT and code in index["codes"])
            }
            for county, entries in rows.items():
                save(stage / f"{county}.json", entries)
            shutil.copytree(stage, target, dirs_exist_ok=True)
            for stale in set(index["networks"]) - rows.keys():
                (target / f"{stale}.json").unlink()
            for path in (target / "groups").glob("*/*.json"):
                if (
                    path.parent.name.startswith(prefixes)
                    and not (stage / path.relative_to(target)).exists()
                ):
                    path.unlink()
            index["networks"] = sorted(rows)
            save(catalog, index)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--month", default=date.today().replace(day=1).isoformat())
    parser.add_argument(
        "--only",
        choices=[
            "mi",
            "tn",
            "fl",
            "nc",
            "market",
            "hcsc",
            "northeast",
            "partners",
            "upmc",
            "premera",
            "arkansas",
            "alliant",
            "anthem",
            "bsca",
            "wellmark",
            "wellpoint",
            "mclaren",
            "bci",
            "lablue",
            "christus",
            "excellus",
            "mvp",
            "ne",
            "uhc",
            "avera",
        ],
    )
    args = parser.parse_args()
    build(args.cache, args.download, args.month, only=args.only)
