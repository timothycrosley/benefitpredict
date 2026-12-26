"""Historical alternatives for two product-routed inpatient schedules. Never a quote."""

import gzip
import hashlib
import json
import tempfile
from compression import zstd
from pathlib import Path

import ijson

from scripts.marketplace_admission_originals import CODES, OUT
from scripts.marketplace_admission_scopes import classify
from scripts.marketplace_ne_plans import INPUTS, RAW, puf
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

SCOPE = OUT / "admission-scopes-b1_nv881"
DIRECTORY = OUT / "conditional-directory-gczklbiz"
PINS = {
    "AZ": (
        "61966984124596ce8e8643694abe103226d121ca2346362e125b2aa94c0048cf",
        "966c72a1be8122fe00931f8e16216228647dff89f8032893e5a7f1d2b23f458f",
        19,
        556,
    ),
    "KS": (
        "a3ef6fb852459d4da7e8f041c5faad17a52ab6de1cb879ad2b2c0d917f6dc435",
        "63e44d3c36b45af01921ff5114d4358a6ea28c59af2a0cf1421e4bcf82699e50",
        31,
        1244,
    ),
}


def product(st, site, src):
    _, sha, pos, _ = PINS[st]
    with zstd.open(ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")) as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == sha, "Index drift")
    with zstd.open(ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")) as f:
        group = next(
            x
            for i, x in enumerate(ijson.items(f, "reporting_structure.item"))
            if i == pos
        )
    ids = set(site["plans"])
    products = group["reporting_plans"]
    require(
        [f["location"] for f in group["in_network_files"]] == [src["source"]]
        and {x["plan_id"] for x in products} <= {pid[:10] for pid in ids}
        and all(
            x["plan_id_type"] == "HIOS" and x["plan_market_type"] == "individual"
            for x in products
        ),
        "Index scope",
    )
    issuer = next(iter(ids))[:5]
    plans = puf("plan-attributes", st, issuer)
    require(
        ids == {x["StandardComponentId"] for x in plans}
        and all(
            x["NetworkId"] == st + "N011"
            and x["ServiceAreaId"] == st + "S011"
            and x["MultipleInNetworkTiers"] == "No"
            and x["HIOSProductId"] == x["StandardComponentId"][:10]
            and x["QHPNonQHPTypeId"] == "Both"
            and x["FirstTierUtilization"] == "100%"
            and not x["SecondTierUtilization"]
            for x in plans
        ),
        "Plan scope",
    )
    (area,) = [
        x
        for x in puf("service-area", st, issuer)
        if x["County"] == site["county"] and x["ServiceAreaId"] == st + "S011"
    ]
    require(area["PartialCounty"] == "No" and not area["ZipCodes"], "Partial")
    return partition(ids, products)


def partition(ids, products):
    stems = {p["plan_id"] for p in products}
    routed = {pid for pid in ids if pid[:10] in stems}
    require(routed, "No matching product")
    return {"routed": sorted(routed), "held_missing_product": sorted(ids - routed)}


def observed(rows, source, site, gid):
    options = []
    for row in rows:
        if row["npi"] != site["npi"] or row["state"] != source["state"]:
            continue
        require(
            row["county"] == site["county"]
            and row["ccn"] == site["ccn"]
            and row["gid"] == gid
            and row["identity"] in ("exact", "suffix")
            and row["billers"] == 1
            and row["single"]
            and row["typed"]
            and row["capability"] == "Yes"
            and row["sha"] == source["sha"],
            "Identity or service ambiguity",
        )
        (block,) = [
            r
            for r in source["rows"]
            if r["item"] == row["item"] and r["rate"] == row["rate"]
        ]
        p = block["terms"]["negotiated_prices"][row["price"]]
        require(
            gid in block["terms"]["provider_references"]
            and block["code"] == row["code"]
            and classify(block["context"], p) == (row["cents"], row["terms"]),
            "Changed terms",
        )
        options.append(
            row | {"conditions": p["additional_information"], "price_terms": p}
        )
    result = {}
    for code in sorted(CODES):
        group = [x for x in options if x["code"] == code]
        require(
            len(group) == 2
            and {x["terms"] for x in group} == {"plain", "revenue conditions"},
            "Incomplete alternatives",
        )
        bounds = sorted(x["cents"] for x in group)
        result[code] = {"observed_cents": bounds, "alternatives": group}
    return result


def run():
    with reservation(5000000):
        require(
            hashfile(SCOPE / "summary.json")
            == "ea831f9f9dd8aeaa8b74dd38bf09e3ab468d51ab37f6eec99ee59bf6b520acdf",
            "Audit drift",
        )
        meta = json.loads((SCOPE / "summary.json").read_bytes())
        require(hashfile(SCOPE / "observations.json") == meta["sha"], "Site drift")
        rows = json.loads((SCOPE / "observations.json").read_bytes())
        for name in ("plan-attributes", "service-area"):
            path = RAW / (name + "-puf.zip")
            require(hashfile(path) == INPUTS[path], "PUF drift")
        result = {}
        for st, (sha, index, pos, gid) in PINS.items():
            f = DIRECTORY / (st + ".json")
            require(hashfile(f) == sha, "Directory drift")
            (site,) = json.loads(f.read_bytes())["entries"]
            require(
                site["street"] == [0]
                and site["addresses"] == 1
                and site["units"] == [None]
                and site["types"] == ["ACUTE CARE HOSPITAL"]
                and site["updated"] == "2026-12-15"
                and all(t == ["NON-PREFERRED"] for t in site["plans"].values()),
                "Ambiguous site",
            )
            raw = Path(meta["originals"]) / (st + ".json.gz")
            require(hashfile(raw) == meta["pins"][st]["file"], "Raw projection drift")
            with gzip.open(raw) as stream:
                src = json.load(stream)
            result[st] = {
                "site": site,
                "index": index,
                "structure": pos,
                "plans": product(st, site, src),
                "source": src["source"],
                "observations": observed(rows, src, site, gid),
                "verified_current": False,
                "scope": "Historical product inference. Billing enrollment and revenue applicability unresolved. No prediction or direct coverage credit.",
            }
        out = Path(
            tempfile.mkdtemp(prefix="admission-alternatives-", dir=data_directory(OUT))
        )
        (out / "review.json").write_text(json.dumps(result, indent=2))
        print(
            out,
            hashfile(out / "review.json"),
            [(st, len(r["plans"]["routed"])) for st, r in result.items()],
        )


if __name__ == "__main__":
    run()

REPORT = OUT / "admission-alternatives-4z47f34s/review.json"
PROOF = "bdbd97bb7457d72173a02463885ce939367cd69daca54042f47f7d64a62d6ee0"
NETWORK = {"AZ": "0ee5d1267b8a77e9b147", "KS": "80a8af62ff27bd7b753a"}


def review(db):
    """Materialize the two distinct contract conditions without generating a patient quote."""
    db.execute("drop table if exists admission_alternatives")
    require(hashfile(REPORT) == PROOF, "Changed conditional admission audit")
    db.execute("""create table admission_alternatives(
        state text,county text,plan text,network text,code text,source_sha text,
        npi text,ccn text,group_id integer,terms text,conditions text,cents integer,
        provenance text,patient_estimate integer check(patient_estimate=0),
        primary key(state,county,plan,network,code,source_sha,npi,group_id,terms)
        ) without rowid""")
    inserts = []
    for st, r in json.loads(REPORT.read_bytes()).items():
        s = r["site"]
        for plan in r["plans"]["routed"]:
            require(
                db.execute(
                    "select count(*) from offering where state=? and county=? and plan=? and network=?",
                    (st, s["county"], plan, NETWORK[st]),
                ).fetchone()
                == (1,),
                "Changed plan membership",
            )
            for code, options in r["observations"].items():
                for line in options["alternatives"]:
                    inserts.append(
                        (
                            st,
                            s["county"],
                            plan,
                            NETWORK[st],
                            code,
                            line["sha"],
                            s["npi"],
                            s["ccn"],
                            line["gid"],
                            line["terms"],
                            line["conditions"],
                            line["cents"],
                            PROOF,
                            0,
                        )
                    )
    require(len(inserts) == 120, "Unexpected alternative count")
    db.executemany(
        "insert into admission_alternatives values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        inserts,
    )
    return {
        "sha": PROOF,
        "historical_terms": 120,
        "product_service_keys": 60,
        "plan_counties": 30,
        "verified_gains": 0,
        "scope": "Historical product inference. Revenue conditions unresolved. No patient estimate.",
    }
