"""UnitedHealthcare individual exchange hospital admission and outpatient facility prices."""

import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import national_contacts
from national_asc import SCOPES
from national_rates import CODES, billing_groups, summarize

from benefitpredict.warehouse import download_mrf, run_rust_ingest

ROOT = "https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/"
SETTINGS = {
    "ASC": ("asc.csv", "Ambulatory surgery center"),
    "HOSP": ("hospitals.csv", "Hospital"),
}
FACILITY = {
    code + "-" + suffix: (
        "Outpatient facility fee",
        CODES[code][1].split(", doctor only")[0]
        + ", "
        + setting.lower()
        + " facility only · "
        + code
        + "-"
        + suffix,
        setting,
    )
    for code in SCOPES
    for suffix, (_, setting) in SETTINGS.items()
}
# Facility claims only. CC and MCC are coding categories for complications
# and comorbidities. A newborn admission is separate from the delivery.
# Published MS-DRG descriptions from the December 2026 UHC individual
# exchange files. New groups require review of the associated plan benefit.
ADMISSIONS = json.loads(Path(__file__).with_name("uhc_admissions.json").read_bytes())
MATERNITY = {
    "0768",
    "0783",
    "0784",
    "0785",
    "0786",
    "0787",
    "0788",
    "0796",
    "0797",
    "0798",
    "0805",
    "0806",
    "0807",
}


def admission_code(code):
    return "MS-DRG-" + code.lstrip("0") + "-HOSP"


INPATIENT = {
    admission_code(code): (
        "Delivery and inpatient maternity care"
        if code in MATERNITY
        else "Inpatient hospital stay",
        label + " · Hospital only · MS-DRG " + code.lstrip("0"),
        "Hospital",
    )
    for code, label in ADMISSIONS.items()
}
FACILITY.update(INPATIENT)
STATES = {
    "GA": "Georgia",
    "MA": "Massachusetts",
    "NY": "New-York",
    "NM": "New-Mexico",
    "AZ": "Arizona",
    "FL": "Florida",
    "IL": "Illinois",
    "KS": "Kansas",
    "LA": "Louisiana",
    "MI": "Michigan",
    "MO": "Missouri",
    "MS": "Mississippi",
    "NC": "North-Carolina",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "SC": "South-Carolina",
    "TN": "Tennessee",
    "TX": "Texas",
    "WI": "Wisconsin",
}


def provider_network(state):
    name = STATES[state] + "-Provider-Network"
    return name if state in {"NY", "MA"} else name.replace("-", " ")


def issuer(state):
    if state in {"KS", "LA", "MO", "TN", "MA"}:
        return "UnitedHealthcare-Insurance-Company"
    if state == "MI":
        return "UnitedHealthcare-Community-Plan-Inc"
    return "UnitedHealthcare-of-" + STATES[state] + "-Inc"


def schedule(index, state, month):
    entity = issuer(state)
    # December's index is stamped January 1. Require exact monthly URLs and
    # check the rate file's own date independently.
    if (
        index["reporting_entity_name"] != entity
        or not 0
        <= (
            date.fromisoformat(index["last_updated_on"]) - date.fromisoformat(month)
        ).days
        <= 31
    ):
        raise ValueError(entity)
    name = STATES[state] + "-Provider-Network"
    schedules = defaultdict(set)
    for row in index["reporting_structure"]:
        ids = {
            p["plan_id"]
            for p in row["reporting_plans"]
            if p["plan_name"] == name
            and p["plan_market_type"] == "individual"
            and p["plan_id_type"] == "HIOS"
            and p["issuer_name"] == entity
            and re.fullmatch(r"\d{5}" + state + r"\d{3}", p["plan_id"])
        }
        if not ids:
            continue
        for f in row["in_network_files"]:
            url = f["location"]
            if re.fullmatch(
                re.escape(ROOT + month + "/" + month + "_" + entity)
                + "-?_Insurer_"
                + name
                + "_"
                + state
                + r"NETWORKEXGN_in-network-rates\.json\.gz",
                url,
            ):
                schedules[url].update(ids)
    if len(schedules) != 1:
        raise ValueError("Review exchange file for " + state)
    return next(iter(schedules.items()))


def facility_prices(folder, cache, state, registry, *, admissions=False):
    return duckdb.execute(
        """
 SELECT county,legal,city,postal,billing_code,round(min(negotiated_rate),2)
 FROM read_parquet(?) r JOIN read_parquet(?) l USING(rate_group_id)
 JOIN read_parquet(?) p USING(provider_group_id)
 JOIN read_parquet(?) n USING(npi) JOIN read_parquet(?) o USING(npi)
 JOIN read_csv(?,columns={'npi':'VARCHAR'},header=false) USING(npi)
 WHERE state=? AND billing_code IN (select unnest(?)) AND billing_code_type=?
 AND billing_class='institutional' AND negotiated_type='negotiated'
 AND modifiers='' AND service_codes IN ('','CSTM-00') AND negotiated_rate BETWEEN 1 AND ?
 AND length(legal)>2 GROUP BY ALL HAVING count(distinct negotiated_rate)=1 ORDER BY 1,5,6,2,3,4
 """,
        [
            str(folder / (name + ".parquet"))
            for name in ("rates", "rate_providers", "providers")
        ]
        + [
            str(cache / "npi.parquet"),
            str(cache / "organizations.parquet"),
            str(cache / registry),
            state,
            list(ADMISSIONS if admissions else SCOPES),
            "MS-DRG" if admissions else "CPT",
            250000 if admissions else 10000,
        ],
    ).fetchall()


def facility_contacts(cache):
    """Require agreement across all registered hospital and ASC NPIs at this key."""
    rows = duckdb.execute(
        """
        SELECT county, legal, city, postal, min(street), min(phone)
        FROM read_parquet(?) n JOIN read_parquet(?) o USING(npi)
        JOIN read_csv(?,columns={'npi':'VARCHAR'},header=false) USING(npi)
        GROUP BY county, legal, city, postal
        HAVING count(*) = count(street) AND count(*) = count(phone)
           AND min(street) = max(street) AND min(street) <> ''
           AND min(phone) = max(phone) AND regexp_full_match(min(phone), '[2-9][0-9]{2}[2-9][0-9]{6}')
        """,
        [
            str(cache / "npi.parquet"),
            str(cache / "organizations.parquet"),
            [str(cache / filename) for filename, _ in SETTINGS.values()],
        ],
    ).fetchall()
    return {
        (c, name, city, z): (street, phone) for c, name, city, z, street, phone in rows
    }


def uhc_rates(cache, download, site, month):
    root = cache / "uhc"
    root.mkdir(exist_ok=True, parents=True)

    def fetch(url):
        path = root / url.split("/")[-1]
        if download:
            download_mrf(url, path)
        return path

    contacts = facility_contacts(cache)
    total = 0
    for state in STATES:
        url = ROOT + month + "/" + month + "_" + issuer(state) + "_index.json"
        source, ids = schedule(json.loads(fetch(url).read_bytes()), state, month)
        network = {
            "MI": "Individual Exchange",
            "NY": "NY IND Compass",
            "MA": "MA IND Navigate",
            "NM": "Choice Network",
        }.get(state, "Individual Exchange Benefit Plan Network")
        directory = json.loads((site / "data" / (state + ".json")).read_bytes())
        with TemporaryDirectory(dir=root) as work:
            folder = Path(work)
            header = provider_network(state)
            stats = run_rust_ingest(
                fetch(source),
                folder,
                codes=[*SCOPES, *ADMISSIONS],
                include_inpatient_drg=True,
                expected_network=header,
                outpatient_only=True,
            )
            if (
                stats["reporting_entity_name"].rstrip(".").replace(" ", "-")
                != issuer(state)
                or stats["last_updated_on"] != month
                or not stats["provider_rows"]
                or not stats["items_processed"]
            ):
                raise ValueError(source)
            if not stats["rate_rows"]:
                print("UHC", state, "no qualifying facility prices", flush=True)
                continue
            inpatient = defaultdict(lambda: defaultdict(list))
            for county, name, city, postal, code, price in facility_prices(
                folder, cache, state, "hospitals.csv", admissions=True
            ):
                inpatient[county][admission_code(code)].append(
                    [name, city, postal, price]
                )
            count = 0
            for is_stay, local in [
                (False, facility_rows(folder, cache, state)),
                (True, inpatient),
            ]:
                for county, prices in local.items():
                    if county not in directory:
                        continue
                    path = site / "data" / state / (directory[county][2] + ".json")
                    plans = json.loads(path.read_bytes())["plans"]
                    matched = sorted(
                        {
                            p["id"][:10]
                            for p in plans
                            if (
                                p["issuer"].startswith("UnitedHealthcare")
                                or (state == "NY" and p["issuer"] == "UHC")
                            )
                            and p["network"] == network
                            and p["id"][:10] in ids
                        }
                    )
                    if not matched:
                        continue
                    groups = facility_groups(prices, county, contacts)
                    summary = summarize(prices)
                    yield (
                        county,
                        {
                            "schedule": "UHC" + state + ("DRG" if is_stay else ""),
                            "carrier": "UnitedHealthcare · Inpatient hospital charges only"
                            if is_stay
                            else "UnitedHealthcare · Endoscopy facility charges only",
                            "date": month,
                            "index": url,
                            "source": source,
                            "products": matched,
                            "networkName": header,
                            "requiredNetwork": network,
                            "organizationNpi": True,
                            "facilityOnly": True,
                            (
                                "inpatientVerified" if is_stay else "outpatientVerified"
                            ): True,
                            "prices": summary,
                            "related": summary,
                        },
                        groups,
                    )
                    count += 1
            print("UHC", state, count, flush=True)
            total += count
    if not total:
        print("UHC: no verified facility prices for", month)


def facility_rows(folder, cache, state):
    local = defaultdict(lambda: defaultdict(list))
    for suffix, (registry, _) in SETTINGS.items():
        for county, name, city, postal, code, price in facility_prices(
            folder, cache, state, registry
        ):
            local[county][code + "-" + suffix].append([name, city, postal, price])
    return local


def facility_groups(prices, county, contacts):
    groups = billing_groups(prices)
    related = defaultdict(list)
    for i, (*_, idx) in enumerate(groups["rows"]):
        for setting in {FACILITY[c][2] for c in groups["schedules"][idx]}:
            related[setting].append(i)
    groups["related"] = related
    national_contacts.attach(groups, county, contacts, FACILITY)
    return groups
