"""Match professional urgent care visits to registered urgent care organizations."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import duckdb
from national_rates import URGENT, US, billing_groups, save, summarize


def urgent_prices(folder, cache, state, fee_schedule):
    # POS 20 or the CMS all-settings service code. Only use the exact active
    # urgent care organization NPI linked by this network to a unique price.
    return duckdb.execute(
        """
        WITH centers AS (
            SELECT DISTINCT provider_group_id, county, legal || ' · NPI ' || npi AS label,
                   city, postal
            FROM read_parquet(?) p JOIN read_parquet(?) n USING(npi)
            JOIN read_parquet(?) o USING(npi)
            JOIN read_csv(?, columns={'npi':'VARCHAR'},header=false) USING(npi)
            WHERE state=? AND length(legal)>2
        )
        SELECT county,label,city,postal,billing_code || '-UC',round(min(negotiated_rate),2)
        FROM read_parquet(?) r JOIN read_parquet(?) l USING(rate_group_id)
        JOIN centers USING(provider_group_id)
        WHERE billing_code IN ('99203','99213') AND billing_code_type='CPT'
        AND billing_class='professional' AND modifiers='' AND negotiated_type=?
        AND (service_codes='CSTM-00' OR contains(string_split(service_codes,','),'20'))
        AND negotiated_rate BETWEEN 1 AND 10000
        GROUP BY ALL HAVING count(distinct negotiated_rate)=1 ORDER BY 1,5,6,2,3,4
        """,
        [
            str(folder / "providers.parquet"),
            str(cache / "npi.parquet"),
            str(cache / "organizations.parquet"),
            str(cache / "urgent.csv"),
            state,
            str(folder / "rates.parquet"),
            str(folder / "rate_providers.parquet"),
            "fee schedule" if fee_schedule else "negotiated",
        ],
    ).fetchall()


def attach(record, groups, local):
    # Ambetter and Kaiser have separate county builders. Preserve all of
    # their existing indices, including contacts and specialty references.
    for code in URGENT:
        record["prices"].pop(code, None)
        record["related"].pop(code, None)
    groups["related"].pop("Urgent care", None)
    old = [
        i
        for i, row in enumerate(groups["rows"])
        if URGENT.keys() & groups["schedules"][row[3]].keys()
    ]
    if old:
        if old != list(range(old[0], len(groups["rows"]))) or any(
            set(groups["schedules"][groups["rows"][i][3]]) - URGENT.keys() for i in old
        ):
            raise ValueError("Expected appended urgent care rows")
        for i in old:
            groups.get("contacts", {}).pop(str(i), None)
        del groups["rows"][old[0] :]
        del groups["schedules"][1 + max(r[3] for r in groups["rows"]) :]
    if not local:
        return
    extra = billing_groups(local)
    start = len(groups["rows"])
    offset = len(groups["schedules"])
    groups["rows"].extend(
        [name, city, z, i + offset] for name, city, z, i in extra["rows"]
    )
    groups["schedules"].extend(extra["schedules"])
    groups["related"]["Urgent care"] = list(range(start, len(groups["rows"])))
    summary = summarize(local)
    record["prices"].update(summary)
    record["related"].update(summary)


def offices(cache):
    rows = duckdb.execute(
        """
        SELECT county,legal || ' · NPI ' || npi,city,postal,street,phone
        FROM read_parquet(?) n JOIN read_parquet(?) o USING(npi)
        JOIN read_csv(?,columns={'npi':'VARCHAR'},header=false) USING(npi)
        WHERE street<>'' AND phone<>'' AND NOT contains(lower(legal),'do not use')
        QUALIFY count(*) OVER (PARTITION BY npi)=1
    """,
        [
            str(cache / "npi.parquet"),
            str(cache / "organizations.parquet"),
            str(cache / "urgent.csv"),
        ],
    ).fetchall()
    return {
        (county, name, city, z): [street, phone]
        for county, name, city, z, street, phone in rows
    }


def add_contacts(groups, county, lookup):
    for i in groups["related"].get("Urgent care", []):
        name, city, z, _ = groups["rows"][i]
        groups.get("contacts", {}).pop(str(i), None)
        contact = lookup.get((county, name, city, z))
        if contact:
            groups.setdefault("contacts", {})[str(i)] = contact
    if not groups.get("contacts"):
        groups.pop("contacts", None)


def build(cache, site=US):
    lookup = offices(cache)
    base = site / "prices"
    index = json.loads((base / "index.json").read_bytes())
    states = {
        county: path.stem
        for path in (site / "data").glob("??.json")
        for county in json.loads(path.read_bytes())
    }
    for kaiser in (False, True):
        root = base / "kaiser" if kaiser else base
        datasets = defaultdict(list)
        for county in index["kaiser" if kaiser else "counties"]:
            path = root / (county + ".json")
            records = json.loads(path.read_bytes())
            for item in records if kaiser else [records]:
                state = states[county]
                area = item["region"] if kaiser else state
                datasets[state, area].append((county, item))
        for (state, area), counties in sorted(datasets.items()):
            folder = cache / ("kp" if kaiser else "pricing") / area
            day = json.loads((folder / "meta.json").read_bytes())["last_updated_on"]
            by_county = defaultdict(lambda: defaultdict(list))
            for county, name, city, z, code, amount in urgent_prices(
                folder, cache, state, False
            ):
                by_county[county][code].append([name, city, z, amount])
            for county, record in counties:
                if record["date"] != day:
                    raise ValueError(f"Rebuild {area} before adding urgent care")
                local = by_county.get(county, {})
                if not local and not URGENT.keys() & record["prices"].keys():
                    continue
                if record.get("zips"):
                    local = {
                        code: [row for row in rows if row[2] in record["zips"]]
                        for code, rows in local.items()
                    }
                    local = {code: rows for code, rows in local.items() if rows}
                path = root / (county + ".json")
                gp = root / "groups" / path.name
                data = json.loads(gp.read_bytes())
                if kaiser:
                    records = json.loads(path.read_bytes())
                    (record,) = [r for r in records if r["region"] == area]
                    attach(record, data[area], local)
                else:
                    attach(record, data, local)
                    records = record
                add_contacts(data[area] if kaiser else data, county, lookup)
                save(path, records)
                save(gp, data)
            print(state, area, len(by_county), flush=True)
    for county in index["networks"]:
        root = base / "networks"
        for item in json.loads((root / (county + ".json")).read_bytes()):
            if not URGENT.keys() & item["related"].keys():
                continue
            path = root / "groups" / item["schedule"] / (county + ".json")
            data = json.loads(path.read_bytes())
            add_contacts(data, county, lookup)
            save(path, data)
    index["codes"].update(URGENT)
    save(base / "index.json", index)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    build(parser.parse_args().cache)
