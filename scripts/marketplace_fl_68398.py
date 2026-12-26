"""Read-only UHC Florida billing audit. No new directory or price admissions."""

import gzip
import json
import re
from collections import Counter

import duckdb

from scripts.marketplace_product import REVIEWS, product_file
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

REVIEW = REVIEWS["FL"]
MAIN = REVIEW.digest
ANCILLARY = "c4728f1abea4968191d5a79dabd4e160af0e1992049bc426b81c3efe0748aa60"
NETWORKS = {
    REVIEW.segment: MAIN,
    "National-Ancillary-Network": ANCILLARY,
    "Amwell-Provider-Network": "48ae26bf23aad02003082ccce45d1db82a697252f9248aba622d58ec62dffd5e",
}
REPORT = ROOT / "reports/national-discovery"
DIRECTORY = REPORT / "facility-directory-jqhgoes4/FL.parquet"
SETTINGS = REPORT / "uhc-settings-fbvgzr3i/settings.json"
BASE = (
    ROOT
    / "normalized/national-coverage/admissions/4aa7ee4ba8a9a7a4d84d502c4edf4aef61e3fcb8d8b6e248787b81f09f1a4cf5"
    / MAIN
)
ANC_PROVIDERS = ROOT / "normalized/national-20261220" / ANCILLARY / "providers.parquet"
INDEX = ROOT / "cache/national-coverage" / (REVIEW.index_sha + ".json")
PINS = {
    BASE
    / "audit.json": "3bc11ebc5e49e8dea240fadb5fa6858c571b6997d82fa72b8b9dfca38a1b8d97",
    SETTINGS: "34c14e2bea71093d2269f5feb2354329eacc507650b91f7a11247a5f7a7eb574",
    DIRECTORY: "68a5d74f4a393160a2b5c7800951eabed04d5efacee4de9bf7f714d100f707be",
    REG
    / "registry.parquet": "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a",
    INDEX: REVIEW.index_sha,
    ANC_PROVIDERS: "1ea8563b34c7fbd05cbc8bd69fd3e842eeaabd8928de93cb73e9e2d6c52f3a0a",
}


def raw(digest):
    return ROOT / "archive/blobs" / digest[:2] / (digest + ".gz")


def check_terms(terms):
    require(
        terms
        and all(
            t["billing_class"] == "institutional"
            and t["setting"] == "inpatient"
            and t["rows"] > 0
            for t in terms
        ),
        "Professional or non-inpatient terms require review",
    )
    return sum(t["rows"] for t in terms)


def sources():
    for f, sha in PINS.items():
        require(hashfile(f) == sha, "Input drift " + f.name)
    index = json.loads(INDEX.read_bytes())
    require(index["last_updated_on"] == "2027-01-01", "Index label changed")
    audit = json.loads((BASE / "audit.json").read_bytes())
    require(audit["digest"] == MAIN and audit["state"] == "FL", "Admission source")
    counts = {}
    for segment, sha in NETWORKS.items():
        (url,) = {product_file(index, p, segment) for p in REVIEW.products}
        (review,) = [r for r in json.loads(SETTINGS.read_bytes()) if r["url"] == url]
        require(
            review["sha256"] == sha == hashfile(raw(sha))
            and (sha != MAIN or url == audit["source"]),
            "FL product or setting drift",
        )
        counts[segment] = check_terms(review["terms"])
    for name, sha in audit["hashes"].items():
        require(hashfile(BASE / name) == sha, "Typed admission drift")
    return counts


def same_name(a, b):
    def norm(s):
        return re.sub("[^A-Z0-9]", "", s.upper().replace("&", " AND "))

    return bool(a and b and norm(a) and norm(a) == norm(b))


def check_groups(header, groups):
    require(
        header["reporting_entity_name"] == "UnitedHealthcare of Florida Inc."
        and header["last_updated_on"] == "2026-12-01",
        "UHC source identity",
    )
    labels = Counter()
    for group in header["provider_references"]:
        gid = group["provider_group_id"]
        if gid not in groups:
            continue
        require(
            group["network_name"] == ["Florida Provider Network"],
            "Unexpected FL network",
        )
        for m in group["provider_groups"]:
            t = m["tin"]
            for npi in m["npi"]:
                labels[gid, npi, t["business_name"], t["value"]] += 1
    return labels


def audit():
    counts = sources()
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "320MB", "max_temp_directory_size": "0GB"}
    ) as d:
        q = d.execute
        for t in ("providers", "rate_providers", "rates"):
            d.read_parquet(str(BASE / (t + ".parquet"))).create_view(t)
        d.read_parquet(str(DIRECTORY)).create_view("directory")
        d.read_parquet(str(ANC_PROVIDERS)).create_view("ancillary")
        d.read_parquet(str(REG / "registry.parquet")).create_view("registry")
        # Reuse the existing term census. Only replay the provider header here.
        with gzip.open(raw(MAIN)) as stream:
            header = json.loads(
                b"".join(next(stream) for _ in range(7)).rstrip(b", \r\n") + b"}"
            )
        roster = q(
            """select provider_group_id,npi,business_name,tin from providers semi join rate_providers using(provider_group_id)"""
        ).fetchall()
        require(
            check_groups(header, {r[0] for r in roster}) == Counter(roster),
            "Raw and typed billing groups differ",
        )
        local = q("""select npi,business_name,organization,tax from providers semi join rate_providers using(provider_group_id)
            join registry using(npi) where state='FL' and kind='2'""").fetchall()
        npi = {r[0] for r in local}
        hospital = {r[0] for r in local if "282N" in r[3]}
        require(
            len(npi) == 59
            and len(hospital) == 47
            and not any(same_name(a, b) for _, a, b, _ in local),
            "Potential billing matches require independent site review",
        )
        require(
            q(
                """select count(distinct npi),count(distinct npi) filter(where contains(tax,'282N')) from ancillary join registry using(npi) where state='FL'"""
            ).fetchone()
            == (25, 0),
            "Review new FL ancillary roster",
        )
        q("""create temp view routed as select * from directory where routed and network=route and network='c7fe27a77819eafa32b5'
            and tier='NON-PREFERRED' and last_updated_on='2026-12-15' and directory_sha='047ebc6ffbfacde4452410ee3afcc9c0e3bf021635eede86eed41acea04a63d3'""")
        require(
            q("""select count(*) from routed d anti join (
            select p.npi,'MS-DRG-'||right(r.billing_code,3) code,round(100*r.negotiated_rate) cents
            from providers p join rate_providers using(provider_group_id) join rates r using(rate_group_id)
            where r.billing_code_type='MS-DRG' and r.billing_class='institutional' and r.setting='inpatient'
              and r.negotiated_type='negotiated' and r.expiration_date='9999-12-31') b using(npi,code,cents)""").fetchone()
            == (0,),
            "Unreplayed rate",
        )
        units = q(
            """select left(plan_id,10),count(distinct(plan_id,county)),count(distinct(plan_id,county,code)),
               count(distinct(plan_id,county,code)) filter(where basket_unit) from routed where sha=? group by 1""",
            [MAIN],
        ).fetchall()
        require(
            sum(r[2] for r in units) == 9289
            and {r[0] for r in units} == set(REVIEW.products)
            and q("select count(*),count(distinct npi) from routed").fetchone()
            == (12291, 27),
            "Directory scope changed",
        )
    return {
        "source_terms": counts,
        "professional_terms": 0,
        "local_admission_organizations": len(npi),
        "local_hospital_npis": len(hospital),
        "matching_business_names": 0,
        "held_directory_npis": 27,
        "held": {
            pid: {"plan_counties": pairs, "code_units": codes, "basket_units": basket}
            for pid, pairs, codes, basket in units
        },
        "reason": "Insufficient matching evidence. Rate group business names do not match NPPES organization names.",
        "admitted": 0,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True))
