"""Local UHC 40220 facility denominator and hospital source leads, no provider scan."""

import csv
import json

import duckdb

from scripts.discovery_centene_geography import CMS, DEST, HOSP, PINS
from scripts.discovery_rates import digest, require

FAC = DEST / "admission-links-3i9iwul7/facilities.parquet"
DIR = DEST / "facility-directory-jqhgoes4/TX.parquet"
SETTINGS = DEST / "uhc-settings-fbvgzr3i/settings.json"
PROBES = DEST / "uhc-hpt-w_9y4shh/attempts.json"
MEMORIAL = DEST / "uhc-memorial-72_zvyz1/evidence.json"
FILES = {
    FAC: "45d1a6e37aa87fa5813925d5b9351cf4696644c4c748ef8f6ec2a70ee0a42014",
    DIR: "2e0d5cef5e7648edecdcbdd096e6c3685336cc784fba6cfcebcfa11967c1e40a",
    SETTINGS: "34c14e2bea71093d2269f5feb2354329eacc507650b91f7a11247a5f7a7eb574",
    PROBES: "6a806b8454b4c14cd8826ecc616a56cb09b437e666951bebb8ad53ce588975d9",
    MEMORIAL: "0fe4d9c66b70e22f53e42037a29a637a865105a4b426a88834dd6900321aed9b",
    HOSP: PINS[HOSP],
    CMS: PINS[CMS],
}


def run():
    for file, pin in FILES.items():
        require(digest(file) == pin, "Input changed " + file.name)
    with CMS.open(encoding="utf-8-sig") as f:
        cms = {r["Facility ID"]: r for r in csv.DictReader(f) if r["State"] == "TX"}
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "80MB", "temp_directory": ""}
    ) as db:
        n = db.execute(
            """select count(distinct npi),count(distinct county) from (select county,unnest(npis) npi from read_parquet(?) where state='TX' and setting='inpatient' and billing_class='institutional' and starts_with(code,'MS-DRG-'))""",
            [str(FAC)],
        ).fetchone()
        require(n == (40, 34), "Admission roster")
        db.execute(
            """create temp table sub as select distinct npi,county,postal,plan_id,routed,tier from read_parquet(?) where starts_with(plan_id,'40220TX')""",
            [str(DIR)],
        )
        require(
            db.execute(
                """select count(distinct npi),count(distinct (plan_id,county)) filter(where routed),count(distinct (plan_id,county)) filter(where routed is null),bool_and(tier='NON-PREFERRED') from sub"""
            ).fetchone()
            == (19, 219, 6, True),
            "Tier scope",
        )
        rows = db.execute(
            """select npi,county,postal,ccn, list(distinct plan_id order by plan_id) filter(where routed),list(distinct plan_id order by plan_id) filter(where routed is null)
  from sub left join read_parquet(?) using(npi,county,postal) group by all order by county,npi""",
            [str(HOSP)],
        ).fetchall()
    leads = []
    for npi, county, postal, ccn, routed, held in rows:
        facility = cms.get(ccn, {})
        leads.append(
            {
                "npi": npi,
                "county": county,
                "postal": postal,
                "ccn": ccn,
                "name": facility.get("Facility Name"),
                "emergency": facility.get("Emergency Services"),
                "routed": routed,
                "unrouted": held,
            }
        )
    require(
        len(leads) == 19 and sum(t["emergency"] == "Yes" for t in leads) == 14,
        "CMS linkage",
    )
    panels = [
        r
        for r in json.loads(SETTINGS.read_bytes())
        if any(p.startswith("40220TX") for p in r["routed_candidates"])
    ]
    require(
        len(panels) == 3
        and all(
            t["setting"] == "inpatient" and t["billing_class"] == "institutional"
            for r in panels
            for t in r["terms"]
        ),
        "Reassess outpatient scope",
    )
    probes = json.loads(PROBES.read_bytes())
    memorial = json.loads(MEMORIAL.read_bytes())
    return {
        "scope": "Selected inpatient hospital roster only. All 19 non-preferred. No eligibility, service or price inference.",
        "pins": {str(k): v for k, v in FILES.items()},
        "hospital_leads": leads,
        "inpatient_only": [
            [r["url"], sum(t["rows"] for t in r["terms"])] for r in panels
        ],
        "prior_indexes": {r["url"]: len(r["links"]) for r in probes if "links" in r},
        "memorial_city": [r for r in memorial["breakdown"] if "united" in r["payer"]],
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
