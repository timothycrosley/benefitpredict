"""Kentucky private 2027 plan evidence and URR rate diagnostics. No offers."""

import csv
import json
import re
import tempfile
from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

from scripts.marketplace_illinois import digest, pdf
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/parity20"
ANTHEM = RAW / "filing-39b41e4c0088d334"
RATES = RAW / "kentuckysbepuf2026.zip"
LETTERS = {
    "36239": ROOT / "raw/national-coverage/ky2027/2026-010892-R.pdf",
    "72001": RAW / "filing-d065e1f50b98dc29",
}
BASE = "https://insurance.ky.gov/ppc/Ratefil/"
CMS = "https://www.cms.gov/files/zip/"
SOURCE = {
    RAW / "urr2027.zip": (
        CMS + "urr-puf-2027.zip",
        "4ede85770aad3f85ceb3c1b038a37dc994f4c80e1ec8a27f2425ca304c79ba94",
    ),
    RAW / "urr2026.zip": (
        CMS + "py2026-puf-20260327.zip",
        "9575fccc0ec23044446d806cabde461805f3667799924912d7bdd7b0e0d00093",
    ),
    RATES: (
        CMS + RATES.name,
        "72cdbcd1143f7709e3677529805b2f4641ef9dd12d92342826c86fe085fde4cc",
    ),
    ANTHEM: (
        BASE + "RFDocuments/2026-010892-R_3.pdf",
        "b8ca20be273dcab270106421b5c45d76a5cefb540d162f69d57a2eb8b1540b02",
    ),
    LETTERS["36239"]: (
        BASE + "pdf/2026-010892-R.pdf",
        "754505dabb14f4f1e51ad5ab1ce63f769826aea1229da4d1600fe34f0898bcc8",
    ),
    LETTERS["72001"]: (
        BASE + "pdf/2026-010890-R.pdf",
        "1014e83099f7ac9c25749df3cb82ec0cae2d5ec8efb0054aa037152746cbe400",
    ),
}
STANDARDS = Path("site/us/standards/KY2027.json")
PREMIUMS = Path("site/us/premiums/KY2027.json")
FILINGS = Path("build/parity20/filings-2027.csv")


def template(row):
    return tuple(
        row[k] for k in ("STATE", "ISSUER_ID", "TEMPLATE_ID", "EFF_DT", "STATUS_DT")
    )


def unique(rows, key):
    out = {}
    for row in rows:
        k = key(row)
        require(k and k not in out, f"Duplicate or missing key {k}")
        out[k] = row
    return out


def link(sheets):
    headers = unique(sheets[1], template)
    for row in [*sheets[2], *sheets[3]]:
        head = headers[template(row)]
        # The 2026 third worksheet omits submission number and uses ISO dates.
        require(
            row.get("SUB_TRK_NUM", head["SUB_TRK_NUM"]) == head["SUB_TRK_NUM"]
            and row["LOAD_DT"]
            in {
                head["LOAD_DT"],
                datetime.strptime(head["LOAD_DT"], "%m/%d/%Y").date().isoformat(),
            }
            and row["COMPANY"] == head["COMPANY"],
            "URR submission drift",
        )
    areas = defaultdict(dict)
    for row in sheets[3]:
        key = template(row)
        area = re.fullmatch(r"Rating Area ([1-9]\d*)", row["RATE_AREA_ID"])[1]
        factor = Decimal(row["R_AREA_FACT"])
        require(area not in areas[key] and factor > 0, "Ambiguous rating area")
        areas[key][area] = factor
    plans = unique(
        (
            r
            for r in sheets[2]
            if r["EXCHANGE"] == "Yes" and r["PLAN_CAT"] != "Terminated"
        ),
        lambda r: r["PLAN_ID"],
    )
    out = {}
    for pid, r in plans.items():
        key = template(r)
        base = Decimal(r["CLBR_PLAN_ADJ_IDX_RT"].removeprefix("$").replace(",", ""))
        require(
            re.fullmatch(r["ISSUER_ID"] + r["STATE"] + r"\d{7}", pid)
            and base > 0
            and areas[key]
            and r["EFF_DT_PLAN"] == r["EFF_DT"],
            "URR plan",
        )
        out[pid] = {
            "hios_id": pid,
            "issuer": r["ISSUER_ID"],
            "submission": r["SUB_TRK_NUM"],
            "serff": headers[key]["SERFF_TRK_NUM"],
            "template": r["TEMPLATE_ID"],
            "loaded": r["LOAD_DT"],
            "name": r["PLAN_NAME"],
            "metal": r["METAL"],
            "determination": r.get("DETERMINATION"),
            "base": base,
            "area_factors": areas[key],
        }
    return out


def urr(state, year):
    archive = RAW / f"urr{year}.zip"
    require(digest(archive) == SOURCE[archive][1], "Review CMS source")
    sheets = {}
    with ZipFile(archive) as z:
        for i in (1, 2, 3):
            (name,) = [
                n
                for n in z.namelist()
                if n.startswith(f"PUF_WKSH{i}_") and n.endswith(".csv")
            ]
            with z.open(name) as file:
                sheets[i] = [
                    r
                    for r in csv.DictReader(TextIOWrapper(file, encoding="cp1252"))
                    if r["STATE"] == state
                    and r["EFF_DT"] == f"01/01/{year}"
                    and r["MARKET"] == "Individual"
                    and r["STATUS"] == "Submission Complete"
                    and r.get("CYCLE", "Annual") == "Annual"
                ]
    return link(sheets)


def model(plan, area, age_factor=1):
    return int(
        (
            plan["base"] * plan["area_factors"][area] * age_factor * 100
        ).to_integral_value(rounding=ROUND_HALF_UP)
    )


def exhibit(text):
    lines = re.findall(
        r"(36239KY\d{7})\s+(On|Off)\s+(\w+)\s+(Pathway(?: Transition)? HMO)", text
    )
    return {
        pid: (metal, network)
        for pid, (_, status, metal, network) in unique(
            lines, lambda row: row[0]
        ).items()
        if status == "On"
    }


def ages(text):
    curve = unique(
        re.findall(
            r"^ +(\d+|0-14|64\+) +(\d\.\d{3}) +\d\.\d{3} *$", text, re.MULTILINE
        ),
        lambda r: r[0],
    )
    require(
        list(curve) == ["0-14", *map(str, range(15, 64)), "64+"],
        "Review Anthem age factors",
    )
    return {
        age.replace("64+", "64 and over"): Decimal(value)
        for age, value in curve.values()
    }


def approval(text):
    def field(label):
        return re.search("^" + re.escape(label) + r": +(.+?) *$", text, re.MULTILINE)[1]

    require(
        field("DOI Action") == "Approved"
        and field("Market Segment") == "Individual"
        and field("Date Effective") == "01/01/2027",
        "Review approval",
    )
    return {
        "serff": field("SERFF Tracking #"),
        "filing": field("State Filing Number"),
        "approved": field("DOI Action Date"),
        "base_rate_change_pct": field("Base Rate Change Approved"),
    }


def reconcile(plans, text):
    networks = exhibit(text)
    sbcs = unique(
        (
            r
            for r in json.loads(STANDARDS.read_bytes())["plans"]
            if r["variant"] == "Base"
        ),
        lambda r: r["id"].removesuffix("-01"),
    )
    decisions = {k: approval(pdf(path)) for k, path in LETTERS.items()}
    with FILINGS.open() as f:
        catalog = unique(
            (
                r
                for r in csv.DictReader(f)
                if r["state"] == "KY" and r["year"] == "2027"
            ),
            lambda r: r["hios_id"],
        )
    require(
        len(networks) == 62
        and len(sbcs) == 22
        and set(plans) == set(catalog) == networks.keys() | sbcs.keys(),
        "KY universe drift",
    )
    for pid, plan in plans.items():
        filing = catalog[pid]
        decision = decisions[plan["issuer"]]
        require(
            plan["serff"] == decision["serff"]
            and plan["submission"] == filing["submission"]
            and plan["metal"] == filing["metal"]
            and plan["determination"] == "Not Unreasonable"
            and set(plan["area_factors"]) == set("12345678"),
            "Filing mismatch",
        )
        plan.update(decision=decision, verified_county_offers=0)
        if pid in networks:
            metal, network = networks[pid]
            require(
                metal == plan["metal"]
                and ("Transition" in network) == ("Transition" in plan["name"]),
                "Anthem Exhibit A mismatch",
            )
            plan.update(network=network)
        else:
            sbc = sbcs[pid]
            require(
                sbc["name"].replace("$0 Rx", "0 Rx") == plan["name"]
                and sbc["source"] == f"https://api.centene.com/SBC/2027/{pid}-01.pdf",
                "Ambetter base SBC mismatch",
            )
            plan.update(base_sbc=sbc["source"])
    return plans


def backtest(plans, curve):
    results = defaultdict(dict)
    with ZipFile(RATES) as z, z.open("KentuckySBEPUF2026/KYRates05062026.csv") as f:
        for r in csv.DictReader(TextIOWrapper(f, encoding="cp1252")):
            pid = r["PLAN ID"]
            if pid not in plans or r["RATE EFFECTIVE DATE"] != "2026-01-01":
                continue
            require(
                r["ISSUER ID"] == pid[:5]
                and r["STATE CODE"] == "KY"
                and r["BUSINESS YEAR"] == "2026",
                "Prior year rates",
            )
            area = r["RATING AREA ID"].removeprefix("Rating Area ")
            age = r["AGE"]
            actual = Decimal(r["INDIVIDUAL RATE"]) * 100
            require(
                actual > 0 and int(actual) == actual and age not in results[pid, area],
                "Prior year rate duplication",
            )
            results[pid, area][age] = model(plans[pid], area, curve[age]) - int(actual)
    require(
        results and all(r.keys() == curve.keys() for r in results.values()),
        "Incomplete rate comparison",
    )
    return results


def stats(results):
    out = {}
    for issuer in sorted({pid[:5] for pid, _ in results}):
        diffs = [v for (pid, _), v in results.items() if pid.startswith(issuer)]
        errors = Counter(abs(x) for d in diffs for x in d.values())
        out[issuer] = {
            "schedules": len(diffs),
            "rows": errors.total(),
            "exact": errors[0],
            "within_two_cents": errors[0] + errors[1] + errors[2],
            "max_absolute_error_cents": max(errors),
        }
    return out


def run():
    for path, (_, h) in SOURCE.items():
        require(digest(path) == h, f"Changed source {path}")
    text = pdf(ANTHEM)
    curve = ages(text)
    require(
        [v * 1000 for v in curve.values()]
        == json.loads(PREMIUMS.read_bytes())["curve"],
        "Age curve drift",
    )
    plans = reconcile(urr("KY", 2027), text)
    prior = urr("KY", 2026)
    results = backtest(prior, curve)
    summary = {
        "approved_submission_matches": len(plans),
        "network_matches": dict(
            Counter(r["network"] for r in plans.values() if "network" in r)
        ),
        "base_sbc_matches": sum("base_sbc" in r for r in plans.values()),
        "verified_2027_offers_added": 0,
        "backtest_2026": stats(results),
        "prior_without_comparison": sorted(set(prior) - {p for p, _ in results}),
    }
    print(summary)
    with reservation(10000000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="ky-urr-", dir=data_directory(root / "staging/national-coverage")
            )
        )
        for name, data in [
            ("filings", plans),
            (
                "backtest",
                [
                    {"hios_id": p, "area": a, "residual_cents_by_age": r}
                    for (p, a), r in results.items()
                ],
            ),
        ]:
            (out / f"{name}.json").write_text(
                json.dumps(data, sort_keys=True, indent=2, default=str) + "\n"
            )
        audit = {
            "summary": summary,
            "checked": datetime.now(UTC).isoformat(),
            "sources": {
                str(k): {"url": u, "sha256": h} for k, (u, h) in SOURCE.items()
            },
            "inputs": {str(k): digest(k) for k in (FILINGS, STANDARDS, PREMIUMS)},
            "files": {p.name: digest(p) for p in out.glob("*.json")},
            "scope": "URR base and issuer rating factors are diagnostic only. No 2027 rates, county availability or plan eligibility inferred. Residuals are modeled minus reported cents.",
        }
        (out / "audit.json").write_text(
            json.dumps(audit, sort_keys=True, indent=2) + "\n"
        )
        print(out)


if __name__ == "__main__":
    run()
