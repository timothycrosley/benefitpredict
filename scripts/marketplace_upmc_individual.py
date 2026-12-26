"""Private UPMC Health Network 2027 individual age and tobacco schedules."""

import csv
import json
import re
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.marketplace_pa_individual import AGES, PERRY, RATE
from scripts.national_pa import US, matrix, schedules
from scripts.national_release import hashfile
from scripts.national_upmc import GUIDE
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

FILE = ROOT / "raw/parity20/sbc-705e8fc80b45f122"
DIGEST = "94bcbc6c5bdf9598452ec1af25d9bb7776fd0baa0a1e3fb7dfecdccfcd330cd6"
SOURCE = ROOT / "reports/national-coordination/discovery/pa-pricing-v1-itv3g_27"
EXTRA = ROOT / "staging/national-coverage/pa-perry-njuvp4qd/supplement.json"
PINS = {
    FILE: DIGEST,
    EXTRA: PERRY,
    SOURCE
    / "manifest.json": "5e0707d3bc3f22b1650be025ee5233f91b1190d956dc5b40b0a08575a97c2941",
    SOURCE
    / "opportunities.csv": "d6504d23e19ff66b91149e292b34f2ce7f70c4b09bd78c44c2a01ac296ab98e5",
}
BANDS = [*AGES[:-1], "64 and over"]


def schedule(values):
    require([r[0] for r in values] == BANDS, "Incomplete or unordered age schedule")
    require(all(0 < b <= t for _, b, t, _ in values), "Invalid rate order")
    base = [v[1] for v in values]
    tobacco = [v[2] for v in values]
    require(base == sorted(base) and tobacco == sorted(tobacco), "Non-monotonic rates")
    return {
        "monthly_cents": base,
        "tobacco_monthly_cents": tobacco,
        "pages": sorted({v[3] for v in values}),
    }


def tables(parts):
    header = " ".join(parts[87].split())
    require(
        "UPMC-134917492" in parts[0]
        and "approved for this insurer is 9.73%" in parts[2]
        and all(
            s in header
            for s in [
                "HIOS Issuer ID* 16481",
                "Rate Effective Date* 1/1/2027",
                "Rate Expiration Date* 12/31/2027",
                "Rating Method* Age-Based Rates",
                "Age* Individual Rate* Individual Tobacco Rate*",
            ]
        ),
        "Decision or columns changed",
    )
    found = defaultdict(list)
    for page, text in enumerate(parts, 1):
        for pid, area, age, base, tobacco in RATE.findall(text):
            require(
                88 <= page <= 168 and pid.startswith("16481PA"), "Unexpected source"
            )
            b, t = [int(v.replace(",", "").replace(".", "")) for v in (base, tobacco)]
            found[pid, area].append((age, b, t, page))
    require(
        len(found) == 206 and len({p for p, _ in found}) == 65,
        "Unexpected filing scope",
    )
    return {key: schedule(values) for key, values in found.items()}


def audit():
    for path, digest in PINS.items():
        require(hashfile(path) == digest, f"Changed source {path}")
    manifest = json.loads((SOURCE / "manifest.json").read_bytes())
    url = manifest["filing"]
    require(manifest["filing_sha"] == DIGEST, "Wrong decision")
    with (SOURCE / "opportunities.csv").open() as f:
        offers = list(csv.DictReader(f))
    index = {(v["county"], v["hios_id"]): v for v in offers}
    require(len(offers) == len(index) == 798, "Duplicated offer")
    raw = subprocess.check_output(["pdftotext", "-layout", FILE, "-"], text=True)
    parts = raw.split("\f")
    rates = tables(parts)
    data = US / "data"
    counties = json.loads((data / "PA.json").read_bytes())
    names = {
        n.removesuffix(" County").lower(): (f, a) for f, (n, a, _) in counties.items()
    }
    catalog = {}
    for c in counties:
        docs = json.loads((data / "PA27" / f"{c}.json").read_bytes())
        require(docs["year"] == 2027, "Wrong catalog year")
        for p in docs["plans"]:
            if p["id"].startswith("16481PA"):
                require((c, p["id"]) not in catalog, "Duplicate catalog entry")
                catalog[c, p["id"]] = p
    require(len(catalog) == 792, "Unexpected baseline")
    for pid, v in json.loads(EXTRA.read_bytes()).items():
        if pid.startswith("16481PA"):
            require(
                v["page"] == 70
                and v["county"] == "42099"
                and v["plan"]["id"] == pid
                and ("42099", pid) not in catalog,
                "Perry overlap",
            )
            catalog["42099", pid] = v["plan"]
    rows = []
    plans = {}
    links = []
    for p, c, a, band, page in matrix(FILE, "upmchn", parts, names, schedules(raw)):
        pid = p["id"]
        item = catalog.pop((c, pid))
        entry = index.pop((c, pid))
        r = rates[pid, a]
        require(
            band == r["monthly_cents"] == item["rates"][a]
            and all(p[k] == item[k] for k in ("id", "name", "issuer", "type", "metal"))
            and item["links"]["County rates"] == url + "#page=" + str(page),
            "County price or metadata conflict " + pid,
        )
        require(
            entry["partial"] == "0"
            and not entry["zips"]
            and entry["rating_area"] == a
            and entry["year"] == "2027"
            and entry["issuer"] == "16481"
            and entry["state"] == "PA",
            "County coverage mismatch",
        )
        if c == "42099":
            require(
                band[7] == manifest["perry_age21_cents"][pid], "Missing Perry control"
            )
        plan = plans.setdefault(
            pid,
            {
                "rates": {},
                "name": p["name"],
                "network": entry["network"],
                "service_area": entry["service_area"],
            },
        )
        require(
            plan["network"] == entry["network"]
            and plan["service_area"] == entry["service_area"],
            "Area mismatch",
        )
        plan["rates"][a] = r
        links.append(
            {
                k: entry[k]
                for k in (
                    "state",
                    "year",
                    "county",
                    "issuer",
                    "hios_id",
                    "network",
                    "service_area",
                    "partial",
                    "zips",
                    "rating_area",
                )
            }
            | {"age21_cents": band[7], "county_page": page}
        )
        terms = {
            "id": pid,
            "benefits": item["benefits"],
            "ded": item["ded"],
            "max": item["max"],
            "source": item["links"]["UPMC plan guide"],
            "guide_page": item["guidePage"],
            "filing": item["links"].get("Filed benefits"),
        }
        require(
            terms["benefits"]
            and terms["source"] == GUIDE
            and 22 <= terms["guide_page"] <= 27
            and (
                terms["filing"].startswith(url + "#page=")
                if terms["filing"]
                else pid == "16481PA0120038"
            ),
            "Missing standard terms",
        )
        rows.append(
            {
                "state": "PA",
                "year": 2027,
                "county": c,
                "county_name": counties[c][0],
                "plan_id": pid,
                "carrier": p["issuer"],
                "name": p["name"],
                "metal": p["metal"],
                "area": a,
                "zip_restrictions": "",
                "source_pages": ", ".join(map(str, r["pages"])),
                "source_sha": DIGEST,
                "source_url": url,
                "standard_terms": json.dumps(terms),
                "base": band,
                "tobacco": r["tobacco_monthly_cents"],
            }
        )
    require(
        not index
        and not catalog
        and len(plans) == 51
        and len(rows) == 798
        and sum(len(p["rates"]) for p in plans.values()) == 162,
        "Incomplete listings",
    )
    return {
        "age_bands": BANDS,
        "links": links,
        "plans": plans,
        "filings": {
            "16481": {
                "sha256": DIGEST,
                "source": url,
                "network_page": 67,
                "approval_page": 3,
            }
        },
    }, rows


def comparison(rows, *, combined=False):
    data = {}
    terms = {}
    for r in rows:
        c, pid = r["county"], r["plan_id"]
        link = r["source_url"] + "#page=" + r["source_pages"].split(",")[0]
        data.setdefault(c, [r["county_name"], r["area"], []])[2].append(
            [
                pid,
                r["name"],
                r["carrier"],
                r["metal"],
                r["source_pages"],
                r["base"],
                r["tobacco"],
                r.get("zip_restrictions", ""),
                link,
            ]
        )
        if r["standard_terms"]:
            terms[c + pid] = json.loads(r["standard_terms"])
    template = Path(__file__).with_name("marketplace_individual.html").read_text()
    html = (
        template.replace("New Mexico", "Pennsylvania")
        .replace(
            "The regulator lists the same amounts for tobacco and non-tobacco use.",
            "Only UPMC Health Network plans are included. Select the applicable tobacco category. Catastrophic plan eligibility is restricted.",
        )
        .replace(
            "</form>",
            '<label>Rate<select id="tobacco"><option value="no">Non-tobacco</option><option value="yes">Tobacco</option></select></label></form>',
        )
        .replace(
            "document.getElementById('source').href=url;",
            "document.getElementById('tobacco').onchange=render;",
        )
        .replace(
            "rateLink?'Filed benefits':'Issuer benefit summary'",
            "'Issuer guide, page '+terms.guide_page",
        )
    )
    html = re.sub(
        "<p>Source.*?</p>",
        "<p>Source · Pennsylvania Insurance Department approval UPMC-134917492. Confirm eligibility and benefit variants with the exchange.</p>",
        html,
    )
    require(
        html.count("PLAN_DATA") == 1
        and "Issuer guide, page" in html
        and "Office of Superintendent" not in html,
        "Comparison template",
    )
    if combined:
        html = (
            html.replace(
                "Only UPMC Health Network plans are included.",
                "Only the carriers listed below are included. This comparison covers part of the market.",
            )
            .replace(
                "Pennsylvania Insurance Department approval UPMC-134917492",
                "Pennsylvania Insurance Department rate approvals",
            )
            .replace(
                "'Issuer guide, page '+terms.guide_page",
                "terms.guide_page?'Issuer guide, page '+terms.guide_page:'Benefit source'",
            )
        )
    return html.replace(
        "PLAN_DATA",
        json.dumps([data, terms, AGES, None], separators=(",", ":")).replace(
            "<", r"\u003c"
        ),
    )


def build():
    proof, rows = audit()
    html = comparison(rows)
    expected = {
        (r["county"], r["plan_id"], age): (base, tobacco)
        for r in rows
        for age, base, tobacco in zip(AGES, r["base"], r["tobacco"], strict=True)
    }
    require(
        len(expected) == 40698 and sum(x != y for x, y in expected.values()) == 35112,
        "Missing premium bands",
    )
    with (
        reservation(70000000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "400MB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        folder = Path(
            tempfile.mkdtemp(
                prefix="pa-upmc-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        output = data_directory(folder / "PA") / "individual.parquet"
        db.execute(
            """copy (select * exclude(base,tobacco),unnest(?) age_band,unnest(base) monthly_cents,unnest(tobacco) tobacco_monthly_cents from (select rec.* from unnest(?) t(rec))) to ? (compression zstd)""",
            [AGES, rows, str(output)],
        )
        for county, pid, age, b, t in db.execute(
            "select county,plan_id,age_band,monthly_cents,tobacco_monthly_cents from read_parquet(?)",
            [str(output)],
        ).fetchall():
            require(expected.pop((county, pid, age)) == (b, t), "Readback mismatch")
        require(not expected, "Missing output")
        (folder / "index.html").write_text(html)
        (folder / "audit.json").write_text(json.dumps(proof, sort_keys=True))
        manifest = {
            "private": True,
            "individual": {"PA": hashfile(output)},
            "web": hashfile(folder / "index.html"),
            "filings": proof["filings"],
            "review": hashfile(folder / "audit.json"),
            "inputs": {str(k): v for k, v in PINS.items()},
            "listings": 798,
            "age_rows": 40698,
            "separate_amounts": 35112,
        }
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2))
        return folder


if __name__ == "__main__":
    out = build()
    print(out, hashfile(out / "manifest.json"))
