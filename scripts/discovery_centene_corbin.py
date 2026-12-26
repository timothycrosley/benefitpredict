"""Verify and separate office and other outpatient exceptions on 2027 KY base summaries."""

import json
import os
import re
import subprocess

from scripts.discovery_centene_targets_scope import (
    DIR,
    ROOT,
    SBC,
    blob,
    digest,
    require,
)

EOC = {
    "72001KY002": {
        "sha256": "6a57546181d9266abcf175c48d470305e0824c05facac8eb63a7eb01f2258130",
        "pages": [25, 27, 72, 73, 74, 89],
    },
    "72001KY003": {
        "sha256": "2147b14392dd62cd329afc47063d6505023b3503ad04bd9d330a777798f3eef3",
        "pages": [25, 27, 74, 75, 91],
    },
}
SCOPE = "a8fd005fbbc2f7187ac8afacff6ca4bc9eb175613fe167a2b1394fda94494ee4"


def inspect_sbc(sha):
    pdf = blob(ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst"), sha)
    lines = (
        subprocess.check_output(["pdftotext", "-layout", "-", "-"], input=pdf)
        .decode()
        .splitlines()
    )
    j = next(i for i, x in enumerate(lines) if "If you need mental" in x)
    k = next(i for i, x in enumerate(lines) if "If you are pregnant" in x)
    return {
        "mental": lines[j - 4 : k],
        "provider": [
            x for x in lines if "all copayment" in x.lower() or "referral" in x.lower()
        ],
    }


def parse(fields):
    lines = fields["mental"]
    table = " ".join(" ".join(lines).split())
    provider = " ".join(" ".join(fields["provider"]).split())
    require(
        all(
            x in table
            for x in (
                "Prior authorization may be required. Covered No",
                "Limit. (Primary Care Provider (PCP) and other",
                "practitioner office visits do not require prior",
                "authorization.)",
            )
        )
        and any("Outpatient services" in x and "Not covered" in x for x in lines),
        "Office exception changed",
    )
    require(
        "without a referral" in provider
        and "after your deductible has been met, if a deductible applies" in provider,
        "Default rule changed",
    )
    cells = " ".join(
        " ".join(
            x[45:76]
            for x in lines
            if re.search(
                "Office Visit|Copay|deductible|Outpatient|visit;|No charge|apply|Coinsurance",
                x,
                re.IGNORECASE,
            )
        ).split()
    )
    office = cells.split("Office Visit: ")[1].split(" Other Outpatient Services: ")[0]
    other = cells.split(" Other Outpatient Services: ")[1]
    copay = re.fullmatch(r"\$(\d+) Copay / visit; deductible does not apply;", office)
    require(copay or office == "No charge;", "Office benefit format")
    match = re.match(r"(\d+)% Coinsurance", other)
    waived = other.startswith("No charge; deductible does not apply")
    require(
        match or waived or other.startswith("No charge No charge"),
        "Other outpatient format",
    )
    return {
        "office_copay_usd": int(copay[1]) if copay else 0,
        "office_deductible_waived": bool(copay),
        "other_outpatient_coinsurance_pct": int(match[1]) if match else 0,
        "other_outpatient_deductible_waived": waived,
        "non_network_outpatient_covered": False,
        "specialist_referral_required": False,
        "no_stated_visit_cap": True,
        "prior_auth_may_apply": True,
        "office_prior_auth_exception": ["PCP", "other practitioner"],
    }


def build(replay=inspect_sbc):
    require(
        digest(DIR / "sbc.json") == SBC and digest(DIR / "scope.json") == SCOPE,
        "Plan evidence drift",
    )
    plans = json.loads((DIR / "scope.json").read_bytes())["plans"]
    summaries = json.loads((DIR / "sbc.json").read_bytes())
    rows = {}
    for pid, r in summaries.items():
        p = plans[pid]
        require(
            "21235" in p["county_status"]
            and p["source"] == r["url"]
            and p["panel"] == "KYN001",
            "Wrong plan",
        )
        fields = parse(replay(r["sha256"]))
        rows[r["variant"]] = {
            "hios_id": pid,
            "product": pid[:10],
            "prior": p["existing"],
            "source": r["url"],
            "sha256": r["sha256"],
            **fields,
        }
    require(
        len(rows) == 22
        and sum(r["office_deductible_waived"] for r in rows.values()) == 20,
        "Unexpected base schedule",
    )
    for product, v in EOC.items():
        require(
            digest(DIR.parent / "discovery-ky" / (product + ".pdf")) == v["sha256"],
            "EOC drift",
        )
        v["url"] = "https://api.centene.com/EOC/2027/" + product + ".pdf"
    return {
        "checked": "2026-12-25",
        "year": 2027,
        "issuer": "72001",
        "network": "KYN001",
        "service_area": "KYS001",
        "county": "21235",
        "offer_scope": SCOPE,
        "category": "behavioral health",
        "summaries": rows,
        "eoc": EOC,
        "limits": "Base -01 only. Practitioner exception requires state license or certification and in-scope care. Confirm behavioral network, primary diagnosis, medical necessity and schedule. Do not infer a code-specific copay, license status or participation.",
    }


if __name__ == "__main__":
    os.umask(0o077)
    result = build()
    with (DIR / "corbin.json").open("x") as f:
        json.dump(result, f, sort_keys=True)
