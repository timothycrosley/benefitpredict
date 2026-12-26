"""Additional Illinois listings with issuer-specific geography, no price transfers."""

import html
import json
import re
from collections import Counter
from pathlib import Path

import duckdb

from scripts.marketplace_basket import geography
from scripts.marketplace_il_areas import AREAS, CARRIERS, OSCAR, PIN
from scripts.marketplace_illinois_areas import (
    COUNTIES,
    PINS_IL,
    STATE,
    current,
    pdf,
    roster,
)
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

LABEL = "IL issuer scope validated against 2027 county records, price unverified"
FORMS = ROOT / "staging/national-coverage/il-oscar-evidence-c0g21wms"
BLUE = ROOT / "raw/national-coverage/il-compare-zgdijz_7"
BLUE_SHA = "a25dd7b43284ea0783820f2195af39572f74921d4bb91404d7f04199fde8187c"
OSCAR_NAMES = {
    "11574IL0010050": ("Bronze Classic", "Bronze Classic (Choice)"),
    "11574IL0010052": ("Silver Classic", "Silver Classic Rx (Choice)"),
    "11574IL0010053": ("Gold Classic", "Gold Classic Rx (Choice)"),
    "11574IL0010057": ("Gold Simple", "Gold Simple (Choice)"),
    "11574IL0020052": ("Silver Classic (Select)", "Silver Classic Rx (Select)"),
    "11574IL0020053": ("Gold Classic (Select)", "Gold Classic Rx (Select)"),
    "11574IL0020057": (
        "Buena Salud Plateado 4360",
        "Buena Salud Plateado 4360 (Select)",
    ),
}
DIRECT = {"17031": "ILS018", "17043": "ILS038", "17089": "ILS038", "17097": "ILS022"}


def oscar_title(pid, filing, current_name, page):
    old, new = OSCAR_NAMES[pid]
    url = f"https://d3ul0st9g52g6o.cloudfront.net/2027/IL/sbc/2027_{pid}01.pdf"
    idx = page.find('href="' + url + '"')
    context = page[max(0, idx - 600) : idx]
    titles = re.findall(r"<h3[^>]*>([^<]+)</h3>", context)
    require(
        idx >= 0
        and titles
        and titles[-1] == new
        and filing == old
        and current_name.casefold() == new.casefold()
        and "On Exchange Summary of Benefits and Coverage (SBC)"
        in context.split("</h3>")[-1],
        "Oscar title or exchange conflict",
    )
    return new


def direct_scope(raw):
    text = " ".join(
        re.sub(r"<[^>]*>", " ", html.unescape(raw)).replace("\\r\\n", " ").split()
    )
    require(
        "Compare BCBSIL's 2027 ACA Plans" in raw.replace("&#39;", "'")
        and "BlueCare Direct SM Cook, Dupage, Kane, Kankakee and Lake Counties" in text,
        "BlueCare counties changed",
    )
    # Kankakee lacks both an approved area intersection and preliminary CMS scope.
    return DIRECT.copy()


def review(folder):
    require(
        hashfile(folder / "review.json") == PIN
        and hashfile(AREAS / "illinois.json") == OSCAR,
        "Review drift",
    )
    audit = json.loads((folder / "review.json").read_bytes())
    oscar = json.loads((AREAS / "illinois.json").read_bytes())
    for f in [COUNTIES, AREAS / "plans.csv", AREAS / "offerings.csv"]:
        require(hashfile(f) == PINS_IL[f], "Geography drift")
    for f in ["forms.html", "grid.pdf", "network.pdf"]:
        require(
            hashfile(FORMS / f) == oscar["sources"][f]["sha256"], "Issuer source drift"
        )
    forms = (FORMS / "forms.html").read_text()
    grid = pdf(FORMS / "grid.pdf").split("\f")
    require(
        hashfile(BLUE / "plans.html") == BLUE_SHA
        and hashfile(BLUE / "requests.jsonl")
        == "1223e3d01cac7678f7b8e882aeb1d847f1c9f88eb2d67f7b97b60ce6d8d68333",
        "BCBSIL scope drift",
    )
    blue = direct_scope((BLUE / "plans.html").read_text())
    blue_source = json.loads((BLUE / "requests.jsonl").read_text().splitlines()[-1])
    require(
        blue_source["sha256"] == BLUE_SHA and blue_source["status"] == 200,
        "Issuer receipt",
    )
    report = STATE / "analysis.pdf"
    require(
        hashfile(report) == audit["inputs"][str(report)], "State issuer footprint drift"
    )
    counties = json.loads(COUNTIES.read_text())
    footprint = roster(pdf(report).split("\f")[6], counties)["11574"]
    plans = {r["hios_id"]: r for r in current("plans.csv")}
    areas = {(r["hios_id"], r["county"]): r for r in current("offerings.csv")}
    results = {}
    for r in audit["pairs"]:
        pid, c = r["hios_id"], r["county"]
        if pid in OSCAR_NAMES:
            p = oscar["plans"][pid]
            d = oscar["designs"][pid + "-01"]
            name = oscar_title(pid, r["name"], r["rbis_name"], forms)
            label = (
                "Oscar Chicago Choice"
                if pid.startswith("11574IL001")
                else "Oscar Chicago Select"
            )
            require(
                p["name"] == d["name"] == name
                and p["area"] == d["area"] == label
                and label in grid[d["grid_page"] - 1]
                and "On-Exchange Plans" in grid[d["grid_page"] - 1]
                and p["metal"] == plans[pid]["metal"].removeprefix("Expanded ")
                and r["all_candidates_agree"]
                and r["network"] == "ILN" + pid[7:10]
                and r["service_area"] == "ILS" + pid[7:10]
                and c in footprint
                and (pid.startswith("11574IL001") or c == "17031"),
                "Oscar scope",
            )
            source = oscar["sources"]["forms.html"]
            limit = "Use current issuer title. Filing title differs. Do not transfer benefits or price."
        elif pid.startswith("36096IL081") and r["network"] == "ILN002":
            name = r["name"]
            require(
                name.startswith("BlueCare Direct ")
                and name.endswith("with Advocate")
                and name == r["rbis_name"]
                and blue.get(c) == r["service_area"],
                "BlueCare scope",
            )
            source = blue_source
            label = "BlueCare Direct with Advocate"
            limit = "Kankakee appears on issuer page only and is excluded."
        else:
            continue
        area = areas[pid, c]
        plan = plans[pid]
        require(
            plan["published"] == "Yes"
            and plan["exchange"] == "Both"
            and plan["name"] == r["rbis_name"]
            and all(
                area[k] == plan[k] == r[k]
                for k in ["network", "service_area", "issuer"]
            )
            and area["partial"] == "0"
            and not area["zips"]
            and area["rating_area"] == r["rating_area"] == counties[c][1]
            and (pid, c) not in results,
            "Plan Finder disagreement",
        )
        results[pid, c] = {
            **{
                k: r[k]
                for k in (
                    "county",
                    "hios_id",
                    "network",
                    "service_area",
                    "filing",
                    "serff",
                    "rating_area",
                    "rbis_name",
                )
            },
            "name": name,
            "filing_name": r["name"],
            "network_label": label,
            "metal": plan["metal"],
            "issuer_source": source,
            "scope": limit,
            "review_sha": PIN,
            "state_sha": hashfile(report),
            "preliminary_sha": PINS_IL[AREAS / "offerings.csv"],
        }
    require(
        Counter(p[:5] for p, c in results) == {"11574": 27, "36096": 32}
        and len({p for p, c in results}) == 31,
        "Additional IL county drift",
    )
    return results


def merge(db, records, rucc):
    with db:
        for (pid, c), r in records.items():
            carrier = CARRIERS[pid[:5]]
            prior = db.execute(
                "select carrier,name from catalog where state='IL' and year=2027 and plan=?",
                (pid,),
            ).fetchall()
            require(
                not prior or prior == [(carrier, r["network_label"])],
                "Catalog collision",
            )
            if not prior:
                db.execute(
                    "insert into catalog values('IL',2027,?,?,null,?,null)",
                    (pid, carrier, r["network_label"]),
                )
            detail = json.dumps(r, sort_keys=True)
            existing = db.execute(
                "select prior,network,services from offering where state='IL' and plan=? and county=?",
                (pid, c),
            ).fetchone()
            if existing:
                require(
                    existing == (LABEL, None, 0)
                    and db.execute(
                        "select detail from listing_proof where plan=? and county=?",
                        (pid, c),
                    ).fetchone()
                    == (detail,)
                    and db.execute(
                        "select premium_ready,standard_benefits,sha from official_supply where state='IL' and plan=? and county=?",
                        (pid, c),
                    ).fetchone()
                    == (0, 0, r["issuer_source"]["sha256"]),
                    "Existing IL listing drift",
                )
            else:
                require(
                    db.execute(
                        "select 1 from il_area_hold where plan=? and county=?", (pid, c)
                    ).fetchone(),
                    "Missing IL hold",
                )
                db.execute(
                    "insert into offering values('IL',?,?,?,?,null,?,null,?,0,0,0,0,256)",
                    (c, pid, pid[:5], carrier, r["network_label"], LABEL),
                )
                db.execute(
                    "insert into official_supply values('IL',?,?,?,?,null,0,0,'unverified',?,?,0,?)",
                    (
                        c,
                        pid,
                        r["name"],
                        r["metal"],
                        r["issuer_source"]["sha256"],
                        rucc[c],
                        r["filing"],
                    ),
                )
                db.execute("insert into listing_proof values(?,?,?)", (pid, c, detail))
            db.execute("delete from il_area_hold where plan=? and county=?", (pid, c))
            db.execute(
                "insert or ignore into source values(?,?)",
                (r["issuer_source"]["url"], r["issuer_source"]["sha256"]),
            )
            db.execute(
                "insert or ignore into contribution values('2027_listing',?,'discovery',?)",
                (pid + "/" + c, PIN),
            )
        db.execute(
            "replace into imported values('il_remaining',?)",
            (json.dumps([PIN, OSCAR, BLUE_SHA]),),
        )


def apply(db):
    saved = db.execute("select version from imported where name='il_areas'").fetchone()
    if not saved:
        return
    rows = review(Path(saved[0]))
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        geography(d)
        rucc = dict(
            d.execute("select county,rucc from geo where state='IL'").fetchall()
        )
    merge(db, rows, rucc)
