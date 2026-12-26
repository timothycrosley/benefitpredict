"""Private reconciliation of 2027 Kentucky Ambetter issuer and pricing evidence."""

import csv
import json
import re
import tempfile
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from scripts.marketplace_kentucky import (
    ANTHEM,
    RAW,
    STANDARDS,
    ages,
    digest,
    model,
    pdf,
    unique,
    urr,
)
from scripts.marketplace_kentucky_anthem import AREAS, COUNTIES, PINS, PRICES
from scripts.national_carriers import ANTHEM_ONLY
from scripts.national_kentucky import HASHES
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

CACHE = ROOT / "raw/national-coverage/ky2027-ambetter"
INDEX = RAW / "kentucky-e8c59737b1b7c351"
INPUTS = {
    **{
        path: sha
        for path, sha in PINS.items()
        if path in (AREAS / "offerings.csv", AREAS / "plans.csv", PRICES, ANTHEM)
    },
    CACHE
    / "attempts.jsonl": "7e0a8df363e74f58e74873f1c4f00a4d1d1e943db5d587fe6f50b68fc919e457",
    STANDARDS: "eaed949888df8d7d05e8db22d504f43a2be50fd403420c668eebbde132a2066f",
    INDEX: "b6b64ae3ba4b9aba148f78f9ff683b034b676a20a78c20484266795a891a7ba3",
    CACHE
    / "grid.csv": "5045b2719896173420c978e395d0798df0f234d3e91ae964ca79528193c8c08a",
    CACHE
    / "72001KY002.pdf": "6a57546181d9266abcf175c48d470305e0824c05facac8eb63a7eb01f2258130",
    CACHE
    / "72001KY003.pdf": "2147b14392dd62cd329afc47063d6505023b3503ad04bd9d330a777798f3eef3",
    CACHE
    / "coverage.html": "176054de481ddf5150a1a0338ea38d2d96da818d206f24ead8b62cb7b6b449a4",
}


def ky(path):
    with path.open(newline="") as f:
        for r in csv.DictReader(f):
            if r["state"] == "KY" and r["hios_id"].startswith("72001KY"):
                yield r


def county_review(ids):
    index = INDEX.read_text()
    require("Plans may vary by county" in index, "Recheck plan geography")
    for product in ("72001KY002", "72001KY003"):
        require(
            f"https://api.centene.com/EOC/2027/{product}.pdf" in index,
            "Product contract link",
        )
        terms = " ".join(pdf(CACHE / (product + ".pdf")).split())
        require(
            product + "-2027" in terms
            and "Kentucky Health Benefit Exchange" in terms
            and "receive precise service area boundaries from our website" in terms,
            "Contract changed",
        )
    html = (CACHE / "coverage.html").read_text()
    names = {
        r[0].removesuffix(" County").lower(): fips
        for fips, r in json.loads(COUNTIES.read_bytes()).items()
    }
    listed = {
        s.strip().lower()
        for s in re.findall(r"<li>([^<]+)(?:<br\s*/?>\s*)?</li>", html)
    }
    active = names.keys() & listed
    require(
        len(active) == 108
        and names.keys() - active == ANTHEM_ONLY
        and "AMB-KY-Map-2026.png" in html,
        "Issuer county list or map vintage changed",
    )
    offers = unique(ky(AREAS / "offerings.csv"), lambda r: (r["hios_id"], r["county"]))
    require(
        offers.keys() == {(pid, names[n]) for pid in ids for n in active},
        "Plan county discrepancy",
    )
    require(
        all(
            (r["network"], r["service_area"], r["year"], r["partial"], r["zips"])
            == ("KYN001", "KYS001", "2027", "0", "")
            for r in offers.values()
        ),
        "Restricted or changed areas",
    )
    return sorted(names[n] for n in active)


def schedule(plan, area, curve, rows):
    require(rows.keys() == curve.keys(), "Incomplete age bands")
    base = int(rows["21"]["monthly_cents"])
    previous = (0, 0)
    result = {}
    for band, factor in curve.items():
        r = rows[band]
        standard, tobacco = int(r["monthly_cents"]), int(r["tobacco_monthly_cents"])
        require(
            r["tobacco_rule"] == "Tobacco User/Non-Tobacco User"
            and 0 < standard <= tobacco
            and standard >= previous[0]
            and tobacco >= previous[1],
            "Invalid or decreasing price",
        )
        previous = standard, tobacco
        under21 = band in {"0-14", "15", "16", "17", "18", "19", "20"}
        require((standard == tobacco) == under21, "Review tobacco bands")
        result[band] = [
            standard - model(plan, area, factor),
            standard
            - int((base * factor).quantize(Decimal(1), rounding=ROUND_HALF_UP)),
            tobacco
            - (
                standard
                if under21
                else int(
                    (standard * Decimal("1.15")).quantize(
                        Decimal(1), rounding=ROUND_HALF_UP
                    )
                )
            ),
        ]
    return result


def conditional_limits(vid, title, first):
    raw = " ".join(first.split())
    cls = {"02": "Zero", "03": "Limited"}[vid[-2:]]
    require(
        all(
            s in raw
            for s in (
                f"SBC-{vid}-2027",
                "01/01/2027",
                "12/31/2027",
                title + ": " + cls + " Cost Sharing Plan Variation",
                "Important Questions",
            )
        ),
        "Variant evidence " + vid,
    )
    body = raw.split("Important Questions", 1)[1]
    amounts = [int(s.replace(",", "")) for s in re.findall(r"\$([\d,]+)", body)]
    if cls == "Zero":
        require(
            amounts == [0]
            and "Not Applicable." in body
            and "does not have an out-of-pocket limit" in body,
            "Zero cost sharing changed",
        )
        return {"deductible_usd": 0, "oop_applicability": "Not Applicable"}
    require(
        len(amounts) == 5
        and amounts[0] == 0
        and "$0 at Indian Health Care Provider (IHCP)" in body
        and "IHCP referral at non-IHCP" in body
        and "For network providers:" in body,
        "Limited cost sharing changed",
    )
    _, ded, family, oop, total = amounts
    require(
        0 <= ded <= oop and family == 2 * ded and total == 2 * oop, "Unexpected limits"
    )
    return {
        "ihcp_or_ihcp_referral_deductible_usd": 0,
        "other_deductible_usd": [ded, family],
        "network_oop_usd": [oop, total],
    }


def additional(grid, sbcs):
    attempts = [
        json.loads(s) for s in (CACHE / "attempts.jsonl").read_text().splitlines()
    ]
    records = {r["file"]: r for r in attempts}
    out = {}
    for vid in sorted(grid.keys() - sbcs.keys()):
        title = grid[vid]["PlanMktgName1"].strip() + (
            " + Vision + Adult Dental" if vid.startswith("72001KY003") else ""
        )
        path = CACHE / (vid + ".pdf")
        rec = records[path.name]
        require(
            rec["url"] == rec["final"] == f"https://api.centene.com/SBC/2027/{vid}.pdf"
            and rec["status"] == 200
            and digest(path) == rec["sha256"],
            "Missing issuer SBC",
        )
        first = pdf(path).split("\f")[0]
        terms = conditional_limits(vid, title, first)
        out[vid] = {
            "name": title,
            "category": grid[vid]["BGCSRVariance"],
            "source": rec["url"],
            "source_sha": rec["sha256"],
            "at": rec["at"],
            "limits": terms,
        }
    require(len(out) == 44, "Missing special variants")
    return out


def review():
    for f, sha in INPUTS.items():
        require(digest(f) == sha, f"Input changed: {f}")
    plans = {pid: r for pid, r in urr("KY", 2027).items() if r["issuer"] == "72001"}
    rbis = unique(ky(AREAS / "plans.csv"), lambda r: r["hios_id"])
    require(plans.keys() == rbis.keys() and len(plans) == 22, "Plan universe")
    ids = plans.keys()
    counties = county_review(ids)
    with (CACHE / "grid.csv").open(encoding="utf-8-sig") as f:
        grid = unique(
            (
                r
                for r in csv.DictReader(f)
                if r["State"] == "KY"
                and r["HiosID"][:-3] in ids
                and not r["HiosID"].endswith("-00")
            ),
            lambda r: r["HiosID"],
        )
    sbcs = unique(json.loads(STANDARDS.read_bytes())["plans"], lambda r: r["id"])
    require(
        sbcs.keys() == HASHES.keys() and {pid + "-01" for pid in ids} <= sbcs.keys(),
        "SBC identity drift",
    )
    for vid, sbc in sbcs.items():
        pid = vid[:-3]
        title = grid[vid]["PlanMktgName1"].strip() + (
            " + Vision + Adult Dental" if pid.startswith("72001KY003") else ""
        )
        require(
            title == sbc["name"] == rbis[pid]["name"]
            and title.replace("$0 Rx", "0 Rx") == plans[pid]["name"]
            and sbc["source"] == f"https://api.centene.com/SBC/2027/{vid}.pdf",
            "Variant name or URL mismatch",
        )
    curve = ages(pdf(ANTHEM))
    prices = {}
    for r in ky(PRICES):
        bands = prices.setdefault((r["hios_id"], r["area"]), {})
        require(r["age_band"] not in bands, "Duplicate age")
        bands[r["age_band"]] = r
    require(
        prices.keys() == {(pid, str(i)) for pid in ids for i in range(1, 9)},
        "Schedule universe",
    )
    checks = {
        f"{pid}/{area}": schedule(plans[pid], area, curve, rows)
        for (pid, area), rows in prices.items()
    }
    return {
        "private": True,
        "year": 2027,
        "reviewed_at": datetime.now(UTC).isoformat(),
        "verified_offers_added": 0,
        "reason": "Issuer warns that plans may vary by county. Map asset dated 2026. Preliminary CMS schedules only.",
        "inputs": {str(f): h for f, h in INPUTS.items()},
        "attempts": str(CACHE / "attempts.jsonl"),
        "matching_carrier_counties": counties,
        "preliminary_pairs": len(ids) * len(counties),
        "issuer_sbcs": {v: {**r, "source_sha": HASHES[v]} for v, r in sbcs.items()},
        "conditional_variants": additional(grid, sbcs),
        "residual_columns": ["urr_model", "age_21_model", "observed_tobacco_pattern"],
        "residuals_cents": checks,
        "residual_ranges_cents": [
            [min(d), max(d)]
            for d in zip(
                *(a for bands in checks.values() for a in bands.values()), strict=True
            )
        ],
    }


def main():
    result = review()
    with reservation(10_000_000) as root:
        out = data_directory(root / "staging/national-coverage")
        path = tempfile.mkdtemp(prefix="ky-ambetter-review-", dir=out)
        (out / path / "review.json").write_text(json.dumps(result, indent=2) + "\n")
        print(
            path,
            len(result["issuer_sbcs"]),
            len(result["conditional_variants"]),
            len(result["residuals_cents"]),
        )


if __name__ == "__main__":
    main()
