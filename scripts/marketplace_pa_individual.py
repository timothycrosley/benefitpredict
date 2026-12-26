"""Private Pennsylvania comparison for the two reviewed Highmark filings."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.marketplace_newmexico_osi import AGES
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

PIN = "3a22a07f04a4b16e5ebbfd44bcba3cc0b1043f9ada38e16ec12031f2953012e6"
PERRY = "531680dbbfcff2cbf474942c238b6e7ca6290e30a12813096e3b74f1c4987626"
RATE = re.compile(
    r"(\d{5}PA\d{7})\s+Rating Area (\d)\s+Tobacco User/Non-Tobacco User\s+(0-14|64 and over|\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})"
)


def verify(audit, source):
    checks = defaultdict(list)
    for issuer, filename in [("33709", "pa.pdf"), ("79962", "hbg.pdf")]:
        path = source / filename
        require(hashfile(path) == audit["filings"][issuer]["sha256"], "PA filing drift")
        text = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
        require(
            "Individual Tobacco Rate*" in text and "Individual Rate*" in text,
            "Unrecognized columns",
        )
        for page, body in enumerate(text.split("\f"), 1):
            for pid, area, age, base, tobacco in RATE.findall(body):
                if pid not in audit["plans"]:
                    continue
                require(pid.startswith(issuer), "Wrong issuer")
                cents = [
                    int(v.replace(",", "").replace(".", "")) for v in (base, tobacco)
                ]
                require(0 < cents[0] <= cents[1], "Rate order")
                checks[pid, area].append((age, *cents, page))
    for pid, p in audit["plans"].items():
        for area, r in p["rates"].items():
            vals = checks[pid, area]
            require(
                [v[0] for v in vals] == audit["age_bands"]
                and [v[1] for v in vals] == r["monthly_cents"]
                and [v[2] for v in vals] == r["tobacco_monthly_cents"]
                and sorted({v[3] for v in vals}) == r["pages"],
                "Schedule mismatch " + pid + " " + area,
            )
    require(len(checks) == 298 and len(audit["plans"]) == 120, "Unexpected PA scope")


def build(folder, source, perry):
    require(
        hashfile(folder / "audit.json") == PIN
        and hashfile(perry / "supplement.json") == PERRY,
        "Unreviewed supplement",
    )
    audit = json.loads((folder / "audit.json").read_bytes())
    verify(audit, source)
    extra = json.loads((perry / "supplement.json").read_bytes())
    site = Path("site/us/data")
    counties = json.loads((site / "PA.json").read_bytes())
    expected = {}
    for c in counties:
        for p in json.loads((site / "PA27" / (c + ".json")).read_bytes())["plans"]:
            if p["id"] in audit["plans"]:
                expected[c, p["id"]] = p
    expected.update(
        {("42099", pid): v["plan"] for pid, v in extra.items() if pid in audit["plans"]}
    )
    payload = {}
    terms = {}
    rows = []
    for entry in audit["links"]:
        c, pid, area = entry["county"], entry["hios_id"], entry["rating_area"]
        p = expected.pop((c, pid))
        r = audit["plans"][pid]["rates"][area]
        f = audit["filings"][pid[:5]]
        name, region, *_ = counties[c]
        require(
            str(region) == area
            and p["rates"][area] == r["monthly_cents"]
            and p["links"]["County rates"]
            == f["source"] + "#page=" + str(entry["county_page"]),
            "County control mismatch",
        )
        zips = entry["zips"]
        require(bool(zips) == (entry["partial"] == "1"), "Partial coverage")
        t = None
        if p.get("benefits"):
            t = {
                "id": pid,
                "ded": p["ded"],
                "max": p["max"],
                "benefits": p["benefits"],
                "source": p["links"]["Filed benefits"],
            }
            terms[c + pid] = t
        pages = ", ".join(map(str, r["pages"]))
        payload.setdefault(c, [name, area, []])[2].append(
            [
                pid,
                p["name"],
                p["issuer"],
                p["metal"],
                pages,
                r["monthly_cents"],
                r["tobacco_monthly_cents"],
                zips,
                f["source"] + "#page=" + str(r["pages"][0]),
            ]
        )
        rows.append(
            {
                "state": "PA",
                "year": 2027,
                "county": c,
                "county_name": name,
                "plan_id": pid,
                "carrier": p["issuer"],
                "name": p["name"],
                "metal": p["metal"],
                "area": area,
                "zip_restrictions": zips,
                "source_pages": pages,
                "source_sha": f["sha256"],
                "source_url": f["source"],
                "standard_terms": json.dumps(t) if t else None,
                "base": r["monthly_cents"],
                "tobacco": r["tobacco_monthly_cents"],
            }
        )
    require(not expected and len(rows) == 1458, "Missing county rows")
    with (
        reservation(150_000_000) as root,
        duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="pa-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        for name in ("pa.pdf", "hbg.pdf"):
            shutil.copyfile(source / name, out / name)
        dest = data_directory(out / "PA") / "individual.parquet"
        d.execute(
            """copy (select * exclude(base,tobacco),unnest(?) age_band,unnest(base) monthly_cents,unnest(tobacco) tobacco_monthly_cents from (select rec.* from unnest(?) t(rec))) to ? (compression zstd)""",
            [AGES, rows, str(dest)],
        )
        require(
            d.execute(
                "select count(*),count(distinct(county,plan_id,age_band)) from read_parquet(?)",
                [str(dest)],
            ).fetchone()
            == (74358, 74358),
            "Age rows",
        )
        page = out / "index.html"
        html = Path(__file__).with_name("marketplace_individual.html").read_text()
        html = (
            html.replace("New Mexico", "Pennsylvania")
            .replace(
                "The regulator lists the same amounts for tobacco and non-tobacco use.",
                "Only Highmark Inc. and Highmark Benefits Group are included. Select the applicable tobacco category.",
            )
            .replace(
                "</form>",
                '<label>Rate<select id="tobacco"><option value="no">Non-tobacco</option><option value="yes">Tobacco</option></select></label></form>',
            )
        )
        html = re.sub(
            r"<p>Source.*?</p>",
            "<p>Source · Pennsylvania approved filings. Use the rate links to check the printed tables. Confirm address eligibility separately.</p>",
            html,
        )
        html = html.replace(
            "document.getElementById('source').href=url;",
            "const tobacco=document.getElementById('tobacco');tobacco.onchange=render;",
        )
        page.write_text(
            html.replace(
                "PLAN_DATA",
                json.dumps([payload, terms, AGES, None], separators=(",", ":")).replace(
                    "<", r"\u003c"
                ),
            )
        )
        (out / "manifest.json").write_text(
            json.dumps(
                {
                    "private": True,
                    "individual": {"PA": hashfile(dest)},
                    "web": hashfile(page),
                    "filings": audit["filings"],
                    "review": PIN,
                },
                indent=2,
            )
        )
        print(out)


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
