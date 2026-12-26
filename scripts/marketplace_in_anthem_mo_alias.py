"""Private UHC MO billing-name review. No admission or direct participation claim."""

import csv
import gzip
import hashlib
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts.marketplace_al_plans import MEMBER, NPPES
from scripts.marketplace_workers import admissions
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

TARGET = {
    "1386619450",
    "1962578609",
    "1720163025",
    "1205837218",
    "1912948308",
    "1003201955",
    "1285664177",
    "1578504056",
    "1053353490",
    "1063494177",
    "1376686600",
    "1427098169",
    "1568481984",
    "1083624647",
}
DIR = ROOT / "raw/parity20/clinicians-ac04b5599112c19c"
SHA = "e8accb28d01207bdb261ce6766dfa7e766601f419d52488391e20ae012249dc6"
RAW = ROOT / "archive/blobs/e8" / (SHA + ".gz")
MATCH = ROOT / "reports/national-discovery/hospital-counties-vsna9bvi/matches.parquet"


def audit():
    r = next(x for x in admissions() if x["state"] == "MO")
    require(r["digest"] == SHA and hashfile(RAW) == SHA, "Source drift")
    report = {n: {"aliases": [], "directory": [], "groups": []} for n in sorted(TARGET)}
    with ZipFile(NPPES) as z:
        require(z.getinfo(MEMBER).file_size < 60000000, "Member size")
        content = z.read(MEMBER)
    member_sha = hashlib.sha256(content).hexdigest()
    for line in content.splitlines():
        if line.split(b",", 1)[0].strip(b'"').decode() in TARGET:
            n, name, kind, date = next(csv.reader([line.decode()]))
            report[n]["aliases"].append([name, kind, date])
    del content
    with gzip.open(RAW) as f:
        for ref in ijson.items(f, "provider_references.item"):
            for g in ref["provider_groups"]:
                for n in TARGET.intersection(map(str, g["npi"])):
                    report[n]["groups"].append(
                        [
                            ref["provider_group_id"],
                            g["tin"]["type"],
                            g["tin"].get("business_name"),
                            len(ref["provider_groups"]),
                            len(g["npi"]),
                        ]
                    )

    with duckdb.connect(
        config={"threads": 1, "memory_limit": "150MB", "max_temp_directory_size": "0GB"}
    ) as d:
        for f in ("providers", "rates", "rate_providers"):
            p = r["folder"] / (f + ".parquet")
            require(hashfile(p) == r["hashes"][p.name], "Normalized drift")
            d.read_parquet(str(p)).create_view(f)
        counts = d.execute(
            """select npi,provider_group_id,business_name,count(distinct billing_code) from providers join rate_providers using(provider_group_id) join rates using(rate_group_id) where npi in (from unnest(?)) and billing_code_type='MS-DRG' and setting='inpatient' and billing_class='institutional' and negotiated_type='negotiated' and negotiation_arrangement='ffs' and modifiers='' and service_codes='' and try_cast(expiration_date as date)>=date '2026-12-25' and negotiated_rate between 1 and 250000 group by all""",
            [sorted(TARGET)],
        ).fetchall()
        for n, g, b, count in counts:
            require(
                any(a[0] == g and a[2] == b for a in report[n]["groups"]), "Group drift"
            )
            report[n].setdefault("admission_groups", []).append([g, b, count])
        for n, org, city, postal, county in d.execute(
            "select npi,organization,city,postal,county from read_parquet(?) where npi in (from unnest(?)) and kind='2' and state='MO'",
            [str(REG / "registry.parquet"), sorted(TARGET)],
        ).fetchall():
            report[n]["registry"] = [org, city, postal, county]
        for n, county, ccn, street in d.execute(
            "select npi,county,ccn,street from read_parquet(?) where npi in (from unnest(?)) and state='MO'",
            [str(MATCH), sorted(TARGET)],
        ).fetchall():
            report[n].setdefault("sites", []).append([county, ccn, street])
    require(
        hashfile(DIR)
        == "d934468a99ca87917ccb52323db3b1736ae85c9a81201dc9ab0f3fbf2e2bdfa1",
        "Directory drift",
    )
    with DIR.open("rb") as f:
        for x in ijson.items(f, "item"):
            if x["npi"] in TARGET and x["type"] == "FACILITY":
                plans = sorted(
                    {
                        (p["plan_id"], p["network_tier"])
                        for p in x["plans"]
                        if 2027 in p["years"]
                        and p["plan_id_type"] == "HIOS-PLAN-ID"
                        and p["plan_id"].startswith("95426MO")
                    }
                )
                report[x["npi"]]["directory"].append(
                    [
                        x["facility_name"],
                        x["facility_type"],
                        x["last_updated_on"],
                        [
                            (a["address"], a["city"], a["zip"])
                            for a in x["addresses"]
                            if a["state"] == "MO"
                        ],
                        plans,
                    ]
                )
    return {
        "source": r["source"],
        "digest": SHA,
        "member": MEMBER,
        "member_sha": member_sha,
        "directory_sha": hashfile(DIR),
        "registry": str(REG),
        "held": report,
        "admitted": 0,
    }


if __name__ == "__main__":
    result = audit()
    with reservation(2000000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="mo-uhc-alias-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        out = folder / "review.json"
        out.write_text(json.dumps(result, sort_keys=True))
        print(out, hashfile(out))
