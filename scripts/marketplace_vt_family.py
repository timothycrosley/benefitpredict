"""Compare exact Vermont household tiers using retained exchange and issuer charts."""

import csv
import json
import re
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_federal_individual import cents
from scripts.marketplace_kentucky import unique, urr
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.national_vermont import BLUE, MVP, SILVER, SITE, premiums
from scripts.wa_storage import ROOT, data_directory, reservation

PROOF = ROOT / "reports/national-coordination/discovery/vt-dc-id-ri-v1-g3f2renk"
RAW = ROOT / "raw/national-coverage/vt-family-prj4xpa2"
FILINGS = Path(
    "/home/timothycrosley/Projects/benefitpredict/build/parity20/filings-2027.csv"
)
PINS = {
    "evidence.json": "e35233978150bba661b0f10ce9d146170f3acecedf6b7c1835efb0d375d751f6",
    "manifest.json": "75b297996a924f79463c3a8ec119f10b2e6a70a9e67603863418cf8360144147",
    "family.json": "e525aade8911611f129fe78e9d473501d83a6312d6c080b1e15583237209ca2b",
}
TIERS = {
    "individual": "Individual",
    "couple": "Couple",
    "parent": "One adult and children",
    "family": "Couple and children",
}
FIELDS = [
    "Individual Rate",
    "Couple",
    *[
        f"{group} and {count}"
        for group in ("Primary Subscriber", "Couple")
        for count in ("One Dependent", "Two Dependents", "Three Dependents")
    ],
]
EXCLUDED = "77566VT0040013"


def four(band):
    require(
        len(band) == 8
        and all(type(n) is int and n > 0 for n in band)
        and len(set(band[2:5])) == len(set(band[5:8])) == 1,
        "VT subscriber or dependent premium drift",
    )
    return [band[0], band[1], band[2], band[5]]


def title(pid, name):
    if pid.startswith("13627VT"):
        require(name.startswith("BCBSVT ") and name.endswith(" Plan"), "VT BCBS title")
        return name.removesuffix(" Plan")
    match = re.fullmatch(
        r"\[MVP VT( Plus)?( HDHP)?\] (Platinum|Gold|Silver|Bronze) (\d+)", name
    )
    require(pid.startswith("77566VT") and match, "VT MVP title")
    plus, hdhp, metal, num = match.groups()
    return f"MVP VT{plus or ''} {metal} {num}{hdhp or ''}"


def scope(r):
    require(
        r["Age"] == "Family-Tier Rates"
        and r["Rating Area ID"] == "Rating Area 1"
        and r["Market Coverage"] == "Individual"
        and not r["Tobacco"]
        and not r["Individual Tobacco Rate"]
        and r["Rate Effective Date"] == "2027-01-01"
        and r["Rate Expiration Date"] == "2027-12-31"
        and r["HIOS Issuer ID"] == r["Plan ID"][:5],
        "VT household rate scope",
    )
    return [cents(r[k]) for k in FIELDS]


def prepare():
    for file, digest in PINS.items():
        require(hashfile(PROOF / file) == digest, "VT independent evidence drift")
    require(
        __debug__
        and hashfile(RAW / "requests.jsonl")
        == "8f94f88301a2e2155338f913504c54746a7576291fe3d17e547015b87c2f4b71",
        "VT issuer log",
    )
    documents = [
        json.loads(line) for line in (RAW / "requests.jsonl").read_text().splitlines()
    ]
    for r, url in zip(documents, [BLUE, MVP], strict=True):
        require(
            r["url"] == url and hashfile(RAW / r["name"]) == r["sha256"],
            "VT issuer source",
        )
    # The importer discards direct-sale Silver. Four MVP columns use the
    # reviewed Vermont Health Connect Silver schedule instead of the placemat.
    charts = premiums(RAW)
    proof = json.loads((PROOF / "evidence.json").read_bytes())["VT"]
    manifest = json.loads((PROOF / "manifest.json").read_bytes())
    rates = unique(
        (
            r
            for r in json.loads((PROOF / "family.json").read_bytes())
            if r["Plan ID"][5:7] == "VT"
        ),
        lambda r: r["Plan ID"],
    )
    require(
        proof["fields"] == FIELDS and hashfile(FILINGS) == manifest["filings_sha256"],
        "VT family controls",
    )
    with FILINGS.open(newline="") as f:
        filings = unique(
            (
                r
                for r in csv.DictReader(f)
                if r["state"] == "VT" and r["year"] == "2027"
            ),
            lambda r: r["hios_id"],
        )
    federal = urr("VT", 2027)
    require(
        len(rates) == 27 and rates.keys() == proof["links"].keys() == filings.keys(),
        "VT rate universe",
    )
    index = SITE / "data/VT.json"
    require(
        hashfile(index)
        == "05e9d4731445fab173ffbd8eed2bc76021996c4101faef7ffe84ea37469224ea",
        "VT county index",
    )
    locations = json.loads(index.read_bytes())
    require(
        len(locations) == 14 and sorted(locations) == proof["existing_counties"],
        "VT geography",
    )
    rows, data = [], {}
    for c, (county, area, *_) in locations.items():
        path = SITE / "data/VT27" / (c + ".json")
        digest = hashfile(path)
        require(
            area == "1"
            and digest
            == proof["source_hashes"][str(path.relative_to(SITE.parents[1]))],
            "VT county catalog",
        )
        doc = json.loads(path.read_bytes())
        plans = unique(doc["plans"], lambda p: p["id"])
        matches = unique(doc["plans"], lambda p: tuple(p["rates"]["1"]))
        require(
            doc["year"] == 2027 and len(plans) == len(charts) == 26, "VT family roster"
        )
        payload = []
        data[c] = [county, area, payload]
        for pid, r in rates.items():
            a = manifest["preliminary"][pid]
            link = proof["links"][pid]
            filing = filings[pid]
            band = scope(r)
            require(
                link["cents"] == band
                and link["source_line"] == r["source_line"]
                and link["shard"] == r["shard"]
                and link["title"] == a["Plan Marketing Name"]
                and a["HIOS Plan ID"] == pid
                and a["Plan Published Indicator"] == "Yes"
                and a["Life Cycle Status Name"]
                == ("Published" if pid.startswith("13627VT") else "System Validated")
                and a["Plan Effective Date"] == "2027-01-01"
                and a["Plan Expiration Date"] == "2027-12-31"
                and a["Market Coverage"] == "Individual"
                and a["Dental Only Plan"] == "No"
                and a["Network ID"] == "VTN001"
                and a["Service Area ID"] == "VTS001"
                and a[r"QHP\Non QHP"] == "Both"
                and filing["submission"] == federal[pid]["submission"],
                "VT HIOS evidence",
            )
            if pid == EXCLUDED:
                require(
                    not link["local_id"]
                    and not filing["base_calculator_id"]
                    and tuple(band) not in matches
                    and a["Level of Coverage"] == "Catastrophic",
                    "Review VT catastrophic",
                )
                continue
            p = matches[tuple(band)]
            local = p["id"]
            n = int(local[-2:]) - 1
            require(
                plans.pop(local) == p
                and local == link["local_id"] == filing["base_calculator_id"]
                and charts[n] == band
                and p["name"] == title(pid, link["title"])
                and p["metal"]
                == a["Level of Coverage"].removeprefix("Expanded ")
                == filing["metal"]
                == federal[pid]["metal"]
                and p["issuer"]
                == (
                    "Blue Cross and Blue Shield of Vermont"
                    if pid.startswith("13627VT")
                    else "MVP Health Care"
                ),
                "VT catalog and issuer mismatch",
            )
            inherited = n - 13 in SILVER
            url = (
                p["links"]["Marketplace rates"]
                if inherited
                else p["links"]["Plan comparison"]
            )
            source = digest if inherited else documents[int(n >= 13)]["sha256"]
            amounts = four(band)
            payload.append(
                [pid, p["name"], p["issuer"], p["metal"], "1", amounts, None, None, url]
            )
            for tier, value in zip(TIERS, amounts, strict=True):
                rows.append(
                    {
                        "state": "VT",
                        "year": 2027,
                        "county": c,
                        "county_name": county,
                        "area": "1",
                        "plan_id": pid,
                        "original_id": local,
                        "name": p["name"],
                        "carrier": p["issuer"],
                        "metal": p["metal"],
                        "source_url": url,
                        "cms_status": a["Life Cycle Status Name"],
                        "source_sha": source,
                        "source_basis": "Retained VHC exchange Silver catalog"
                        if inherited
                        else "Issuer exchange chart",
                        "tier": tier,
                        "monthly_cents": value,
                    }
                )
        require(not plans, "Missing Vermont schedule")
    return rows, data, documents


def browser(data):
    html = Path(__file__).with_name("marketplace_individual.html").read_text()
    for old, new in [
        (
            "New Mexico Office of Superintendent of Insurance 2027 workbook",
            "Vermont Health Connect 2027 plan summaries",
        ),
        ("New Mexico individual premiums", "Vermont household premiums"),
        ("New Mexico · Individual premiums", "Vermont · Household premiums"),
        (
            "Compare one person’s gross monthly premium before subsidies. The regulator lists the same amounts for tobacco and non-tobacco use.",
            "Compare total monthly premiums before subsidies for the selected household. Catastrophic plans are excluded. Age and tobacco adjustments are unavailable.",
        ),
        ("Age band", "Household"),
        ("age.value='40'", "age.value='Individual'"),
        (" · Rate pages ", " · Rating area "),
        ("rating area and source column", "rating area and rate chart"),
        (
            "PLAN_DATA",
            json.dumps(
                [
                    data,
                    {},
                    list(TIERS.values()),
                    "https://info.healthconnect.vermont.gov/compare-plans/qualified-health-plans/summaries-benefits-and-coverage/2027-sbcs",
                ],
                separators=(",", ":"),
            ).replace("<", r"\u003c"),
        ),
    ]:
        require(old in html, "Vermont template drift")
        html = html.replace(old, new)
    return html


def build():
    rows, data, documents = prepare()
    text = browser(data)
    with (
        reservation(25_000_000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="vt-family-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        dest = data_directory(out / "VT") / "family.parquet"
        db.execute(
            "copy (select rec.* from unnest(?) t(rec)) to ? (compression zstd)",
            [rows, str(dest)],
        )
        require(
            db.execute(
                """select count(*),count(distinct(county,plan_id,tier)), count(distinct(plan_id,tier,monthly_cents))
            from read_parquet(?)""",
                [str(dest)],
            ).fetchone()
            == (1456, 1456, 104),
            "VT output coverage",
        )
        web = out / "index.html"
        web.write_text(text)
        meta = {
            "private": True,
            "family": {"VT": hashfile(dest)},
            "tiers": list(TIERS),
            "web": hashfile(web),
            "plans": 26,
            "listings": 364,
            "counties": 14,
            "tier_rows": 1456,
            "documents": documents,
            "identity_inputs": PINS,
            "scope": "Vermont 2027 individual exchange household totals. No age scaling, tobacco inference, provider participation or subsidy. Four MVP Silver products use the retained exchange chart figures. Exclude both catastrophic plans.",
            "holds": [
                {
                    "url": "https://info.healthconnect.vermont.gov/robots.txt",
                    "status": 403,
                    "checked": "2026-12-25T10:42:17Z",
                    "category": "access restriction",
                    "impact": "No fresh Vermont Health Connect Silver chart. Four MVP Silver products verified against retained catalog and CMS family fields.",
                }
            ],
        }
        (out / "manifest.json").write_text(json.dumps(meta, indent=2))
        print(out)


if __name__ == "__main__":
    build()
