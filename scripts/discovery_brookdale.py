"""Offline Brookdale hospital-only review and St John's conditional-rate hold."""

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.discovery_rates import digest, require
from scripts.discovery_uhcny import CROSSWALK, NY, PNDS, REG, ROOT

LOCAL = Path("build/discovery-nychpt")
RAW = ROOT / "raw/national-discovery/nychpt-brookdale-20261225"
HOSP = CROSSWALK / "matches.parquet"
PANEL = PNDS / "Ancillary.parquet"
PRIOR = ROOT / "staging/broad-20261223/release/NY/plans.parquet"
BASKET = ROOT / "reports/basket-x3jpwbok/basket.parquet"
URL = "https://onebrooklynhealth.org/media/z13jc2ra/111631746_BrookdaleHospitalMedicalCenter_StandardCharges.csv"
EMBLEM = "EMBLEMHEALTH PLAN, INC -OBHS"
ROUTES = {
    "millennium": (EMBLEM, "MILLENNIUM   (COMMERCIAL)", "0050", 3, "NYN005", 375000000),
    "select": (EMBLEM, "SELECT CARE   (COMMERCIAL)", "0050", 1, "NYN004", 411000000),
    "qhp": (
        "METROPLUS HEALTH PLAN, INC. - OBHS",
        "EXCHANGE QHP/SHOP",
        "0066",
        0,
        "NYN001",
        646000000,
    ),
}
PINS = {
    LOCAL
    / "pnds.json": "cc662e7f3434ff0073686879ebda99593c24027fc0c102993f1cd8c93513c28a",
    LOCAL
    / "sj.bin": "fa2e1545f99e744ce5c31352863312450986fe85d95b1fc79c168e1a7b581f4e",
    LOCAL
    / "onebrooklynhealth.org.txt": "26735d1bc737087eb541a049c7f4263507dd5ca7b73e1c284b1b46b72e3e64e9",
    LOCAL
    / "www.ehs.org.txt": "9fb968cadb71c01c1c43f6ee956484b306701eae1f176b61ebc886e40e1e4395",
    NY
    / "audit.json": "ae39d32948d07490dab7da659eb3ba2d908b24fffad6ba456c2f6dfcb0526fde",
    NY
    / "plans.json": "aafa6af6de40200038e1ed123760025d1a24085b38d4147b2455770f6446b68d",
    PANEL: "33310e6bad4139e51e2c60814166ccdccd43a73ed3479e04d9fa58f0fcb64c21",
    HOSP: "4e9f030f1ad93a42d143b8523008485b178611ec07e8ea4d0f9d68629d9ffae9",
    REG: "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a",
    PRIOR: "a5d0b4a299c87e6b87371aaf8ead01a21a1ba41c8f0649bc362bc176a785345e",
    BASKET: "8f8762277c43e4a2d353afade4144050a215b3064bd9eb4382f73088774bf254",
    RAW
    / "head.json": "2b90cefe985899bdd053504d5db7f6b4eb8df1b9f3197a8f2d617a7c69b7b1c5",
    RAW
    / "select.json": "cc149054fbd797d6330661371eca0b84f0e2217d5b28fed47cbde8bb256cd362",
    RAW
    / "qhp.json": "9518b1151d35fc92499edac4ae1daab7c9e9090d601eb15c927cf47b9ff023a4",
    RAW
    / "millennium.json": "26872e108f8026c0b8105765408fa21b3df570a61a0c1b3a9dfe69383bafaeab",
}


def source(k):
    meta = json.loads((RAW / (k + ".json")).read_bytes())
    path = RAW / (k + ".bin")
    h = meta["headers"]
    start, size = (0, 16384) if k == "head" else (ROUTES[k][-1], 13300000)
    require(
        meta["status"] == 206
        and meta["source"] == URL
        and h["ETag"] == '"1dd872078fc1d5e"'
        and h["Content-Range"] == f"bytes {start}-{start + size - 1}/897395294"
        and size == path.stat().st_size
        and digest(path) == meta["sha256"],
        "Range changed",
    )
    return meta


def complete_lines(f):
    # Neither the opening nor closing fragment is safe to use.
    next(f)
    prev = next(f)
    for i, line in enumerate(f, 2):
        row = next(csv.reader([prev.decode("cp1252")], strict=True))
        require(len(row) == 24, "Malformed CSV")
        yield i, row
        prev = line


def candidate(r):
    if r[5] or any(r[7:9]) or any(r[14:20]) or r[23]:
        return None
    code = r[3]
    if (
        r[4] == "MS-DRG"
        and re.fullmatch("[0-9]{3}", code)
        and not any(r[1:3])
        and (r[6], r[20]) == ("inpatient", "case rate")
    ):
        code = "MS-DRG-" + code
    elif not (
        r[4] == "CPT"
        and re.fullmatch("[0-9]{5}", code)
        and r[2] == "CDM"
        and r[1].isdigit()
        and (r[6], r[20]) == ("both", "fee schedule")
    ):
        return None
    if not re.fullmatch(r"\d+(?:\.\d{1,2})?", r[13]):
        return None
    if not all(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", r[i]) for i in (21, 22)):
        return None
    v = Decimal(r[13])
    if not 1 <= v <= 250000 or not Decimal(r[21]) <= v <= Decimal(r[22]):
        return None
    return code, int(v * 100)


def review(k, basket):
    charges = defaultdict(list)
    held = set()
    first = last = total = 0
    with (RAW / (k + ".bin")).open("rb") as f:
        for i, r in complete_lines(f):
            if tuple(r[11:13]) != ROUTES[k][:2]:
                continue
            if not total:
                first = i
            last = i
            total += 1
            result = candidate(r)
            if result:
                code, cents = result
                charges[code].append((i, cents, r[1], r[6], r[20]))
            elif r[4] in {"CPT", "MS-DRG"}:
                held.add(("MS-DRG-" if r[4] == "MS-DRG" else "") + r[3])
        require(
            2 < first and last < i and last - first + 1 == total == 60507,
            "Plan block incomplete",
        )
    rows = []
    for code, values in sorted(charges.items()):
        if code in held or len({v[1:] for v in values}) != 1:
            continue
        line, cents, cdm, setting, method = values[0]
        rows.append(
            [k, line, code, cdm, cents, setting, method, code in basket, len(values)]
        )
    return rows, {
        "first_line": first,
        "last_line": last,
        "rows": total,
        "accepted": dict(Counter(r[6] for r in rows)),
        "basket": sum(r[-2] for r in rows),
    }


def queens():
    with (LOCAL / "sj.bin").open(encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        next(reader)
        h = next(reader)
        fields = next(reader)
        require(
            h[1] == "2026-04-07"
            and h[6] == "1346274537"
            and fields[373] == "standard_charge|Metroplus|Exchange|negotiated_dollar",
            "St Johns header",
        )
        found = [r for r in reader if len(r) == len(fields) and r[373]]
        require(
            len(found) == 29
            and all(
                r[8] == "outpatient"
                and r[380] == "other"
                and r[381].startswith("Percent of Medicare Reimbursement")
                for r in found
            ),
            "St Johns exception",
        )
    return {
        "conditional_excluded": len(found),
        "source": (LOCAL / "www.ehs.org.txt")
        .read_text()
        .split("mrf-url: ")[1]
        .splitlines()[0],
        "reason": "Partial April prefix. Medicare percentage, no standalone amount.",
    }


def run(out):
    for path, sha in PINS.items():
        require(digest(path) == sha, "Changed " + path.name)
    meta = {k: source(k) for k in ["head", *ROUTES]}
    require(URL in (LOCAL / "onebrooklynhealth.org.txt").read_text(), "Locator")
    with (RAW / "head.bin").open(encoding="cp1252") as f:
        rd = csv.reader(f)
        next(rd)
        h = next(rd)
        require(
            h[0:5]
            == [
                "Brookdale Hospital Medical Center",
                "12/04/2026",
                "3.0.0",
                "Brookdale Hospital Medical Center",
                "1 Brookdale Plaza Brooklyn, NY 11212",
            ]
            and not h[9],
            "Header",
        )
        ids = h[6].split(" | ")
        require(len(ids) == 8 and "1346380870" in ids, "Multiple NPIs")
    live = json.loads((LOCAL / "pnds.json").read_bytes())
    obs = live["observations"][0]
    require(
        live["refreshed"] == "12/17/2026"
        and live["facility"] == "Hospital"
        and "1 BROOKDALE PLZ BROOKLYN, NY 11212" in obs["title"],
        "Live location",
    )
    labels = [s for s in obs["labels"] if "Individual Marketplace QHP" in s]
    require(
        all(
            any(token in s for s in labels)
            for token in ["Millennium", "Select Care", "MetroPlus"]
        ),
        "QHP scope",
    )
    plans = json.loads((NY / "plans.json").read_bytes())
    audit = json.loads((NY / "audit.json").read_bytes())
    offers = []
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "120MB", "temp_directory": ""}
    ) as db:
        q = db.execute
        basket = {c for (c,) in q(f"select code from '{BASKET}'").fetchall()}
        found = q(
            f"""select distinct h.npi,h.street,h.ccn,h.county,r.organization from '{HOSP}' h join '{REG}' r using(npi,state,postal,city)
            where h.state='NY' and h.npi in (from unnest(?)) and h.postal='11212' and h.city='BROOKLYN' and contains(r.tax,'282N') and r.kind='2'""",
            [ids],
        ).fetchall()
        require(
            found
            == [
                (
                    "1346380870",
                    "1 BROOKDALE PLZ",
                    "330233",
                    "36047",
                    "THE BROOKDALE HOSPITAL MEDICAL CENTER",
                )
            ],
            "Hospital linkage",
        )
        require(
            q(f"""select distinct p.indicator from '{HOSP}' h join '{PANEL}' p using(npi,county,postal)
            where npi='1346274537' and county='36081' and postal='11691' and h.ccn='330395'
            and h.street='327 BEACH 19TH ST' and p.pnds='0066' order by 1""").fetchall()
            == [("0",), ("1",)],
            "Queens historical panel",
        )
        prior = {
            x[0]
            for x in q(
                f"select plan_id from '{PRIOR}' where year=2027 and county='36047'"
            ).fetchall()
        }
        for k, (_, _, pnds, indicator, network, _) in ROUTES.items():
            require(
                q(
                    f"select count(*) from '{PANEL}' where npi='1346380870' and county='36047' and postal='11212' and pnds=? and indicator=?",
                    [pnds, str(indicator)],
                ).fetchone()
                == (1,),
                "Q2 link",
            )
            for p in plans:
                if (p["pnds"], p["indicator"], p["company_network"]) != (
                    pnds,
                    indicator,
                    network,
                ) or p["child_only"]:
                    continue
                pid = p["plan_id"]
                require(
                    pid.startswith("11177NY" if k == "qhp" else "88582NY"), "Issuer"
                )
                offers.append(
                    [
                        k,
                        pid,
                        p["name"],
                        network,
                        pnds,
                        indicator,
                        p["serff"],
                        p["issuer_template_conflict"],
                        pid in prior,
                    ]
                )
    require(
        Counter(x[0] for x in offers if x[-1]) == {"millennium": 8, "qhp": 12}
        and len(offers) == 29,
        "Kings roster",
    )
    records = []
    totals = {}
    for k in ROUTES:
        rows, totals[k] = review(k, basket)
        records.extend(rows)
    report = {
        "checked": "2026-12-25",
        "ranges": meta,
        "routes": ROUTES,
        "source_hashes": {str(k): v for k, v in PINS.items()},
        "historical": audit["historical_directory"][0],
        "dfs": {
            k: v
            for k, v in audit["sources"].items()
            if "134946037" in k or "134940701" in k
        },
        "site": found,
        "header_npis": ids,
        "observations": live,
        "blocks": totals,
        "queens": queens(),
        "direct_added": 0,
        "limits": "Hospital only. No claim-level NPI, effective date, billing class or expiration in file. Commercial Millennium is not individual-specific. MetroPlus combines QHP and SHOP and has a DFS template conflict, with only a commercial historical indicator. Select Care held outside Kings.",
    }
    out.mkdir(exist_ok=False)
    for name, cols, data in [
        (
            "hospital.csv",
            "panel range_line code cdm cents setting method basket duplicate_count_including_first",
            records,
        ),
        (
            "plans.csv",
            "panel plan_id name network pnds indicator serff template_conflict kings",
            offers,
        ),
    ]:
        with (out / name).open("x", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(cols.split())
            writer.writerows(data)
        report[name] = digest(out / name)
    (out / "manifest.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n"
    )
    print(digest(out / "manifest.json"), totals)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    run(cli.parse_args().out)
