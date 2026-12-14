"""Extract Moda's standard individual-market schedules and county group prices."""

import argparse
import gzip
import json
import re
import shutil
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import national_contacts
from national_kaiser import prices
from national_rates import (
    CODES,
    URGENT,
    US,
    billing_groups,
    catalog_matches,
    save,
    summarize,
)
from national_specialties import annotate, specialty_key
from national_urgent import urgent_prices

from benefitpredict.warehouse import download_mrf, run_rust_ingest

PAGE = "https://www.modahealth.com/privacy-center/machine-readable-files"
BASE = "https://mrf.modahealth.com/mrf/Moda/"
MARKETS = {"Affinity": {"OR"}, "ModaSelect": {"AK", "ID"}}


def schedules(index, states):
    if index["reporting_entity_name"] != "Moda Health Plan, Inc":
        raise ValueError("Unexpected reporting entity")
    urls = defaultdict(set)
    for entry in index["reporting_structure"]:
        ids = set()
        for plan in entry["reporting_plans"]:
            pid = plan["plan_id"]
            if (
                plan["plan_market_type"] == "individual"
                and plan["plan_id_type"] == "hios"
                and re.fullmatch(r"\d{5}[A-Z]{2}\d{7}", pid)
                and pid[5:7] in states
                and not re.search(r"AI/AN|\bOOA\b", plan["plan_name"], re.IGNORECASE)
            ):
                ids.add(pid)
        if not ids:
            continue
        # Rental networks and out-of-area variants are separate contracts.
        (url,) = [
            f["location"]
            for f in entry["in_network_files"]
            if re.fullmatch(
                re.escape(BASE + "InNetwork/" + index["last_updated_on"])
                + r"_moda_[A-Za-z0-9]+_in-network-rates\.json\.gz",
                f["location"],
            )
        ]
        urls[url].update(ids)
    result = {}
    for state in sorted(states):
        (url,) = [
            url for url, ids in urls.items() if any(pid[5:7] == state for pid in ids)
        ]
        result[state] = (url, {pid for pid in urls[url] if pid[5:7] == state})
    return result


def linked_providers(refs, header, folder):
    # Only expand groups actually linked to a retained code. These files repeat
    # the same provider lists across hundreds of thousands of unrelated rates.
    ids = {
        i
        for (i,) in duckdb.execute(
            "SELECT DISTINCT provider_group_id FROM read_parquet(?)",
            [str(folder / "rate_providers.parquet")],
        ).fetchall()
    }
    if not ids:
        raise ValueError("No Moda rate links")
    path = folder / "linked.json"
    with path.open("wb") as out:
        out.write(header + b',"provider_references":[')
        first = True
        for line in refs:
            match = re.match(rb'\{"provider_group_id":(\d+),', line)
            if not match:
                raise ValueError("Unexpected provider format")
            key = int(match[1])
            if key in ids:
                if not first:
                    out.write(b",")
                out.write(line.rstrip(b",\r\n"))
                first = False
                ids.remove(key)
        out.write(b"]}")
    if ids:
        raise ValueError(f"Missing {len(ids)} provider references")
    stats = run_rust_ingest(path, folder / "linked")
    if not stats["provider_rows"]:
        raise ValueError("Missing Moda providers")
    (folder / "linked/providers.parquet").replace(folder / "providers.parquet")
    return stats["provider_rows"]


def ingest(path, folder):
    with gzip.open(path) as src, (folder / "refs").open("w+b") as refs:
        header = src.readline()
        if src.readline().strip() != b',"provider_references":[':
            raise ValueError("Expected Moda provider references")
        with (folder / "items.json").open("wb") as out:
            out.write(header)
            for line in src:
                if line.startswith(b'{"provider_group_id":'):
                    refs.write(line)
                else:
                    if not line.startswith(b"]"):
                        raise ValueError("Unexpected provider boundary")
                    out.write(line[1:])
                    shutil.copyfileobj(src, out, 1 << 20)
                    break
        stats = run_rust_ingest(folder / "items.json", folder, codes=list(CODES))
        refs.seek(0)
        stats["provider_rows"] = linked_providers(refs, header, folder)
        return stats


def linked_clinicians(db, folder, cache, roster):
    # The upstream placeholder is not a billing name. Only name individual
    # providers when the billing identifier is their own registered NPI.
    db.execute(
        """COPY (
        SELECT DISTINCT p.provider_group_id,p.npi,
            coalesce(o.legal,c.display || ' · NPI ' || p.npi) AS business_name
        FROM read_parquet(?) p
        SEMI JOIN read_parquet(?) l USING(provider_group_id)
        LEFT JOIN read_parquet(?) o USING(npi)
        LEFT JOIN read_parquet(?) c ON c.npi=p.npi AND p.tin=p.npi
        WHERE length(o.legal)>2 OR c.display IS NOT NULL
    ) TO ? (FORMAT PARQUET)""",
        [
            str(folder / "providers.parquet"),
            str(folder / "rate_providers.parquet"),
            str(cache / "organizations.parquet"),
            str(cache / roster),
            str(folder / "names.parquet"),
        ],
    )
    (folder / "names.parquet").replace(folder / "providers.parquet")


def linked_organizations(part, cache, *, retain_groups=False):
    # Avoid joining unreferenced national rosters to the NPI registry.
    # Some carriers publish the billing entity name against the clinician
    # NPIs in that practice. Preserve it only for those reviewed feeds.
    name = "o.legal"
    if retain_groups:
        name = "CASE WHEN length(trim(p.business_name)) > 2 THEN p.business_name ELSE o.legal END"
    duckdb.execute(
        f"""COPY (SELECT DISTINCT p.* REPLACE({name} AS business_name) FROM read_parquet(?) p
    SEMI JOIN read_parquet(?) r USING(provider_group_id)
    LEFT JOIN read_parquet(?) o USING(npi) WHERE length({name})>2) TO ? (FORMAT PARQUET)""",
        [
            str(part / "providers.parquet"),
            str(part / "rate_providers.parquet"),
            str(cache / "organizations.parquet"),
            str(part / "linked.parquet"),
        ],
    )
    (part / "linked.parquet").replace(part / "providers.parquet")


def resolve_billing_names(folder, cache):
    # One NPI may represent several named sites. Use the registry organization
    # at its registered ZIP, or a single billing name for a clinician NPI.
    path = folder / "providers.parquet"
    target = folder / "resolved.parquet"
    duckdb.execute(
        """
        COPY (WITH named AS (
          SELECT npi, min(trim(business_name)) AS label FROM read_parquet(?)
          GROUP BY npi HAVING count(distinct upper(trim(business_name)))=1
        )
        SELECT DISTINCT p.provider_group_id,p.npi,coalesce(o.legal,b.label) AS business_name
        FROM read_parquet(?) p LEFT JOIN read_parquet(?) o USING(npi)
        LEFT JOIN named b USING(npi)
        WHERE length(trim(coalesce(o.legal,b.label)))>2
          AND regexp_matches(coalesce(o.legal,b.label),'[A-Za-z]')
        ) TO ? (FORMAT PARQUET)
    """,
        [str(path), str(path), str(cache / "organizations.parquet"), str(target)],
    )
    target.replace(path)


def records(
    folder,
    cache,
    state,
    ids,
    site,
    *,
    supplement=False,
    product=False,
    required_network=None,
    required_name=None,
    specialist_af=False,
    derived=False,
    universal=False,
    fee_schedule=False,
    unspecified_place=False,
    unique_only=False,
    unique_clinicians=False,
    fee_fallback=False,
    urgent=False,
):
    local = defaultdict(lambda: defaultdict(list))
    for county, name, city, z, code, amount in prices(
        folder,
        cache / "npi.parquet",
        state,
        specialist_af=specialist_af,
        derived=derived,
        universal=universal,
        fee_schedule=fee_schedule,
        unspecified_place=unspecified_place,
        unique_only=unique_only,
        unique_clinicians=unique_clinicians,
    ):
        local[county][code].append([name, city, z, amount])
    lookup = defaultdict(lambda: defaultdict(set))
    for county, name, city, z, specialty in duckdb.execute(
        """
        SELECT DISTINCT county,business_name,city,postal,specialty FROM read_parquet(?)
        JOIN read_parquet(?) n USING(npi) JOIN read_parquet(?) s USING(npi)
        WHERE state=? AND length(business_name)>2
    """,
        [
            str(folder / "providers.parquet"),
            str(cache / "npi.parquet"),
            str(cache / "specialties-v2.parquet"),
            state,
        ],
    ).fetchall():
        lookup[county][name, city, z].add(specialty)
    fee_codes = defaultdict(set)
    if fee_fallback:
        # One provenance per county and code. Screen specialty matches before
        # deciding a negotiated rate exists. Never pool both sets in a median.
        if fee_schedule or derived or not unique_only:
            raise ValueError("Fee fallback requires unique negotiated amounts")
        for county, by_code in local.items():
            for code in list(by_code):
                label = specialty_key(CODES[code])
                by_code[code] = [
                    row
                    for row in by_code[code]
                    if label in lookup[county].get(tuple(row[:3]), ())
                ]
                if not by_code[code]:
                    del by_code[code]
        for county, name, city, z, code, amount in prices(
            folder,
            cache / "npi.parquet",
            state,
            universal=universal,
            fee_schedule=True,
            unique_only=True,
        ):
            if code in local[county] and code not in fee_codes[county]:
                continue
            if specialty_key(CODES[code]) in lookup[county].get((name, city, z), ()):
                fee_codes[county].add(code)
                local[county][code].append([name, city, z, amount])
    display_codes = CODES
    if urgent:
        if derived or unspecified_place:
            raise ValueError("Review urgent care price type")
        display_codes = CODES | URGENT
        # Keep fee schedules separate. Fall back only for a county and
        # visit type with no qualifying negotiated urgent care price.
        for use_fee in [False, True] if fee_fallback else [fee_schedule]:
            for county, name, city, z, code, amount in urgent_prices(
                folder, cache, state, use_fee
            ):
                if fee_fallback and use_fee:
                    if code in local[county] and code not in fee_codes[county]:
                        continue
                    fee_codes[county].add(code)
                local[county][code].append([name, city, z, amount])
                lookup[county][name, city, z].add("Urgent care")
    directory = json.loads((site / "data" / f"{state}.json").read_bytes())
    offices = national_contacts.contacts(cache, folder, directory)
    for county, (_, _, key) in directory.items():
        if not local[county]:
            continue
        if supplement:
            state_dir, key = state + "27", county
        else:
            state_dir = state
        plans = json.loads((site / "data" / state_dir / f"{key}.json").read_bytes())[
            "plans"
        ]
        local_ids = {
            p["id"][:10] if product else p["id"]
            for p in plans
            if (required_network is None or p["network"] == required_network)
            and (required_name is None or p["name"].startswith(required_name))
        }
        matched = sorted(local_ids & ids)
        if not matched:
            continue
        summary = {
            "products" if product else "plans": matched,
            "prices": summarize(local[county]),
        }
        if fee_codes[county]:
            summary["feeCodes"] = sorted(fee_codes[county])
        if required_network:
            summary["requiredNetwork"] = required_network
        if required_name:
            summary["requiredNamePrefix"] = required_name
        groups = billing_groups(local[county])
        annotate(summary, groups, lookup[county], display_codes)
        national_contacts.attach(groups, county, offices, display_codes)
        yield county, summary, groups


def build(cache, download, site=US):
    root = cache / "moda"
    root.mkdir(exist_ok=True, parents=True)
    page = root / "page"
    if download:
        download_mrf(PAGE, page, force=True)
    target = site / "prices/moda"
    with TemporaryDirectory(dir=root) as tmp:
        staging = Path(tmp)
        counties = set()
        for network, states in MARKETS.items():
            url = max(
                re.findall(
                    re.escape(BASE)
                    + r"\d{4}-\d\d-\d\d_moda_"
                    + network
                    + r"_index\.json",
                    page.read_text(),
                )
            )
            path = root / url.split("/")[-1]
            if download:
                download_mrf(url, path)
            index = json.loads(path.read_bytes())
            for state, (source, ids) in schedules(index, states).items():
                raw = root / source.split("/")[-1]
                if download:
                    download_mrf(source, raw)
                with TemporaryDirectory(dir=root) as work:
                    folder = Path(work)
                    stats = ingest(raw, folder)
                    if (
                        stats["reporting_entity_name"] != index["reporting_entity_name"]
                        or stats["last_updated_on"] != index["last_updated_on"]
                    ):
                        raise ValueError(source)
                    count = 0
                    for county, summary, groups in records(
                        folder, cache, state, ids, site
                    ):
                        summary.update(
                            date=stats["last_updated_on"],
                            source=source,
                            index=url,
                            network=network,
                        )
                        save(staging / f"{county}.json", summary)
                        save(staging / "groups" / f"{county}.json", groups)
                        counties.add(county)
                        count += 1
                    print(state, count, flush=True)
                    if not count:
                        raise ValueError(f"No Moda prices for {state}")
        catalog_path = site / "prices/index.json"
        catalog = json.loads(catalog_path.read_bytes())
        if not catalog_matches(catalog["codes"]):
            raise ValueError("Rebuild rate catalog first")
        for folder in [target, target / "groups"]:
            rel = folder.relative_to(target)
            folder.mkdir(exist_ok=True, parents=True)
            for county in counties:
                name = f"{county}.json"
                shutil.copyfile(staging / rel / name, folder / name)
            for old in folder.glob("?????.json"):
                if old.stem not in counties:
                    old.unlink()
        catalog["moda"] = sorted(counties)
        save(catalog_path, catalog)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    build(args.cache, args.download)
