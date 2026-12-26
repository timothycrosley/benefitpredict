"""Read-only NY UHC inpatient review. No participation or billing admission."""

import csv
import gzip
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

TAX = {
    821: (
        "111630914",
        "e2aa30d217a4be3747e529e305884df7df937ce1560fe56db0b684ba9a48ebda",
    ),
    260: (
        "112050523",
        "97333a5f28e713aacbbb8afeace565e1f177621df70a6f027813ad055ce7d122",
    ),
    6: (
        "113438973",
        "f35728baa24f58e00a41a47315361dc276b92220486a67878722bedb69602dc6",
    ),
}


def tax_controls(labels):
    # The disclosure reuses EINs with conflicting business names in unrelated
    # provider groups. Corroborate the exact singleton name and number outside
    # that file. A tax mailing address is not evidence of a treatment site.
    for gid, (ein, sha) in TAX.items():
        path = ROOT / "raw/national-coverage/ny-uhc-990" / (ein + ".json")
        require(hashfile(path) == sha, "NY tax control drift")
        org = json.loads(path.read_bytes())["organization"]
        label, tin = labels[gid]
        require(
            str(org["ein"]) == ein == tin
            and org["state"] == "NY"
            and org["ntee_code"] == "E220"
            and norm(org["name"]) == norm(label),
            "NY tax name or number mismatch",
        )


PIN = "c51e4d8187f9acf787c67e7a660239696b6a1519a857b83f8c40e96f7f562170"
SHA = "475d3f277cdffab1f7a4e94e88a15cda783ab2a80b6f857f12808c2a7a822a6a"
PRODUCT = "54235NY001"
NETWORK = "New-York-Provider-Network"
ENTITY = "UnitedHealthcare-of-New-York-Inc"
SITES = {
    6: ("1013998426", "11714", "36059", "330332", "ST. JOSEPH HOSPITAL"),
    260: (
        "1043279565",
        "11576",
        "36059",
        "330182",
        "ST. FRANCIS HOSPITAL & HEART CENTER",
    ),
    821: ("1508845322", "11743", "36103", "330045", "HUNTINGTON HOSPITAL"),
}


def norm(s):
    return re.sub("[^A-Z0-9]", "", s.upper())


def verify_index(index, url):
    require(
        index["last_updated_on"] == "2027-01-01"
        and index["reporting_entity_name"] == ENTITY
        and index["reporting_entity_type"] == "Insurer"
        and index["version"] == "2.0.0",
        "NY UHC index",
    )
    routes = []
    for entry in index["reporting_structure"]:
        for p in entry["reporting_plans"]:
            if p["plan_id"] != PRODUCT or p["plan_name"] != NETWORK:
                continue
            require(
                p["issuer_name"] == ENTITY
                and p["plan_market_type"] == "individual"
                and p["plan_id_type"] == "HIOS"
                and len(entry["reporting_plans"]) == 1,
                "NY product route",
            )
            routes.extend(f["location"] for f in entry["in_network_files"])
    require(
        routes == [url] and url.endswith("_NYNETWORKEXGN_in-network-rates.json.gz"),
        "Missing or ambiguous NY product file",
    )


def directory(rec, site, city, street):
    _, postal, county, _, facility = site
    require(
        rec["origin"] == "https://pndslookup.health.ny.gov/"
        and rec["source"] == rec["origin"] + "facility/search_hp?page=1"
        and rec["zip"] == postal
        and rec["county"] == {"36059": "Nassau", "36103": "Suffolk"}[county]
        and rec["location"]
        == [
            "UnitedHealthcare of New York Inc. (Click to show the location for this health plan)",
            facility,
            street,
            f"{city}, NY {postal}",
        ]
        and rec["service"] == "Hospital Inpatient"
        and rec["reported"]
        == "United Healthcare - Individual Marketplace QHP data submitted on Dec 07, 2026"
        and rec["refreshed"] == "12/17/2026",
        "NY service or site mismatch",
    )


def billing(groups):
    names = defaultdict(set)
    labels = {}
    targets = {s[0]: k for k, s in SITES.items()}
    seen = set()
    for group in groups:
        gid = group["provider_group_id"]
        require(gid not in seen, "Duplicate provider group")
        seen.add(gid)
        for member in group["provider_groups"]:
            tin = member["tin"]
            if tin["type"] == "ein":
                names[tin["value"]].add(norm(tin["business_name"]))
            hits = targets.keys() & set(member["npi"])
            if not hits:
                continue
            require(
                gid in SITES
                and group["network_name"] == [NETWORK]
                and len(group["provider_groups"]) == 1
                and member["npi"] == [SITES[gid][0]]
                and tin["type"] == "ein"
                and re.fullmatch(r"\d{9}", tin["value"])
                and norm(tin["business_name"]),
                "Ambiguous NPI billing group",
            )
            labels[gid] = (tin["business_name"], tin["value"])
    require(labels.keys() == SITES.keys(), "Missing NY billing NPI")
    return labels, {k: len(names[t]) - 1 for k, (_, t) in labels.items()}


def price(item, ref):
    require(
        re.fullmatch(r"0\d{3}", item["billing_code"])
        and item["billing_code_type_version"] == "2026"
        and item["negotiation_arrangement"] == "ffs"
        and not any(
            item.get(x)
            for x in ("bundled_codes", "covered_services", "severity_of_illness")
        )
        and len(ref["provider_references"]) == len(ref["negotiated_prices"]) == 1,
        "Conditional DRG",
    )
    p = ref["negotiated_prices"][0]
    if p["negotiated_type"] == "per diem":
        return None
    require(
        p["setting"] == "inpatient"
        and p["billing_class"] == "institutional"
        and p["negotiated_type"] == "negotiated"
        and p["expiration_date"] == "9999-12-31"
        and p["billing_code_modifier"] == p["service_code"] == []
        and p["additional_information"] == "",
        "Conditional admission terms",
    )
    cents = p["negotiated_rate"] * 100
    require(int(cents) == cents, "Sub-cent DRG")
    return int(cents) if 100 <= cents <= 25_000_000 else None


def replay(path):
    rates = {}
    with gzip.open(path, "rb") as stream:
        # This pinned disclosure has a seven-line header, then one item per line.
        header = json.loads(
            b"".join(next(stream) for _ in range(7)).rstrip(b", \r\n") + b"}"
        )
        require(
            header["reporting_entity_name"] == "UnitedHealthcare of New York Inc."
            and header["last_updated_on"] == "2026-12-01"
            and header["version"] == "2.0.0"
            and next(stream).strip() == b'"in_network": [',
            "NY disclosure header",
        )
        labels, conflicts = billing(header.pop("provider_references"))
        for line in stream:
            if b'"billing_code_type":"MS-DRG"' not in line:
                continue
            item = json.loads(line.strip().rstrip(b","), parse_float=Decimal)
            for ref in item["negotiated_rates"]:
                for gid in SITES.keys() & set(ref["provider_references"]):
                    key = (gid, "MS-DRG-" + item["billing_code"][-3:])
                    require(key not in rates, "Duplicate admission")
                    rates[key] = price(item, ref)
    keep = {k: v for k, v in rates.items() if v is not None}
    require(len(rates) == 216 and len(keep) == 199, "NY raw term counts")
    return labels, conflicts, keep


def validate_inputs(folder):
    require(hashfile(folder / "manifest.json") == PIN, "NY handoff changed")
    m = json.loads((folder / "manifest.json").read_bytes())
    paths = {}
    for key, sha in m["inputs"].items():
        if "!" in key:
            continue  # No reliance on alternate names.
        f = Path(key)
        if not f.is_absolute():
            f = folder / f.name
        require(hashfile(f) == sha, "NY input changed " + key)
        paths[f.name] = f
    require(
        hashfile(folder / "opportunities.csv") == m["sha256"]
        and m["rates"]["digest"] == SHA
        and m["rates"]["network"] == NETWORK,
        "NY opportunity or network drift",
    )
    base = paths["rates.parquet"].parent
    require(
        json.loads((base / "audit.json").read_bytes()) == m["rates"],
        "NY admission source",
    )
    verify_index(json.loads(paths["index.json"].read_bytes()), m["rates"]["source"])
    guide = " ".join(
        subprocess.check_output(
            ["pdftotext", "-layout", str(paths["qrg.pdf"]), "-"], timeout=10
        )
        .decode()
        .split()
    )
    require(
        "2027 UnitedHealthcare Individual Exchange plans New York" in guide
        and "These plans use the Compass network" in guide,
        "UHC exchange guide",
    )
    return paths


def plan_ids(d, paths):
    ids = set()
    for p in json.loads(paths["plans.json"].read_bytes()):
        pid = p["plan_id"]
        if not pid.startswith(PRODUCT):
            continue
        require(
            re.fullmatch(PRODUCT + r"\d{4}", pid)
            and p["issuer"] == "UnitedHealthcare"
            and p["pnds"] == "0149"
            and p["indicator"] == 1
            and p["serff"] == "UHLC-134947070"
            and p["company_network"] == "NYN001/UHC Compass",
            "NY Compass exhibit",
        )
        if p["child_only"] is False:
            ids.add(pid)
    offered = d.execute(
        "select plan_id,county from plans where year=2027 and starts_with(plan_id,?) and county in ('36059','36103')",
        [PRODUCT],
    ).fetchall()
    require(
        len(ids) == 11
        and sorted(offered)
        == sorted((pid, c) for pid in ids for c in ("36059", "36103")),
        "NY adult plan control",
    )
    return ids


def check_sites(d, labels, paths):
    sites = {}
    for gid, site in SITES.items():
        npi, postal, county, ccn, _ = site
        ((city, street, organization),) = d.execute(
            """select distinct h.city,h.street,r.organization
            from matches h join registry r using(npi,state,postal,city,county)
            join Ancillary a on a.npi=h.npi and a.postal=h.postal and a.county=h.county
            where h.state='NY' and h.npi=? and h.postal=? and h.county=? and h.ccn=?
            and a.indicator='1' and a.pnds='0149' and r.kind='2' and list_contains(string_split(r.tax,' '),'282N00000X')""",
            [npi, postal, county, ccn],
        ).fetchall()
        directory(json.loads(paths[postal + ".json"].read_bytes()), site, city, street)
        label, tin = labels[gid]
        require(
            d.execute(
                "select provider_group_id,npi,business_name,tin from providers where npi=? or provider_group_id=?",
                [npi, gid],
            ).fetchall()
            == [(gid, npi, label, tin)],
            "NY provider mismatch",
        )
        if gid != 6:
            require(norm(label) == norm(organization), "Legal billing name")
        sites[gid] = (city, street, organization, label)
    return sites


def check_rates(d, raw):
    rows = d.execute(
        """select p.provider_group_id,h.code,h.cents,b.code is not null
        from rates r join rate_providers using(rate_group_id) join providers p using(provider_group_id)
        join registry o on o.npi=p.npi join screen h on h.tin=p.tin and h.npis=[p.npi] and h.organization=o.organization and h.postal=o.postal and h.county=o.county and h.city=o.city
        and h.code='MS-DRG-'||right(r.billing_code,3) and h.cents=round(100*r.negotiated_rate)
        left join (select distinct code from basket) b on b.code=h.code
        where p.provider_group_id in (6,260,821) and h.sha=? and h.state='NY' and h.network=? and h.snapshot='2026-12-01'
        and h.expires='9999-12-31' and h.expires=r.expiration_date and h.setting=r.setting and h.setting='inpatient'
        and h.basis=r.negotiated_type and h.basis='negotiated' and h.billing_class=r.billing_class and h.billing_class='institutional'
        and r.billing_code_type='MS-DRG' and r.negotiation_arrangement='ffs' and r.service_codes='' and r.modifiers=''
        and h.participation='unverified'""",
        [SHA, NETWORK],
    ).fetchall()
    require(
        len(rows) == len(raw) and {(gid, code): c for gid, code, c, _ in rows} == raw,
        "NY typed rate control",
    )
    return {(gid, code) for gid, code, _, flag in rows if flag}


def audit(folder):
    paths = validate_inputs(folder)
    labels, conflicts, raw = replay(paths[SHA + ".gz"])
    tax_controls(labels)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "350MB", "max_temp_directory_size": "0GB"}
    ) as d:
        for n in (
            "plans",
            "rates",
            "rate_providers",
            "providers",
            "Ancillary",
            "registry",
            "matches",
            "basket",
            "screen",
        ):
            d.read_parquet(
                str(paths[(SHA if n == "screen" else n) + ".parquet"])
            ).create_view(n)
        ids = plan_ids(d, paths)
        sites = check_sites(d, labels, paths)
        basket = check_rates(d, raw)
        require(
            d.execute(
                """select count(*) from providers p join rate_providers r using(provider_group_id)
          where p.tin=? and p.provider_group_id<>821""",
                [labels[821][1]],
            ).fetchone()
            == (0,),
            "Competing Huntington admission group",
        )
    schedules = {
        g: {(code, cents) for (k, code), cents in raw.items() if k == g} for g in SITES
    }
    require(
        schedules[6] == schedules[260] != schedules[821]
        and all(len({p for _, p in s}) > 1 for s in schedules.values()),
        "NY shared schedule",
    )
    units = Counter()
    visited = set()
    with (folder / "opportunities.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            gid, pid, code = int(row["group_id"]), row["plan_id"], row["code"]
            key = (gid, code)
            require(
                pid in ids
                and (gid, pid, code) not in visited
                and raw[key] == int(row["cents"])
                and str(key in basket) == row["basket_unit"]
                and tuple(
                    row[f] for f in ("npi", "postal", "county", "ccn", "facility")
                )
                == SITES[gid]
                and tuple(
                    row[f] for f in ("city", "street", "organization", "business_name")
                )
                == sites[gid]
                and row["service"] == "Hospital Inpatient"
                and row["product"] == PRODUCT
                and row["expiration_date"] == "9999-12-31"
                and row["observed"] == "2026-12-07"
                and row["scope"] == "inpatient product inference only",
                "NY evidence cross-check",
            )
            visited.add((gid, pid, code))
            units[gid] += 1
    require(len(visited) == len(ids) * len(raw), "NY opportunity completeness")
    return {
        "product": PRODUCT,
        "group_rows": dict(units),
        "conflicting_ein_names": conflicts,
        "shared_schedules": [6, 260],
        "basket_pairs": len(
            {(pid, SITES[g][2], code) for g, code in basket for pid in ids}
        ),
        "review_only": {
            "group": 821,
            "rows": units[821],
            "basket": sum(k == 821 for k, _ in basket) * len(ids),
            "scope": "inpatient product inference only",
            "participation": "unverified",
            "index_label": "2027-01-01",
            "snapshot": "2026-12-01",
            "directory_submission": "2026-12-07",
            "tax_sources": [
                "https://projects.propublica.org/nonprofits/api/v2/organizations/"
                + ein
                + ".json"
                for ein, _ in TAX.values()
            ],
        },
        "admitted": 0,
    }


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1])), sort_keys=True))
