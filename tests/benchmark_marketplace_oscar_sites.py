"""Single-pass, offline Medicare DAC and Oscar FL066 site corroboration.

Run with PYTHONPATH=.:src. Aggregate diagnostics only. Keep the original
strict scope, including every peer conflict veto and every supported NPI.
"""

import csv
import io
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

import benchmark_marketplace_fl066_conflicts as conflicts
import duckdb
import ijson

from scripts.marketplace_bcbstx_distance import DAC, DAC_SHA, Hashed, name
from scripts.marketplace_oscar_tx_expand import NETWORKS
from scripts.national_address import street_keys
from scripts.national_verify import require
from scripts.wa_storage import ROOT, reservation

SHARD = ROOT / "raw/parity20" / NETWORKS["FL066"][5]
DIR_SHA = NETWORKS["FL066"][7]
SIZES = {DAC: 908990004, SHARD: 1152279915}


def checked(path, sha, parse):
    require(
        path.resolve() == path
        and path.is_file()
        and path.stat().st_dev == ROOT.stat().st_dev
        and path.stat().st_size == SIZES[path],
        "Unsafe raw input",
    )
    with path.open("rb") as f:
        raw = Hashed(f)
        with io.BufferedReader(raw, 512000) as reader:
            data = parse(reader)
        require(raw.sha.hexdigest() == sha, "Raw input checksum mismatch")
    return data


@dataclass(frozen=True)
class Target:
    plan: str
    county: str
    code: str
    role: str
    npi: str
    organization: str
    city: str
    zip5: str
    day: str
    biller: str


def targets():
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "640MB", "max_temp_directory_size": "0GB"}
    ) as d:
        conflicts.inputs(d)
        audit = conflicts.audit(d)
        rows = d.execute(
            """select plan_id,county,code,role,npi,provider,city,postal,as_of::varchar,ein
            from outcome inner join strict using(plan_id,county,code)
            where local_ok and not sibling_conflict and shard=? order by all""",
            [SHARD.name],
        ).fetchall()
    require(
        len(rows) == audit["counts"]["strict"][0] and 0 < len(rows) <= 2583,
        "Target drift",
    )
    return [Target(*r) for r in rows], audit["strict_projection_sha256"]


def address(line, suite):
    street = " ".join(line.upper().split())
    unit = " ".join(suite.upper().split())
    # Move explicit end-of-street suite tokens, never infer a missing unit.
    if not unit:
        tail = re.fullmatch(r"(.+?)\s+(SUITE|STE)\.?\s+([A-Z0-9-]+)", street)
        if tail:
            street = tail[1]
            unit = "STE " + tail[3]
    unit = re.sub(r"^SUITE\b", "STE", unit)
    return street_keys(street), unit


def dac(stream, rows):
    wanted = {(r.npi, name(r.organization)) for r in rows if name(r.organization)}
    matches = defaultdict(set)
    with io.TextIOWrapper(stream, encoding="utf-8-sig", newline="") as text:
        data = csv.reader(text)
        header = next(data)
        pos = [
            header.index(k)
            for k in (
                "NPI",
                "Facility Name",
                "pri_spec",
                "org_pac_id",
                "adr_ln_1",
                "adr_ln_2",
                "ln_2_sprs",
                "City/Town",
                "State",
                "ZIP Code",
                "adrs_id",
            )
        ]
        require(pos[0] == 0, "DAC schema")
        npis = {k[0] for k in wanted}
        for row in data:
            if not row or row[0] not in npis:
                continue
            npi, org, spec, pac, line, unit, hidden, city, state, postal, site = (
                row[i].strip().upper() for i in pos
            )
            key = npi, name(org)
            if key in wanted:
                matches[key].add(
                    (spec, pac, line, unit, hidden, city, state, postal[:5], site)
                )
    found = {}
    for r in rows:
        group = matches.get((r.npi, name(r.organization)), set())
        if len(group) != 1:
            continue
        ((spec, pac, line, unit, hidden, city, state, z, site),) = group
        if (
            pac
            and site
            and spec
            and line[:1].isdigit()
            and state == "FL"
            and hidden in ("", "N")
            and name(city) == name(r.city)
            and z == r.zip5
        ):
            found[r] = (spec, address(line, unit))
    return found


def roster(stream, sites):
    targets = {(r.npi, r.plan) for r in sites}
    npis = {r.npi for r in sites}
    observed = defaultdict(set)
    for item in ijson.items(stream, "item"):
        npi = item["npi"]
        if npi not in npis:
            continue
        specialty = tuple(sorted(item.get("specialty") or []))
        for plan in item["plans"]:
            key = npi, plan["plan_id"]
            if (
                key not in targets
                or 2027 not in plan["years"]
                or plan["plan_id_type"] != "HIOS-PLAN-ID"
            ):
                continue
            for a in item["addresses"]:
                observed[key].add(
                    (
                        item["type"],
                        plan["network_tier"],
                        item.get("accepting"),
                        item["last_updated_on"],
                        specialty,
                        a["state"],
                        a["zip"][:5],
                        name(a["city"]),
                        address(a["address"], a.get("address_2") or ""),
                    )
                )
    result = {}
    for r, (spec, (street, suite)) in sites.items():
        group = observed[r.npi, r.plan]
        hits = [
            record
            for record in group
            if record[0] == "INDIVIDUAL"
            and record[1] == "PREFERRED"
            and record[3] == r.day
            and record[5:8] == ("FL", r.zip5, name(r.city))
            and set(record[8][0]) & set(street)
            and record[8][1] == suite
        ]
        if len(hits) == 1:
            result[r] = (len(group), hits[0][2], hits[0][4], spec)
    return result


def stats(rows):
    return {
        "links": len(rows),
        "clinicians": len({r.npi for r in rows}),
        "billing_entities": len({r.biller for r in rows}),
        "plan_county_codes": len({(r.plan, r.county, r.code) for r in rows}),
        "listings": len({(r.plan, r.county) for r in rows}),
    }


def check():
    with reservation(0):
        rows, pin = targets()
        sites = checked(DAC, DAC_SHA, lambda f: dac(f, rows))
        result = {
            "source": pin,
            "verified_gains": 0,
            "original": stats(rows),
            "dac": stats(sites),
            "directory_read": bool(sites),
            "limits": "Exact name, location and preferred participation only. No price, service capability, office setting, or county claims. Historical product terms require independent raw validation.",
        }
        if sites:
            matched = checked(SHARD, DIR_SHA, lambda f: roster(f, sites))
            unique = [
                r
                for r in matched
                if matched[r][0] == 1 and matched[r][1] == "accepting"
            ]
            result.update(
                street=stats(matched),
                unique_accepting=stats(unique),
                role_and_specialty_counts=Counter(
                    " | ".join((r.role, matched[r][3], ",".join(matched[r][2])))
                    for r in unique
                ),
            )
            # Conservative role proof requires the same specialty in both
            # sources, supported by the existing registry role filter.
            aliases = {
                "FAMILY PRACTITIONER": "FAMILY PRACTICE",
                "GENERAL PRACTITIONER": "GENERAL PRACTICE",
                "PEDIATRICIAN": "PEDIATRIC MEDICINE",
                "PHYSICAL THERAPIST": "PHYSICAL THERAPY",
                "OPHTHALMOLOGIST": "OPHTHALMOLOGY",
                "OPTOMETRIST": "OPTOMETRY",
                "DERMATOLOGIST": "DERMATOLOGY",
                "GASTROENTEROLOGIST": "GASTROENTEROLOGY",
                "ORTHOPEDIC SURGEON": "ORTHOPEDIC SURGERY",
                "CHIROPRACTOR": "CHIROPRACTIC",
            }
            confirmed = {
                r
                for r in unique
                if any(
                    aliases.get(s.upper(), s.upper()) == matched[r][3]
                    for s in matched[r][2]
                )
            }
            failures = {(r.plan, r.county, r.code) for r in rows if r not in confirmed}
            full = [r for r in rows if (r.plan, r.county, r.code) not in failures]
            result.update(
                same_specialty=stats(confirmed),
                all_witnesses=stats(full),
                by_county=Counter(r.county for r in full),
                by_code=Counter(r.code for r in full),
            )
        return result


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
