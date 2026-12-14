"""Attach local provider taxonomy evidence to a group's listed rates."""

import argparse
import csv
import io
import json
import re
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb
import national_contacts
from national_places import RAW, US, save
from national_rates import summarize

from benefitpredict.regions.wa.king.services import WHO

# Share the calculator's broad specialty families. A taxonomy does not
# establish the exact services available at a given practice.
SERVICES = {
    "Outpatient surgery professional fee": "gi",
    "Medical equipment": "cpap",
    "Acupuncture": "acupuncture",
    "Cardiology": "cardio",
    "Echocardiography": "echo",
    "Sleep testing": "sleep",
    "Ultrasound": "ultrasound",
    "Primary care": "primary",
    "Specialist": "specialist",
    "Lab tests": "lab",
    "Imaging": "imaging",
    "X-rays": "imaging",
    "Rehabilitative PT and OT": "pt",
    "Chiropractic care": "chiro",
    "Outpatient mental health": "mental",
}


def nc_clinician(row, states=("NC",)):
    # Restrict names to active people in states with reviewed single-NPI feeds.
    if (
        row[1] != "1"
        or row[31] not in states
        or row[39]
        or not row[5].strip()
        or not row[6].strip()
    ):
        return None
    return [
        row[0],
        " ".join(x.strip() for x in (row[6], row[7], row[5], row[9]) if x.strip()),
    ]


# NUCC general, critical access, rural and women's acute care hospitals.
# Keep pediatric-only facilities out of adult hospital estimates.
ACUTE_HOSPITALS = {"282N00000X", "282NC0060X", "282NR1301X", "282NW0100X"}


def registry(raw, cache):
    clinicians = cache / "nc-clinicians.csv"
    mvp = cache / "mvp-clinicians.csv"
    wellpoint = cache / "wellpoint-clinicians.csv"
    anthem = cache / "anthem-clinicians.csv"
    tmp = cache / "specialties.csv"
    organizations = cache / "organizations.csv"
    with (
        ZipFile(raw / "nppes/nppes.zip") as archive,
        tmp.open("w") as dest,
        clinicians.open("w") as names,
        mvp.open("w") as northeast,
        wellpoint.open("w") as essential,
        anthem.open("w") as pathway,
        organizations.open("w") as offices,
        (cache / "urgent.csv").open("w") as urgent,
        (cache / "asc.csv").open("w") as centers,
        (cache / "hospitals.csv").open("w") as hospitals,
    ):
        put = csv.writer(names).writerow
        put(["npi", "display"])
        east = csv.writer(northeast).writerow
        east(["npi", "display"])
        wp = csv.writer(essential).writerow
        wp(["npi", "display"])
        ant = csv.writer(pathway).writerow
        ant(["npi", "display"])
        contact_writer = csv.writer(offices).writerow
        contact_writer(["npi", "legal", "alias", "street", "phone"])
        (key,) = [
            k
            for k in archive.namelist()
            if re.fullmatch(r"npidata_pfile_\d+-\d+.csv", k)
        ]
        write = csv.writer(dest).writerow
        write(["npi", "specialty"])
        families = {name: WHO[key] for name, key in SERVICES.items()}
        memo = {}
        with archive.open(key) as src:
            reader = csv.reader(io.TextIOWrapper(src, encoding="utf-8-sig"))
            header = next(reader)
            if (
                header[34]
                != "Provider Business Practice Location Address Telephone Number"
                or header[39] != "NPI Deactivation Date"
            ):
                raise ValueError("Review provider registry columns")
            indexes = [
                i
                for i, v in enumerate(header)
                if v.startswith("Healthcare Provider Taxonomy Code_")
            ]
            assert len(indexes) == 15
            for r in reader:
                if person := nc_clinician(r, ("NY", "VT")):
                    east(person)
                if person := nc_clinician(r, ("TX", "MD", "FL")):
                    wp(person)
                if person := nc_clinician(r, ("OH","MO","CT","CO","GA","IN","ME","WI","NY","NH","KY")):
                    ant(person)
                if person := nc_clinician(r):
                    put(person)
                contact = national_contacts.organization(r)
                if contact:
                    contact_writer(contact)
                    if any(r[i] == "261QU0200X" for i in indexes):
                        print(r[0], file=urgent)
                    if any(r[i] == "261QA1903X" for i in indexes):
                        print(r[0], file=centers)
                    elif any(r[i] in ACUTE_HOSPITALS for i in indexes):
                        print(r[0], file=hospitals)
                codes = set()
                for i in indexes:
                    tax = r[i]
                    if not tax:
                        continue
                    if tax not in memo:
                        memo[tax] = [
                            name
                            for name, prefixes in families.items()
                            if tax.startswith(prefixes)
                        ]
                    codes.update(memo[tax])
                for code in sorted(codes):
                    write((r[0], code))
    duckdb.sql(
        f"copy (select * from read_csv('{tmp}',header=true,all_varchar=true)) to '{cache}/specialties-v2.parquet' (format parquet)"
    )
    tmp.unlink()
    duckdb.execute(
        "copy (select * from read_csv(?,header=true,all_varchar=true)) to ? (format parquet)",
        [str(organizations), str(cache / "organizations.parquet")],
    )
    organizations.unlink()
    for roster in (clinicians, mvp, wellpoint, anthem):
        duckdb.execute(
            "copy (select * from read_csv(?,header=true,all_varchar=true)) to ? (format parquet)",
            [str(roster), str(roster.with_suffix(".parquet"))],
        )
        roster.unlink()


def specialty_key(entry):
    # Several diagnostic services share a benefit but use different specialists.
    return entry[2] if len(entry) > 2 else entry[0]


def annotate(file, groups, lookup, code_map):
    # The lookup contains registry categories for NPIs associated with this
    # billing name in this same city and ZIP, never just a nearby name.
    related = defaultdict(list)
    observations = defaultdict(list)
    for i, (name, city, z, schedule) in enumerate(groups["rows"]):
        specialties = lookup.get((name, city, z), ())
        for label in sorted(specialties):
            related[label].append(i)
        for code, amount in groups["schedules"][schedule].items():
            if specialty_key(code_map[code]) in specialties:
                observations[code].append([name, city, z, amount / 100])
    groups["related"] = related
    file["related"] = summarize(observations)


def build(cache):
    root = US / "prices"
    index = json.loads((root / "index.json").read_bytes())
    regions = defaultdict(list)
    for county in index["kaiser"]:
        for record in json.loads((root / "kaiser" / f"{county}.json").read_bytes()):
            regions[record["region"]].append(county)
    states = {
        county: path.stem
        for path in (US / "data").glob("??.json")
        for county in json.loads(path.read_bytes())
    }
    by_state = defaultdict(list)
    for county in index["counties"]:
        by_state[states[county]].append(county)
    con = duckdb.connect()
    con.sql(f"""create temp table registry as select npi,city,postal,county,specialty
       from '{cache}/npi.parquet' join '{cache}/specialties-v2.parquet' using(npi)""")
    for kaiser, regions_by_area in [(False, by_state), (True, regions)]:
        out = root / "kaiser" if kaiser else root
        for area, counties in sorted(regions_by_area.items()):
            folder = cache / ("kp" if kaiser else "pricing") / area
            offices = national_contacts.contacts(cache, folder, counties)
            lookup = defaultdict(lambda: defaultdict(set))
            for county, name, city, z, specialty in con.sql(
                f"""select distinct county,business_name,city,postal,specialty
                from '{folder}/providers.parquet' join registry using(npi)
                where county in (select unnest(?)) and length(business_name)>2""",
                params=[counties],
            ).fetchall():
                lookup[county][name, city, z].add(specialty)
            for county in counties:
                path = out / f"{county}.json"
                group_path = out / "groups" / path.name
                summary = json.loads(path.read_bytes())
                groups = json.loads(group_path.read_bytes())
                if kaiser:
                    (record,) = [r for r in summary if r["region"] == area]
                    annotate(record, groups[area], lookup[county], index["codes"])
                else:
                    annotate(summary, groups, lookup[county], index["codes"])
                national_contacts.attach(
                    groups[area] if kaiser else groups, county, offices, index["codes"]
                )
                save(path, summary)
                save(group_path, groups)
            print(area, len(counties), len(lookup), flush=True)
    con.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--raw", type=Path, default=RAW)
    args = parser.parse_args()
    if not all(
        (args.cache / file).exists()
        for file in [
            "specialties-v2.parquet",
            "organizations.parquet",
            "urgent.csv",
            "asc.csv",
            "hospitals.csv",
            "nc-clinicians.parquet",
            "mvp-clinicians.parquet",
            "wellpoint-clinicians.parquet",
            "anthem-clinicians.parquet",
        ]
    ):
        registry(args.raw, args.cache)

    build(args.cache)
