"""Offline VAS003 partial-county contract audit. No eligibility decisions."""

import csv
import json
import subprocess
from pathlib import Path

from scripts.discovery_rates import digest, require
from scripts.wa_storage import ROOT

EOC = ROOT / "raw/national-discovery/va-eoc-2027"
SBC = ROOT / "raw/national-coverage/va-anthem-ow7gy5ve"
INDEX = ROOT / "raw/national-coverage/va-issuer-gpi5d2pu/anthem-plans"
CMS = Path("build/discovery-ky/rbis")
PINS = {
    INDEX: "1e0f136ca61566e21eb8b43c2856fd704d25d8666453816499953bed27993e1a",
    CMS
    / "plans.csv": "571da8641c195d69f910c55c9d04ba8c1977c40a31cc4e080aa7dc355a5e5901",
    CMS
    / "offerings.csv": "90b98fa6225bbe402bb98dbb3a9d3f55a5ce408c5e44e9546b95512a03385962",
}
NOTICE = "except for the City of Fairfax, the Town of Vienna, and the area east of State Route 123"
RESIDE = "Reside in the Service Area applicable to this Evidence of Coverage."
NETWORK = "Pathway X Tiered Hospital"


def pages(path):
    return [
        " ".join(t.split())
        for t in subprocess.check_output(["pdftotext", "-layout", path, "-"])
        .decode()
        .split("\f")
    ]


def run():
    for path, pin in PINS.items():
        require(digest(path) == pin, "Input changed")
    roster = json.loads(INDEX.read_bytes())
    with (CMS / "plans.csv").open() as f:
        plans = {
            r["hios_id"]: r["name"]
            for r in csv.DictReader(f)
            if r["issuer"] == "88380"
            and r["service_area"] == "VAS003"
            and r["network"] == "VAN001"
        }
    with (CMS / "offerings.csv").open() as f:
        scope = [
            r
            for r in csv.DictReader(f)
            if r["hios_id"] in plans
            and (r["partial"] == "1" or r["county"] in {"51600", "51059"})
        ]
    require(
        len(scope) == len(plans) == 13 and {r["hios_id"] for r in scope} == set(plans),
        "Plan scope",
    )
    require(len({r["zips"] for r in scope}) == 1, "ZIP difference")
    result = []
    for row in scope:
        require(
            row["partial"] == "1"
            and row["county"] == "51059"
            and len(set(row["zips"].split())) == 37,
            "Partial scope",
        )
        pid = row["hios_id"]
        name = plans[pid]
        (rec,) = [r for r in roster if r["plan_id"] == pid and 2027 in r["years"]]
        code = rec["summary_url"][-4:]
        require(
            rec["plan_id_type"] == "HIOS-PLAN-ID"
            and rec["marketing_name"] == name
            and rec["summary_url"].replace("http://", "https://")
            == "https://www.sbc.anthem.com/dps/ccd" + code,
            "Index",
        )
        form = SBC / (code + ".json")
        sbc = SBC / (code + ".pdf")
        eoc = EOC / (code + ".pdf")
        m = json.loads((EOC / (code + ".json")).read_bytes())
        (doc,) = [
            x
            for x in json.loads(form.read_bytes())["data"]
            if x["language"] == "English"
        ]
        require(
            [
                doc[k]
                for k in (
                    "contractCode",
                    "planName",
                    "excngPlnId",
                    "state",
                    "marketUnit",
                    "planType",
                    "coveragePeriod",
                    "networkID",
                )
            ]
            == [
                code,
                name,
                "On",
                "VA",
                "Individual",
                "HMO",
                "01/01/2027 - 12/31/2027",
                NETWORK,
            ],
            "English on-exchange identity",
        )
        url = "https://eoc.anthem.com/eocdps/" + code + "IND01012027"
        require(
            m["sha256"] == digest(eoc)
            and m["sbc_sha256"] == digest(sbc)
            and m["url"] == url
            and m["hios_id"] == pid
            and m["bytes"] == eoc.stat().st_size,
            "File mismatch",
        )
        first = pages(sbc)[0]
        require(
            url in first and name in first and "01/01/2027 - 12/31/2027" in first,
            "Summary",
        )
        text = pages(eoc)
        require(
            name in text[0] and "VA_ONHIX_HMO_01-27 " + code in text[0],
            "Contract identity " + code,
        )
        hits = [
            n
            for n, t in enumerate(text, 1)
            if any(
                s in t.lower() for s in ("fairfax", "vienna", "route 123", "zip code")
            )
        ]
        residence = [n for n, t in enumerate(text, 1) if RESIDE in t]
        require(
            NOTICE in text[0] and hits == [1] and residence, "Recheck geography " + code
        )
        result.append(
            dict(
                **m,
                sbc_form_sha256=digest(form),
                sbc_id=doc["sbcId"],
                network_label=NETWORK,
                notice_page=1,
                residence_pages=residence,
                partial=row,
            )
        )
    require(len({r["code"] for r in result}) == 13, "Contract count")
    return {
        "scope": "Issuer exclusions only. No independent ZIP, address or county eligibility.",
        "notice": NOTICE,
        "residence": RESIDE,
        "inputs": {str(p): h for p, h in PINS.items()},
        "contracts": result,
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
