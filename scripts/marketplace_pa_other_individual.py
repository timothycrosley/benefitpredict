"""Private Pennsylvania schedules outside the Highmark and UPMC Health Network reviews.

One quote per county, exchange plan, and exact age band. County evidence
does not establish household eligibility. No off-exchange-only schedules.
"""

import csv
import hashlib
import json
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.marketplace_pa_individual import AGES, RATE
from scripts.marketplace_upmc_individual import comparison, schedule
from scripts.national_pa import US, matrix, schedules
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

# Decision key, approved PDF digest, listing/plan/schedule counts, header page, approval.
SPECS = {
    "15983": [
        "ah",
        "aefa05c914343b629a4759a88a35bcc912709101e164ee91ebee45a122784ae4",
        312,
        8,
        72,
        118,
        "35.13%",
    ],
    "19702": [
        "pic",
        "9107af7de114cc139360dc78eadc08f6f805749225286f607c229e86e2f87a59",
        72,
        8,
        24,
        86,
        "18.82%",
    ],
    "22444": [
        "ghp",
        "974a5d71d58cdc1d148db8b49100e5542b510941461d5da2df11376a317911ec",
        502,
        50,
        95,
        92,
        "8.57%",
    ],
    "31609": [
        "qcc",
        "8b3eec9d287d70e8d8d008e4a8de3ed04b98b9cf94a4e99163fa1a6da1961ef2",
        60,
        12,
        12,
        52,
        "21.31%",
    ],
    "33871": [
        "khpe",
        "fbbe6aa3e9323187cef3f6498ee194761414f1c64950b5875f1794a950576e9e",
        55,
        11,
        11,
        50,
        "15.95%",
    ],
    "45127": [
        "caac",
        "e5be17ed805b73472f63814fbaadd3304a070df553bb94da468d4729b495e93f",
        207,
        25,
        51,
        108,
        "14.78%",
    ],
    "52899": [
        "upmchp",
        "77878fa3950083e0e850a8eddd5f927391f53f00ff3d9eb2d792e986db993179",
        10,
        5,
        10,
        67,
        "13.48%",
    ],
    "75729": [
        "gqo",
        "76c59b19205e8de9949cd12e3a6183211f77202e8f3c5b1c830c120a597c59b3",
        176,
        16,
        32,
        91,
        "10.65%",
    ],
    "93909": [
        "hpp",
        "1271ec8c335c5b8122ee94b97481e105e05603ed1fa245ca8f8ee92c96ea5437",
        72,
        8,
        24,
        88,
        "18.35%",
    ],
    "98517": [
        "oscar",
        "ee46f8c156842d0f5964ef0a3d2bcc417d9730a6f23051e1b1b3b9d0bdf32d6d",
        156,
        12,
        48,
        87,
        "1.39%",
    ],
}
RETAINED = {"22444", "75729", "45127", "52899"}
STATE_ONLY = RETAINED - {"52899"}
RBIS = ROOT / "reports/national-coordination/discovery/rbis-areas-v1-d03wgqdy"
CACHED = ROOT / "raw/national-coverage/pa-issuer-2027"
DECISIONS = "https://www.pa.gov/content/dam/copapwp-pagov/en/insurance/documents/posted-filings-reports-orders/aca-health-rate-filings/plan-year-2027/individual-market/"


def sources(issuer):
    key, digest, *_ = SPECS[issuer]
    url = DECISIONS + key + "-rate-change-decision-indv-mkt.pdf"
    if issuer in RETAINED:
        path = (
            ROOT
            / "raw/parity20"
            / ("sbc-" + hashlib.sha256(url.encode()).hexdigest()[:16])
        )
        date = None
    else:
        path = CACHED / (issuer + ".pdf")
        receipt = json.loads(path.with_suffix(".json").read_bytes())
        require(
            receipt["http"] == 200
            and receipt["url"] == url
            and receipt["sha256"] == digest,
            "Receipt mismatch",
        )
        date = receipt["retrieved"]
    require(hashfile(path) == digest, "Filing drift")
    return path, {
        "source": url,
        "sha256": digest,
        "retrieved": date,
        "retained_mtime": path.stat().st_mtime,
        "path": str(path),
        "approval_page": 3,
    }


def plan_finder():
    control = RBIS / "manifest.json"
    require(
        hashfile(control)
        == "f3db83fcf7e7cf93e55ba9a2442ac992d51e2eb714038da09852d79363bf65b4",
        "Area source drift",
    )
    pins = json.loads(control.read_bytes())["files"]

    def load(file):
        require(hashfile(RBIS / file) == pins[file], "Area input changed")
        with (RBIS / file).open() as data:
            return [
                r
                for r in csv.DictReader(data)
                if r["state"] == "PA" and r["issuer"] in SPECS
            ]

    plans = load("plans.csv")
    byid = {r["hios_id"]: r for r in plans}
    offers = load("offerings.csv")
    keys = {}
    for r in offers:
        p = byid[r["hios_id"]]
        require(
            all(p[k] == r[k] for k in ("issuer", "year", "service_area", "network"))
            and p["year"] == "2027"
            and p["published"] == "Yes"
            and p["product"] == p["hios_id"][:10]
            and p["exchange"] in ("Both", "On the Exchange")
            and p["effective"] == "2027-01-01"
            and p["expiration"] == "2027-12-31"
            and r["partial"] == "0"
            and not r["zips"],
            "Area scope",
        )
        keys[r["county"], r["hios_id"]] = r
    require(
        len(plans) == len(byid)
        and len(keys) == len(offers) == 737
        and {r["issuer"] for r in offers} == SPECS.keys() - STATE_ONLY,
        "Duplicate or missing exchange input",
    )
    return keys


def check_name(key, printed, catalog):
    if printed == catalog:
        return True
    # The county exhibit clips a prefix of Jefferson's issuer name on several rows.
    return (
        key in ("hpp", "pic")
        and catalog.startswith("Jefferson Health Plans + ")
        and printed.startswith(("efferson ", "fferson ", "erson ", "rson "))
        and catalog.endswith(printed)
    )


def extract(issuer, header, layout, raw, keys):
    year = "27" if issuer == "98517" else "2027"
    columns = f"HIOS Issuer ID* {issuer} Rate Effective Date* 1/1/{year} Rate Expiration Date* 12/31/{year} Rating Method* Age-Based Rates Plan ID* Rating Area ID* Tobacco* Age* Individual Rate* Individual Tobacco Rate*"
    require(
        columns in " ".join(layout[header - 1].split()),
        "Unverified age or tobacco columns " + issuer,
    )
    bykey = defaultdict(list)
    for i, page in enumerate(raw, 1):
        if issuer == "98517":
            page = page.replace("Ratng Area", "Rating Area")
        for pid, area, age, base, tobacco in RATE.findall(page):
            if (pid, area) not in keys:
                continue
            require(
                i >= header and pid.startswith(issuer + "PA"), "Unexpected rate table"
            )
            b, t = [int(v.replace(",", "").replace(".", "")) for v in (base, tobacco)]
            bykey[pid, area].append((age, b, t, i))
    require(bykey.keys() == keys, "Unmatched rate schedule " + issuer)
    return {k: schedule(v) for k, v in bykey.items()}


def catalogue():
    counties = json.loads((US / "data/PA.json").read_bytes())
    docs = {}
    for c in counties:
        record = json.loads((US / "data/PA27" / (c + ".json")).read_bytes())
        require(record["year"] == 2027, "Wrong year")
        for r in record["plans"]:
            if r["id"][:5] in SPECS:
                require((c, r["id"]) not in docs, "Duplicate listing")
                docs[c, r["id"]] = r
    return counties, docs


STANDARD = {
    "45127PA002" + s for s in ("0008", "0013", "0020", "0026", "0028", "0031", "0046")
}
ADVANCE = {"45127PA002" + s for s in ("0047", "0050", "0051", "0052", "0054", "0057")}


def lancaster_guard(layout, entries):
    """A price printed in the county matrix cannot override a service exclusion."""
    cells = {
        p["id"]
        for p, c, area, band, page in entries
        if c == "42071" and area == "7" and page == 83
    }
    require(cells == STANDARD | ADVANCE, "Re-review Lancaster county cells")
    for pid in cells:
        (line,) = [
            " ".join(v.split()) for v in layout[49].splitlines() if pid + "01" in v
        ]
        (summary,) = [" ".join(v.split()) for v in layout[81].splitlines() if pid in v]
        require("On Exchange" in line and "On/Off" in summary, "Unexpected market")
        if pid in STANDARD:
            require(
                "All (excluding Lancaster)" in line
                and summary.endswith("PPO 6,7,9 All"),
                "Re-review PPO exclusion",
            )
        else:
            require(
                "Advance PPO" in line
                and "Combined Lancaster" in line
                and summary.endswith("Advance PPO 7 Lancaster")
                and {c for p, c, *_ in entries if p["id"] == pid} == {"42071"},
                "Re-review Advance geography",
            )
    return {("42071", pid) for pid in STANDARD}


def audit():
    counties, docs = catalogue()
    names = {
        n.removesuffix(" County").lower(): (f, a) for f, (n, a, _) in counties.items()
    }
    controls = plan_finder()
    filings = {}
    rows = []
    links = []
    for issuer, (key, digest, n, plans, tables, header, pct) in SPECS.items():
        path, f = sources(issuer)
        filings[issuer] = f
        f.update(
            approval=pct,
            header_page=header,
            tables=tables,
            listings=n,
            plans=plans,
            county_evidence="PA filing only"
            if issuer in STATE_ONLY
            else "PA filing and preliminary Plan Finder",
        )

        def read(mode, path=path):
            return subprocess.check_output(["pdftotext", mode, path, "-"], text=True)

        text = read("-layout")
        layout = text.split("\f")
        require(
            f"approved for this insurer is {pct}" in layout[2],
            "Missing approval " + issuer,
        )
        # Layout controls the county exhibit. Raw order preserves age cells that
        # layout places on a separate line below the corresponding dollar amounts.
        entries = list(matrix(path, key, layout, names, schedules(text)))
        keys = {(p["id"], a) for p, c, a, b, page in entries}
        require(
            len(entries) == n
            and len(keys) == tables
            and len({pid for pid, _ in keys}) == plans,
            "Unexpected exchange scope",
        )
        rates = extract(issuer, header, layout, read("-raw").split("\f"), keys)
        held = lancaster_guard(layout, entries) if issuer == "45127" else set()
        if held:
            f.update(
                listings=n - len(held),
                excluded_county="42071",
                excluded_ids=sorted(STANDARD),
                scope_reason="Page 50 excludes Lancaster despite broader summary page 82 and rate matrix page 83. Advance PPO remains Lancaster-only.",
            )
        for p, c, a, band, page in entries:
            pid = p["id"]
            item = docs.pop((c, pid))
            r = rates[pid, a]
            require(
                all(item[k] == p[k] for k in ("issuer", "type", "metal"))
                and check_name(key, p["name"], item["name"]),
                "Plan metadata mismatch " + pid,
            )
            require(
                counties[c][1] == a
                and band == r["monthly_cents"] == item["rates"][a]
                and item["links"]["County rates"] == f["source"] + "#page=" + str(page),
                "County control mismatch " + pid,
            )
            if (c, pid) in held:
                continue
            if issuer not in STATE_ONLY:
                require(
                    controls.pop((c, pid))["rating_area"] == a, "Plan Finder mismatch"
                )
            src = item["links"].get("Summary of benefits") or item["links"].get(
                "Filed benefits"
            )
            require(
                src and src.startswith("https://") and item["benefits"],
                "Missing standard benefit evidence",
            )
            terms = {
                "id": pid,
                "ded": item["ded"],
                "max": item["max"],
                "benefits": item["benefits"],
                "source": src,
            }
            links.append(
                {
                    "county": c,
                    "plan_id": pid,
                    "area": a,
                    "county_page": page,
                    "age21_cents": band[7],
                    "pages": r["pages"],
                    "printed_name": p["name"],
                }
            )
            rows.append(
                {
                    "state": "PA",
                    "year": 2027,
                    "county": c,
                    "county_name": counties[c][0],
                    "plan_id": pid,
                    "carrier": p["issuer"],
                    "name": item["name"],
                    "metal": p["metal"],
                    "area": a,
                    "zip_restrictions": "",
                    "source_pages": ", ".join(map(str, r["pages"])),
                    "source_sha": digest,
                    "source_url": f["source"],
                    "standard_terms": json.dumps(terms),
                    "base": band,
                    "tobacco": r["tobacco_monthly_cents"],
                }
            )
    require(not controls and not docs and len(rows) == 1615, "Incomplete scope")
    return filings, links, rows


def build():
    filings, links, rows = audit()
    expected = {
        (r["county"], r["plan_id"], a): (b, t)
        for r in rows
        for a, b, t in zip(AGES, r["base"], r["tobacco"], strict=True)
    }
    count = len(expected)
    differing = sum(b != t for b, t in expected.values())
    require(count == 82365, "Missing age bands")
    html = comparison(rows, combined=True)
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
                prefix="pa-other-individual-",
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
            require(expected.pop((county, pid, age)) == (b, t), "Age premium mismatch")
        require(not expected, "Missing schedule")
        (folder / "index.html").write_text(html)
        (folder / "links.json").write_text(json.dumps(links, sort_keys=True))
        manifest = {
            "private": True,
            "individual": {"PA": hashfile(output)},
            "web": hashfile(folder / "index.html"),
            "filings": filings,
            "review": hashfile(folder / "links.json"),
            "preliminary_area_manifest": hashfile(RBIS / "manifest.json"),
            "listings": 1615,
            "age_rows": count,
            "separate_amounts": differing,
            "limitations": "County rates do not establish ZIP or address eligibility. No Plan Finder control for 22444, 45127 or 75729. Capital exhibit includes overflow cells. Oscar age-21 exhibit can differ by up to two cents. Exact age schedules control.",
        }
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2))
        return folder


if __name__ == "__main__":
    out = build()
    print(out, hashfile(out / "manifest.json"))
