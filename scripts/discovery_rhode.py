"""Rhode Island three-age evidence. Local audit only, no premium or plan edits."""

import csv
import io
import json
import re
import subprocess
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

from scripts.discovery_cdphp import SITE
from scripts.discovery_continuity import unique
from scripts.discovery_rates import digest, require
from scripts.discovery_sc_tn import RAW
from scripts.national_oregon import CURVE

ROOT = Path("build/discovery-rhode")
URR = RAW / "urr2027.zip"
OLD = RAW / "sbc-9cd9996b090ad314"
CHART = "https://healthsourceri.com/wp-content/uploads/OE2027-IF_English_Web.pdf"
URLS = {
    "nh": "https://www.nhpri.org/members/commercial-members-individual-family-plans/10001-2027/",
    "blue": "https://www.bcbsri.com/individual/shop/medical/2027",
    "01.pdf": "https://www.nhpri.org/blobnhpri08e0944faa/wp-content/uploads/2026/10/2027_Neighborhood_PRIMARY_5500_11000_10011-01-Individual-Market-Silver-SBC.pdf",
    "04.pdf": "https://www.nhpri.org/blobnhpri08e0944faa/wp-content/uploads/2026/10/2027_Neighborhood_PRIMARY_CSR73_4950_9900_10011-04-Individual-Market-Silver-CSR73-SBC.pdf",
    "05.pdf": "https://www.nhpri.org/blobnhpri08e0944faa/wp-content/uploads/2026/10/2027_Neighborhood_PRIMARY_CSR87_1400_2800_10011-05-Individual-Market-Silver-CSR87-SBC.pdf",
    "06.pdf": "https://www.nhpri.org/blobnhpri08e0944faa/wp-content/uploads/2026/10/2027_Neighborhood_PRIMARY_CSR94_0_0_10011-06-Individual-Market-Silver-CSR94-SBC.pdf",
}
SOURCES = {
    URR: "4ede85770aad3f85ceb3c1b038a37dc994f4c80e1ec8a27f2425ca304c79ba94",
    OLD: "942c16179b9a57210626f231a0873072d6df6e87ebc772d56b45be498fee77a8",
    ROOT / "nh": "b9c3db36f6b615bd4fb9abb933bf5dd14c2b872a26dc5567a626dbca7c9f6ad1",
    ROOT / "blue": "582d2b447ce9675957f0a4910d2137eefd5c0035c40dcec977cc12da35445303",
    ROOT / "01.pdf": "673a00547ad7cf750523b60b51b0c86c1c44eec8ea2e53c664cadadc001fb60b",
    ROOT / "04.pdf": "49ff2c56e97f198a094aa59d3cfcab64e17abc9cbeb82a122cec7f9a74a10a72",
    ROOT / "05.pdf": "673340277d79f33086591aa048f85a0b7ae285cc32a4918442804790e5e0c6e9",
    ROOT / "06.pdf": "f8da9f57de46bd7a9446abca7ab44ae5664c6621b8cbf7ab844b75dff091a9f6",
}
# Three published whole-dollar examples in print order. Manual check 2026-12-25.
AGES = (21, 40, 60)
PRINT = {
    4: [(719, 919, 1951), (630, 805, 1709), (603, 770, 1635), (451, 576, 1223)],
    5: [
        (583, 745, 1582),
        (554, 708, 1504),
        (478, 610, 1296),
        (442, 565, 1199),
        (665, 849, 1804),
    ],
    6: [
        (624, 798, 1695),
        (617, 788, 1674),
        (533, 681, 1446),
        (492, 629, 1335),
        (459, 587, 1247),
    ],
    7: [(404, 517, 1097), (382, 488, 1036), (323, 413, 877), (303, 388, 823)],
}
CHANGES = {
    "RI27-02": ("1500/3000", "1600/3200"),
    "RI27-15": ("7000/14000", "7100/14200"),
    "RI27-16": ("6300/12600", "6700/13400"),
}
FAMILY = (
    "BlueCHiP Direct Advance",
    "BlueCHiP Direct",
    "BasicBlue Direct",
    "VantageBlue Direct",
    "BlueSolutions for HSA Direct",
    "Neighborhood SELECT",
    "Neighborhood PRIMARY",
    "Neighborhood PLUS",
)


def dollars(cents):
    return tuple((cents * CURVE[age - 14] + 50000) // 100000 for age in AGES)


def family(name):
    return next(s for s in FAMILY if name.startswith(s))


def deductible(name):
    return re.search(r"\b\d+/\d+\b", name)[0]


def filing():
    with ZipFile(URR) as z:
        (name,) = [n for n in z.namelist() if "wksh2" in n.lower()]
        with z.open(name) as src:
            candidates = unique(
                (
                    r
                    for r in csv.DictReader(io.TextIOWrapper(src, encoding="cp1252"))
                    if r["STATE"] == "RI"
                    and r["MARKET"] == "Individual"
                    and r["EXCHANGE"] == "Yes"
                    and r["STATUS"] == "Submission Complete"
                    and r["PLAN_CAT"] != "Terminated"
                ),
                lambda r: r["PLAN_ID"],
            )
    require(len(candidates) == 21, "Exchange filings")
    for pid, r in candidates.items():
        require(
            r["EFF_DT"] == r["EFF_DT_PLAN"] == "01/01/2027"
            and r["CLBR_FCTR_GEO"] == "1"
            and r["PLAN_CAT"] == "Renewing"
            and re.fullmatch(r"(15287|77514)RI\d{7}", pid),
            "Unsupported filing",
        )
        r["cents"] = int(Decimal(r["CLBR_PLAN_ADJ_IDX_RT"].removeprefix("$")) * 100)
    return candidates


def match(r, p, prices):
    return (
        r["COMPANY"],
        r["METAL"],
        r["PLAN_TYPE"],
        family(r["PLAN_NAME"]),
        dollars(r["cents"]),
    ) == (p["issuer"], p["metal"], p["type"], family(p["name"]), prices)


def pdf(path):
    return subprocess.check_output(["pdftotext", "-layout", str(path), "-"], text=True)


def documents(p):
    index = (ROOT / "nh").read_text()
    text = pdf(OLD)
    require(
        text.index("Abortion (except")
        < text.index("Other Covered Services (Limitations"),
        "Current limited SBC",
    )
    result = {}
    for code, ded in {
        "01": "5500/11000",
        "04": "4950/9900",
        "05": "1400/2800",
        "06": "0/0",
    }.items():
        url = URLS[code + ".pdf"]
        previous = (
            p["links"]["Summary of benefits"]
            if code == "01"
            else p["variants"][code]["sbc"]
        )
        require(
            previous in index
            and url in index
            and f"10011-{code}" in url
            and f"10001-{code}" in previous,
            "Separate variants",
        )
        current = pdf(ROOT / (code + ".pdf"))
        require(
            "01/01/2027" in current
            and "12/31/2027" in current
            and ded in current.splitlines()[1]
            and current.index("Other Covered Services (Limitations")
            < current.index("Abortion")
            and "Abortion (except" not in current,
            "SBC conflict",
        )
        result[code] = {
            "current_link_limited": previous,
            "chart_standard": url,
            "deductible": ded,
            "sha256": SOURCES[ROOT / (code + ".pdf")],
        }
    return result


def audit():
    for path, expected in SOURCES.items():
        require(digest(path) == expected, str(path))
    rows = filing()
    blue = (ROOT / "blue").read_text()
    chart = [
        (page, i, sample)
        for page, values in PRINT.items()
        for i, sample in enumerate(values, 1)
    ]
    matched = {}
    inputs = {}
    for path in sorted((SITE / "RI27").glob("44*.json")):
        source = json.loads(path.read_bytes())
        require(source["year"] == 2027, "Catalog year")
        inputs[path.stem] = digest(path)
        catalog = unique(source["plans"], lambda p: p["id"])
        require(len(catalog) == 18, "Catalog plans")
        for i, (page, col, sample) in enumerate(chart, 1):
            cid = f"RI27-{i:02}"
            p = catalog[cid]
            displayed = tuple((p["rates"]["1"][age - 14] + 50) // 100 for age in AGES)
            require(
                displayed == sample
                and p["links"]["HealthSource RI comparison"] == f"{CHART}#page={page}",
                "Chart deviation",
            )
            (r,) = [r for r in rows.values() if match(r, p, sample)]
            pid = r["PLAN_ID"]
            change = (deductible(r["PLAN_NAME"]), deductible(p["name"]))
            require(
                change[0] == change[1] or CHANGES.get(cid) == change,
                "Unexpected label conflict",
            )
            if pid.startswith("15287") and p["type"] == "PPO":
                require(
                    f'aria-label="Get a quote for 2027 {p["name"].replace(" Plan ", " ")}"'
                    in blue,
                    "BCBSRI quote name",
                )
            entry = {
                "hios_id": pid,
                "product": pid[:10],
                "issuer": p["issuer"],
                "name": p["name"],
                "filing_name": r["PLAN_NAME"],
                "submission": r["SUB_TRK_NUM"],
                "type": p["type"],
                "network_label": p["network"],
                "metal": p["metal"],
                "changed_deductible_label": change[0] != change[1],
                "filing_calibrated_cents": r["cents"],
                "page": page,
                "column": col,
                "whole_dollars": sample,
                "status": "SBC conflict" if i == 13 else "three-age filing match",
            }
            require(matched.setdefault(cid, entry) == entry, "Different county mapping")
    require(
        len(inputs) == 5 and len({p["hios_id"] for p in matched.values()}) == 18,
        "Counties or repeated plan",
    )
    extra = {
        pid: {
            "name": r["PLAN_NAME"],
            "whole_dollars": dollars(r["cents"]),
            "filing_calibrated_cents": r["cents"],
        }
        for pid, r in rows.items()
        if pid not in {p["hios_id"] for p in matched.values()}
    }
    require(
        set(extra) == {"77514RI0010001", "15287RI0020008", "15287RI0680002"}
        and matched["RI27-13"]["hios_id"] == "77514RI0010011",
        "Review alternatives",
    )
    return {
        "year": 2027,
        "plans": matched,
        "counties": inputs,
        "alternatives": extra,
        "ages": AGES,
        "nhpri_primary_variants": documents(catalog["RI27-13"]),
        "exchange": CHART,
        "exchange_checked": "2026-12-25 web PDF pages 4–7, manually transcribed numeric anchors, no local file hash",
        "sources": URLS,
        "urr": "https://www.cms.gov/files/zip/urr-puf-2027.zip",
        "hashes": {str(k): v for k, v in SOURCES.items()},
        "scope": "Identity evidence only. Keep variants and existing SBC conflict separate. No direct HIOS publication by the exchange or new prices.",
    }


def main():
    result = audit()
    f = ROOT / "audit.json"
    f.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(digest(f), len(result["plans"]))


if __name__ == "__main__":
    main()
