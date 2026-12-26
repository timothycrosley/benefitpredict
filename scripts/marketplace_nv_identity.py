"""Non-destructive Nevada DOI identity corrections, restricted to the approved county pairs."""

import csv
import hashlib
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

from scripts.marketplace_kentucky import unique, urr
from scripts.marketplace_kentucky_anthem import AREAS, PRICES
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

PIN = "88ae847f7ae82a37c0dc8edb9a52cd1ab433d18474b5d9590002b50bd698b4af"
MANIFEST = "3dfcd2358a30470fd991225f2c491c4d4da45b83b1cd66c571818ef238ab5054"
PROOF = ROOT / "raw/national-coverage/nv-doi-2027/age21.json"
EXCEPTIONS = AREAS.parent / "nv-bbsp-v1-_8vlgpae/exceptions.json"
SITE = Path("site/us/data")
CARRIER = "SilverSummit Healthplan, Inc."
RELEASE = "Ambetter from SilverSummit Healthplan"
AGES = ["0-14", *map(str, range(15, 64)), "64 and over"]


def records(path):
    with path.open(newline="") as f:
        yield from csv.DictReader(f)


def approval(row, target, old, label, detail):
    name, metal, on, hsa, county, partial, price, ded, rx = row["cells"]
    require(
        row["detail_page"] == detail
        and row["reported_plan"] == target["hios_id"]
        and row["linked_plan"] in (None, target["hios_id"])
        and row["county"] == target["county"]
        and row["record"].isdigit(),
        "DOI plan identity",
    )
    require(
        on == "Yes"
        and not partial
        and county == label.removesuffix(" County")
        and name == target["name"] == old["name"]
        and metal.removeprefix("Expanded ") == old["metal"]
        and hsa == ("Yes" if old["hsa"] else "No")
        and int(ded.translate(str.maketrans("", "", ",$"))) == old["ded"][0],
        "DOI plan and county terms",
    )
    require(
        re.fullmatch(r"\$[\d,]+\.\d\d", price)
        and Decimal(price[1:].replace(",", "")) * 100
        == int(target["age21_monthly_cents"])
        == old["rates"][target["rating_area"]][7],
        "DOI age-21 price",
    )
    terms = [
        f"{CARRIER} {name} Plan Year: 2027 Market Segment: Individual",
        f"Medical Deductible: {ded} Metal Tier: {metal} Exchange: Yes Drug Deductible: {rx}",
        f"Rate Status: Approved County: {county} Health Savings: {hsa} Approved Cost: {price} Age: 21",
    ]
    require(
        hashlib.sha256("\n".join(terms).encode()).hexdigest() == row["approval_sha256"],
        "DOI approval evidence",
    )


def checked(folder):
    path = folder / "corrections.csv"
    require(
        hashfile(path) == PIN and hashfile(folder / "manifest.json") == MANIFEST,
        "NV review changed",
    )
    meta = json.loads((folder / "manifest.json").read_bytes())
    require(
        hashfile(PROOF) == meta["inputs"]["build/discovery-nvdoi/age21.json"]
        and hashfile(EXCEPTIONS)
        == meta["inputs"]["build/discovery-nv/review/exceptions.json"],
        "NV evidence changed",
    )
    proof = json.loads(PROOF.read_bytes())
    prior = json.loads(EXCEPTIONS.read_bytes())
    require(
        proof["source"] == meta["source"]
        and proof["controls"] == meta["controls"]
        and proof["checked"] == meta["checked"]
        and proof["rows"] == 612,
        "DOI controls",
    )
    approvals = unique(proof["exceptions"], lambda r: r["record"])

    def key(r):
        return r["county"], r["hios_id"]

    targets = unique(records(path), key)
    ids = {pid for _, pid in targets}
    exceptions = unique(prior["exceptions"], key)
    for p in (SITE / "NV.json", AREAS / "offerings.csv", PRICES):
        require(
            hashfile(p) == prior["hashes"][p.name], "NV federal or county input changed"
        )
    locations = json.loads((SITE / "NV.json").read_bytes())
    service = unique(
        (r for r in records(AREAS / "offerings.csv") if r["hios_id"] in ids), key
    )
    rates = unique(
        (r for r in records(PRICES) if r["hios_id"] in ids),
        lambda r: (r["hios_id"], r["area"], r["age_band"]),
    )
    require(
        service.keys() == targets.keys() == exceptions.keys()
        and len(targets) == 21
        and len(ids) == 9
        and len({c for c, _ in targets}) == 7
        and len(approvals) == 42
        and len(rates) == 9 * 51,
        "NV evidence universe",
    )
    filings = urr("NV", 2027)
    result = []
    for (county, pid), r in targets.items():
        s = service[county, pid]
        e = exceptions[county, pid]
        old_id = r["prior_id"]
        area = r["rating_area"]
        require(
            re.fullmatch(r"45142NV01[012]000[123]", pid)
            and old_id == "45142NV013" + pid[10:]
            and e["release_id"] == old_id
            and s["partial"] == "0"
            and not s["zips"]
            and area == locations[county][1]
            and all(
                s[k] == r[k] == e[k]
                for k in (
                    "state",
                    "year",
                    "issuer",
                    "network",
                    "service_area",
                    "rating_area",
                )
            ),
            "NV regional identity",
        )
        f = filings[pid]
        require(
            f["name"] == r["name"] == filings[old_id]["name"]
            and f["submission"] == filings[old_id]["submission"],
            "NV filing title",
        )
        site = SITE / "NV27" / (county + ".json")
        require(
            hashfile(site) == prior["hashes"][site.name], "NV local schedule changed"
        )
        plans = unique(json.loads(site.read_bytes())["plans"], lambda p: p["id"])
        old = plans[old_id]
        require(
            pid not in plans
            and old["issuer"] == RELEASE
            and old["metal"] == f["metal"]
            and old["rates"][area]
            == [int(rates[pid, area, b]["monthly_cents"]) for b in AGES],
            "NV release or schedule mismatch",
        )
        a, b = [approvals.pop(r[k]) for k in ("approved_record_1", "approved_record_2")]
        require(a["cells"] == b["cells"], "Conflicting DOI approvals")
        for record in (a, b):
            approval(record, r, old, locations[county][0], meta["details"])
        result.append(
            {
                **r,
                "source": meta["source"],
                "detail_page": meta["details"],
                "approval_sha": a["approval_sha256"],
                "review_sha": PIN,
                "checked": proof["checked"],
                "filing": f["submission"],
                "limits": meta["scope"],
            }
        )
    require(not approvals, "Unused DOI evidence")
    return result


def reconcile(db, records):
    offers = {
        (c, p): (issuer, carrier)
        for c, p, issuer, carrier in db.execute(
            "select county,plan,issuer,carrier from offering where state='NV'"
        )
    }
    filings = db.execute(
        "select plan,carrier,name,submission from filing where state='NV'"
    ).fetchall()
    counts = Counter(p for p, *_ in filings)
    rows = []
    for r in records:
        c = r["county"]
        pid = r["hios_id"]
        old = r["prior_id"]
        reason = None
        if offers.get((c, old)) != ("45142", RELEASE):
            reason = "missing or changed prior offering"
        elif (c, pid) in offers:
            reason = "target ID already present"
        elif any(
            counts[p] != 1 or (p, CARRIER, r["name"], r["filing"]) not in filings
            for p in (old, pid)
        ):
            reason = "ambiguous or missing filing"
        rows.append(
            (
                c,
                old,
                pid,
                "45142",
                "held" if reason else "verified",
                reason,
                json.dumps(r, sort_keys=True),
                r["network"],
                r["service_area"],
                r["rating_area"],
                int(r["age21_monthly_cents"]),
            )
        )
    return rows


def apply(db, folder):
    if not folder:
        old = db.execute(
            "select version from imported where name='nv_identity'"
        ).fetchone()
        if not old:
            return
        folder = old[0]
    path = Path(folder).resolve()
    rows = reconcile(db, checked(path))
    with db:
        db.execute(
            """create table if not exists nv_identity(county,prior_id,hios_id,issuer,status,reason,evidence,network,service_area,rating_area,age21_monthly_cents,primary key(county,prior_id),unique(county,hios_id)) without rowid"""
        )
        db.execute("delete from nv_identity")
        db.executemany("insert into nv_identity values(?,?,?,?,?,?,?,?,?,?,?)", rows)
        db.execute("replace into imported values('nv_identity',?)", (str(path),))
