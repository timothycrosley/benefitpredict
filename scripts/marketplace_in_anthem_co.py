"""Aggregate-only review of Colorado Anthem institutional group and payment scope."""

import gzip
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from decimal import Decimal

import duckdb
import ijson

from scripts.marketplace_basket import basket
from scripts.marketplace_discovery import DEST
from scripts.marketplace_multipart import INDEX
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

SHA = "6c10e42cbd9938ccbe283d35d372c9124c093497a71aa0f0c134a2eb3b8f3557"
SITES = DEST / "hospital-counties-vsna9bvi/matches.parquet"
URL = "https://antm-pt-prod-dataz-nogbd-nophi-us-east1.s3.amazonaws.com/anthem/CO_HXJQMED0000.json.gz"


class Checked:
    def __init__(self, raw):
        self.raw = raw
        self.sha = hashlib.sha256()

    def read(self, n):
        data = self.raw.read(n)
        self.sha.update(data)
        return data


def label(ref, sites):
    networks = set(ref["network_name"])
    name = (
        next(iter(networks))
        if len(networks) == 1
        else "mixed"
        if networks
        else "missing"
    )
    groups = ref["provider_groups"]
    npis = {str(n) for g in groups for n in g["npi"]}
    matches = {n for n in npis if n in sites}
    if not matches:
        return name, "no site", None
    if len(groups) != 1 or len(npis) != 1:
        return name, "pooled", None
    tin = groups[0]["tin"]
    npi = next(iter(matches))
    if tin["type"] == "ein" and len(str(tin["value"]).replace("-", "")) == 9:
        return name, "ein", npi
    if tin["type"] == "npi" and str(tin["value"]) == npi:
        return name, "self", npi
    return name, "other", None


def terms(price, kind, arr):
    pos = {"MS-DRG": ("21", "inpatient"), "CPT": ("22", "outpatient")}.get(kind)
    amount = Decimal(price["negotiated_rate"]) * 100
    return bool(
        pos
        and arr == "ffs"
        and price["expiration_date"] >= "2027-01-01"
        and not price.get("billing_code_modifier")
        and not price.get("additional_information")
        and price.get("setting") == pos[1]
        and price.get("service_code") == [pos[0]]
        and amount > 0
        and amount == int(amount)
    )


def scan(f, sites):
    codes = {r[0] for r in basket()}
    refs = {}
    for _ in range(4):
        next(f)
    require(next(f).strip() == b'"provider_references":[', "Header drift")
    for line in f:
        if line.strip() == b'"in_network":[':
            break
        ref = json.loads(line.strip().rstrip(b",]"))
        gid = ref["provider_group_id"]
        require(gid not in refs, "Duplicate")
        refs[gid] = label(ref, sites)
    print("refs", len(refs), Counter(x[1] for x in refs.values()), flush=True)
    counts = Counter()
    panels = Counter()
    signature = Counter()
    candidates = defaultdict(set)

    # The opening array delimiter has already been consumed.
    class Items:
        first = True

        def read(self, n):
            if self.first and n:
                self.first = False
                return b'{"in_network":[' + f.read(n - 16)
            return f.read(n)

    items = 0
    for item in ijson.items(Items(), "in_network.item"):
        items += 1
        kind = item["billing_code_type"]
        code = item["billing_code"]
        if kind == "MS-DRG":
            code = "MS-DRG-" + code
        for rate in item["negotiated_rates"]:
            for price in rate["negotiated_prices"]:
                if (
                    price["negotiated_type"] != "negotiated"
                    or price["billing_class"] != "institutional"
                ):
                    continue
                valid = terms(price, kind, item["negotiation_arrangement"])
                ids = rate["provider_references"]
                signature[
                    kind,
                    price.get("setting"),
                    price.get("expiration_date"),
                    item["negotiation_arrangement"],
                    str(price.get("service_code")),
                    bool(price.get("additional_information")),
                ] += len(ids)
                for gid in ids:
                    panel, billing, npi = refs[gid]
                    counts[panel == "mixed", billing] += 1
                    if valid:
                        panels[panel, billing] += 1
                        if npi and code in codes:
                            candidates[panel, billing].add((npi, code))
    print(
        items,
        counts,
        signature.most_common(8),
        panels.most_common(12),
        [(k, len(v)) for k, v in candidates.items()],
    )


def run():
    require(
        hashfile(SITES)
        == "4e9f030f1ad93a42d143b8523008485b178611ec07e8ea4d0f9d68629d9ffae9",
        "Site drift",
    )
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        sites = dict(
            d.execute(
                "select cast(npi as varchar),min(county) from read_parquet(?) where state='CO' group by npi having count(distinct county)=1",
                [str(SITES)],
            ).fetchall()
        )
    db = sqlite3.connect((DEST / "inventory.sqlite").as_uri() + "?mode=ro", uri=True)
    try:
        print(
            db.execute(
                """select count(*),count(distinct plan),sum(current_services>0),sum(direct>0),sum(current_services-services) from current_basket where state='CO' and plan in (select distinct id from disclosure d join source s using(url) where d.sha=? and d.url=? and s.sha=?)""",
                (INDEX, URL, SHA),
            ).fetchone(),
            flush=True,
        )
    finally:
        db.close()
    with (ROOT / "archive/blobs" / SHA[:2] / (SHA + ".gz")).open("rb") as raw:
        stream = Checked(raw)
        with gzip.GzipFile(fileobj=stream) as f:
            scan(f, sites)
        require(stream.sha.hexdigest() == SHA, "File drift")


if __name__ == "__main__":
    run()


def mercy():
    """Recheck the one Colorado address match. Never promote an undated flyer."""
    import csv
    import subprocess

    from scripts.marketplace_hospital_counties import CMS, INPUTS

    raw = ROOT / "raw/national-coverage/co-anthem-alumqlji"
    site = raw / "site.html"
    flyer = raw / "flyer.pdf"
    require(
        hashfile(site)
        == "3b6c60654b910b0fad5791fd21abc0a4d04e1d0450cc8bc9bc52c069abb3ddd6"
        and hashfile(flyer)
        == "531b7c79ceb2f482e430cd5a073e40cf1b55ef49a50aeb4d8744d612ee58e451",
        "Network evidence drift",
    )
    text = subprocess.check_output(["pdftotext", "-layout", flyer, "-"], text=True)
    require(
        "CommonSpirit Mercy Hospital" in text and "Mountain Enhanced Network" in text,
        "Panel drift",
    )
    require(
        hashfile(CMS) == INPUTS[CMS]
        and hashfile(SITES)
        == "4e9f030f1ad93a42d143b8523008485b178611ec07e8ea4d0f9d68629d9ffae9",
        "Facility drift",
    )
    with CMS.open(encoding="utf-8-sig") as f:
        (row,) = [x for x in csv.DictReader(f) if x["Facility ID"] == "060013"]
    html = site.read_text().upper()
    require(
        row["Address"] == "1010 THREE SPRINGS BLVD"
        and all(
            x in html
            for x in [
                "COMMONSPIRIT MERCY HOSPITAL",
                row["Address"],
                "81301",
                "970-247-4311",
            ]
        ),
        "Hospital address drift",
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "150MB", "max_temp_directory_size": "0GB"}
    ) as db:
        require(
            db.execute(
                "select npi,county from read_parquet(?) where ccn='060013' and npi='1083611644' and state='CO' and street='1010 THREE SPRINGS BLVD.' and postal='81301' and city='DURANGO'",
                [str(SITES)],
            ).fetchall()
            == [("1083611644", "08067")],
            "Missing hospital match",
        )
        for name, digest in [
            (
                "rates",
                "939850ea2c2c57af327965589a86a357541c0fafba92708cbf4e6ad1219808cf",
            ),
            (
                "rate_providers",
                "81d646e7f91b05e96003ac280bc90681a4b78101cf3a32f43d80a2e8d1118d94",
            ),
        ]:
            path = ROOT / "normalized/national-20261220" / SHA / (name + ".parquet")
            require(hashfile(path) == digest, "Normalized drift")
            db.read_parquet(str(path)).create_view(name)
        lines = db.execute("""select case when billing_code_type='MS-DRG' then 'MS-DRG-' else '' end||billing_code,
           cast(round(100*negotiated_rate) as bigint),count(*) over(partition by billing_code_type,negotiated_rate)
          from rates join rate_providers using(rate_group_id)
          where provider_group_id=510000002461 and billing_class='institutional' and negotiated_type='negotiated'
          and modifiers='' and ((billing_code_type='MS-DRG' and service_codes='21') or (billing_code_type='CPT' and service_codes='22'))""").fetchall()
    codes = {r[0] for r in basket()}
    review = sorted(r for r in lines if r[0] in codes)
    require(len(review) == 38, "Unexpected comparison")
    return {
        "held": review,
        "admitted": 0,
        "reason": "Missing year-specific facility participation and ambiguous repeated outpatient amounts",
    }
