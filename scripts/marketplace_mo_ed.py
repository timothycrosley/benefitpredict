"""Read-only Missouri emergency professional evidence. Never updates inventory."""

import csv
import hashlib
import json
from collections import Counter
from compression import zstd

import duckdb

from scripts.marketplace_ambetter_ky import ENTITY, INDEX, PIN
from scripts.marketplace_ambetter_ky_rates import SOURCES, url
from scripts.national_breadth import STAGE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

DISC = ROOT / "reports/national-coordination/discovery"
ED = DISC / "centene-emergency-v1-b51jhz53"
TITLES = DISC / "centene-titles-v1-hyagka99"
CMS = ROOT / "raw/national-coverage/cms/d3bf87c5505155f549d603688414f3c6.csv"
MANIFEST = "4b04f56889df4ccd8a916f1d9db5c6ec5267f8c967ea2adaf0d8c36dffc70a42"
TITLE_HASH = "7472912aed14baf9c2190670adbb17ddc05f260ec5a379334f6e3af3d578faef"
GRID_HASH = "5045b2719896173420c978e395d0798df0f234d3e91ae964ca79528193c8c08a"
FILE_DATE, UPDATED, SHA, _, CATALOG_HASH = SOURCES["MO"]
NETWORK = "93b4e94f08acf6e89d85"
ORG = "Cedar County Memorial Hospital"
PERSON = "1386681997"
HOSPITAL = "1457474249"
CCN = "261323"
COUNTY = "29039"
LABELS = ["Exchange MO", "Exchange Solutions", "Exchange Solutions Marathon"]
FILING = "URR-99723MO-2027-10"
PRODUCTS = ("99723MO009", "99723MO011")


def checked(path, digest):
    require(
        path.stat().st_size < 6_000_000 and hashfile(path) == digest,
        "Changed input " + path.name,
    )
    return path


def match(row, **expected):
    return all(k in row and row[k] == v for k, v in expected.items())


def sites(street, practices, taxonomy, cms, plans):
    common = {
        "state": "MO",
        "county": COUNTY,
        "postal": "64744",
        "ccn": CCN,
        "year": 2027,
        "tier": "PREFERRED",
        "as_of": "2026-12-11",
        "cms_street": "1401 SOUTH PARK STREET",
    }
    h = [r for r in street["hospitals"] if r["ccn"] == CCN or r["npi"] == HOSPITAL]
    a = [r for r in street["clinicians"] if r["npi"] == PERSON]
    require(len(h) == len(a) == len(cms) == 1, "Site ambiguity")
    h, a = h[0], a[0]
    require(
        match(
            cms[0],
            **{
                "Facility ID": CCN,
                "Facility Name": ORG.upper(),
                "Address": common["cms_street"],
                "City/Town": "EL DORADO SPRINGS",
                "State": "MO",
                "ZIP Code": "64744",
                "County/Parish": "CEDAR",
                "Emergency Services": "Yes",
            },
        ),
        "CMS emergency facility",
    )
    require(
        match(
            h, **common, npi=HOSPITAL, business=ORG, roles=["HOSPITAL"], kind="FACILITY"
        )
        and match(
            a, **common, npi=PERSON, accepting="accepting", registry_city_postal=True
        )
        and a["registry_county"] in (None, COUNTY)
        and all(
            r["street"].upper() == "1401 S PARK ST"
            and r["city"].upper() == "EL DORADO SPRINGS"
            and r["suite"] in ("", None)
            and sorted(r["plans"]) == sorted(plans)
            for r in (h, a)
        ),
        "Preferred street participation",
    )
    codes = [
        tax
        for n, s, z, c, tax in taxonomy
        if (n, s, z, c) == (PERSON, "MO", "64744", "EL DORADO SPRINGS")
    ]
    require(len(codes) == 1 and "207P00000X" in codes[0].split(), "Emergency taxonomy")
    loc = [
        r
        for r in practices
        if r["npi"] == PERSON
        and (
            r["street"] == "1401 S PARK ST"
            or r["address_id"] == "MO647442037EL1401XSTXX400"
        )
    ]
    require(
        len(loc) == 1
        and match(
            loc[0],
            state="MO",
            city="EL DORADO SPRINGS",
            postal="64744",
            street="1401 S PARK ST",
            suite="",
            suppressed_suite="",
            specialty="EMERGENCY MEDICINE",
            address_id="MO647442037EL1401XSTXX400",
            business=ORG.upper(),
            pac="7315841129",
        ),
        "DAC site or billing conflict",
    )
    return {
        "npi": PERSON,
        "facility_npi": HOSPITAL,
        "ccn": CCN,
        "organization": ORG,
        "pac": loc[0]["pac"],
        "address_id": loc[0]["address_id"],
        "street": a["street"],
        "city": a["city"],
        "postal": a["postal"],
        "directory_date": a["as_of"],
        "tier": a["tier"],
        "clinician_shard": a["shard"],
        "facility_part": h["part"],
        "facility_row": h["row"],
    }


def raw_check(data):
    require(
        data["target"] == [2383, 17654, "99283", "23", "CPT"]
        and data["sha256"] == SHA
        and data["url"] == url("MO")
        and match(data["header"], last_updated_on=UPDATED, reporting_entity_name=ENTITY)
        and [g for g, ok in data["term_checks"].items() if ok] == ["2383"],
        "Raw route",
    )
    proof = data["proof"]["2383"]
    require(
        proof["single_bill"] is True
        and proof["group"] == 2383
        and sorted(proof["labels"]) == LABELS
        and len(proof["raw"]) == 1,
        "Raw billing",
    )
    term = proof["raw"][0]
    expected = {
        "billing_class": "professional",
        "expiration_date": "12/31/9999",
        "negotiated_rate": "68.01",
        "negotiated_type": "negotiated",
        "service_code": ["23"],
        "setting": "outpatient",
    }
    require(
        match(
            term,
            item=4366,
            rate=127,
            arrangement="ffs",
            conditions=[False],
            prices=[expected],
            price_fields=[sorted(expected)],
            rate_fields=["negotiated_prices", "provider_references"],
            item_fields=[
                "billing_code",
                "billing_code_type",
                "billing_code_type_version",
                "description",
                "name",
                "negotiated_rates",
                "negotiation_arrangement",
            ],
        ),
        "Conditional or changed raw price",
    )


def rates(db, providers, links, terms):
    db.read_parquet(str(providers)).create_view("practitioners")
    db.read_parquet(str(links)).create_view("links")
    db.read_parquet(str(terms)).create_view("terms")
    check_rates(db)


def check_rates(db):
    # The projection's alias 158 belongs to this input only. Seven separate
    # projected EINs share group 2383. Never infer the biller from group alone.
    aliases = db.execute(
        """select distinct billing_key,business_name from practitioners
        where provider_group_id=2383 order by 1""",
    ).fetchall()
    require(
        [k for k, _ in aliases] == [41, 56, 60, 88, 104, 158, 167]
        and [k for k, v in aliases if v == ORG] == [158],
        "Billing aliases",
    )
    # Retain every label and POS in the competition, including blank POS.
    q = db.execute(
        """with p as (select * from practitioners),
        bills as (select distinct billing_key from p where npi=?),
        r as (select *,count(*) over(partition by rate_group_id) mult from terms)
        select distinct billing_key,business_name,tin_type,valid,provider_group_id,rate_group_id,
        billing_code_type,setting,service_codes,negotiation_arrangement,negotiated_type,
        negotiated_rate,expiration_date,mult,modifiers,
        bool_or(npi=?) over(partition by billing_key,provider_group_id,business_name,tin_type,valid) direct_hit
        from p join bills using(billing_key) join links using(provider_group_id)
        join r using(rate_group_id)
        where billing_code='99283' and billing_class='professional' and coalesce(modifiers,'')=''""",
        [PERSON, PERSON],
    )
    require(
        q.fetchall()
        == [
            (
                158,
                ORG,
                "ein",
                True,
                2383,
                17654,
                "CPT",
                "outpatient",
                "23",
                "ffs",
                "negotiated",
                68.01,
                "12/31/9999",
                1,
                "",
                True,
            )
        ],
        "Competing, missing or changed professional rate",
    )


def title_check(pid, title, review, roster, grid, links):
    if not match(
        review,
        filing=title,
        submission=FILING,
        decision="product and title only",
        title=title,
        peers=[pid],
        product=pid[:10],
    ):
        return "filing or title exception"
    peers = [
        p
        for p in roster
        if p["plan_id"][:10] == pid[:10] and p["marketing_name"] == title
    ]
    if len(peers) != 1 or not match(
        peers[0],
        plan_id=pid,
        plan_id_type="HIOS-PLAN-ID",
        network=[{"network_tier": "PREFERRED"}],
    ):
        return "issuer roster ambiguity"
    # The grid labels the medical component only for the 011 bundle.
    suffix = " + Vision + Adult Dental" if pid.startswith("99723MO011") else ""
    if (
        len(grid) != 1
        or not match(
            grid[0],
            State="MO",
            HiosID=pid + "-01",
            BGCSRVariance="Standard Cost Share",
            PlanMktgName2="",
        )
        or grid[0]["PlanMktgName1"] + suffix != title
    ):
        return "standard variant conflict"
    if len(links) != 1 or review["links"] != links or links[0]["files"] != [url("MO")]:
        return "ambiguous product route"
    return None


def catalog(db, plans):
    audit = json.loads(checked(TITLES / "titles.json", TITLE_HASH).read_bytes())
    roster = [
        p
        for p in json.loads(checked(TITLES / "plans.json", PIN["plans"]).read_bytes())
        if 2027 in p["years"]
    ]
    with checked(TITLES / "grid.csv", GRID_HASH).open() as f:
        grid = list(csv.DictReader(f))
    with zstd.open(ROOT / "archive/blobs/e8" / (INDEX + ".json.zst"), "rb") as f:
        raw = f.read(5_000_000)
    require(hashlib.sha256(raw).hexdigest() == INDEX, "Index drift")
    index = json.loads(raw)
    require(
        match(index, last_updated_on=FILE_DATE, reporting_entity_name=ENTITY),
        "Index metadata",
    )
    cat = checked(STAGE / "MO/plans.parquet", CATALOG_HASH)
    rows = db.execute(
        """select plan_id,name from read_parquet(?) where year=2027 and county=?
      and county_name='Cedar County' and carrier='Ambetter Health' and network=? and network_name='Premier'""",
        [str(cat), COUNTY, NETWORK],
    ).fetchall()
    require(
        len(rows) == len(plans) == 17
        and dict(rows) == plans
        and Counter(k[:10] for k in plans) == {PRODUCTS[0]: 9, PRODUCTS[1]: 8},
        "County plan scope",
    )
    for pid, title in sorted(rows):
        links = []
        for i, r in enumerate(index["reporting_structure"]):
            for j, p in enumerate(r["reporting_plans"]):
                if match(p, plan_id=pid[:10], plan_name="Ambetter MO " + title):
                    require(
                        match(
                            p,
                            plan_market_type="individual",
                            plan_id_type="hios",
                            issuer_name="Ambetter from Centene",
                        ),
                        "Product scope",
                    )
                    links.append(
                        {
                            "structure": i,
                            "plan_index": j,
                            "files": [f["location"] for f in r["in_network_files"]],
                        }
                    )
        reason = title_check(
            pid,
            title,
            audit["rows"].get(pid, {}),
            roster,
            [g for g in grid if g["HiosID"] == pid + "-01"],
            links,
        )
        yield pid, title, reason, links


def review():
    pins = json.loads(checked(ED / "checksums.json", MANIFEST).read_bytes())

    def load(name):
        return json.loads(checked(ED / name, pins[name]).read_bytes())

    state = load("centene_audit.json")["states"]["MO"]
    require(match(state, sha256=SHA, network=NETWORK, label="Exchange MO"), "Network")
    street = load("street.json")
    with checked(CMS, street["inputs"][str(CMS)]).open(encoding="utf-8-sig") as f:
        cms = [r for r in csv.DictReader(f) if r["Facility ID"] == CCN]
    site = sites(
        street,
        load("centene_dac.json")["rows"],
        load("centene_tax.json")["rows"],
        cms,
        state["plans"],
    )
    raw_check(load("MO-terms.json"))
    meta = load("index.json")["MO"]
    source = (
        ROOT
        / "normalized/national-coverage/ambetter/c9db40ae597588ba7e4acddb9c6f7dc638ed1cb3a172097b98cb3d17248de7f2"
        / SHA
    )
    require(
        meta["panel"] == state["source"] == str(source)
        and meta["sha256"] == pins["MO.parquet"],
        "Panel provenance",
    )

    def panel(name):
        return checked(source / name, meta["declared_source_hashes"][name])

    require(
        sorted(json.loads(panel("groups.json").read_bytes())["2383"]) == LABELS,
        "Label conflict",
    )
    records = []
    holds = []
    with duckdb.connect(
        config={"threads": 1, "temp_directory": "", "memory_limit": "100MB"}
    ) as db:
        rates(
            db,
            checked(ED / "MO.parquet", pins["MO.parquet"]),
            panel("rate_providers.parquet"),
            panel("rates.parquet"),
        )
        for pid, title, reason, links in catalog(db, state["plans"]):
            if reason:
                holds.append({"plan_id": pid, "county": COUNTY, "reason": reason})
                continue
            records.append(
                dict(
                    **site,
                    state="MO",
                    year=2027,
                    plan_id=pid,
                    name=title,
                    county=COUNTY,
                    network=NETWORK,
                    product=pid[:10],
                    filing=FILING,
                    route=links[0],
                    index_sha=INDEX,
                    check_date=street["checked"],
                    labels=LABELS.copy(),
                    raw_item=4366,
                    raw_entry=127,
                    source_sha=SHA,
                    url=url("MO"),
                    filename_date=FILE_DATE,
                    snapshot=UPDATED,
                    provider_group_id=2383,
                    rate_group_id=17654,
                    billing_alias=158,
                    alias_scope=pins["MO.parquet"],
                    code="99283",
                    system="CPT",
                    cents=6801,
                    billing_class="professional",
                    basis="negotiated",
                    setting="outpatient",
                    arrangement="ffs",
                    pos="23",
                    modifier="",
                    expiration_date="9999-12-31",
                    disclosure_level="inferred product",
                    credit=0,
                )
            )
    return {
        "records": records,
        "holds": holds,
        "manifest_sha": MANIFEST,
        "titles_sha": TITLE_HASH,
        "scope": "Prior professional component only. One billing organization. Expiry is a sentinel. No direct plan price, facility fee, patient estimate, or 2027 payment assurance. Excluded from inventory totals.",
    }


if __name__ == "__main__":
    result = review()
    print(len(result["records"]), result["holds"], result["scope"])
