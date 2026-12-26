"""Check historical inpatient maternity capability at a specific billed campus.

CMS SM_7 covers 2025 (released November 2026). A hospital-wide positive alone
does not establish which campus offers delivery. No rate or plan assertions.
"""

import csv
import json
from functools import cache

from scripts.national_address import street_keys
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

SOURCE = ROOT / "raw/national-coverage/maternity-oqnhahou"
ENROLL = ROOT / "reports/national-coordination/discovery/enrollment-v1-hwqck6f0"
CMS_SHA = "bdb6a60ede8f1d25c08bad267dbf4076468fcc112a0480cb56f8a56018143918"
LINK_SHA = "4ce8613fcf6be0c20bcbc5b5586fa3113bb33fa8c645fe66c5885edb123a9314"
AL = "a379f11c84bbf9efda1ac0e2e4eb7e1b4eb363154505fc683dad8ba90d15301e"
METHODIST = "df3e6263c7bcb16666283f9ca5c55fce85daacf9447773ce12341ee632e5cd04"
BELLEVUE = "98952a5843952259ba423f82c40f76172baaf7704233ec74b1a2f066b3f33b6c"
PAIRS = {
    ("1003814971", "010144"): (AL, AL),
    ("1427147883", "280040"): (METHODIST, METHODIST),
    ("1609007525", "280132"): (BELLEVUE, BELLEVUE),
    # Same street, different CCNs. NPI belongs to swing beds at 19Z300.
    ("1013068808", "191300"): (
        "9b155cabdf3ae4f426e2224942edef8efc978cc86d26ee862ac0f1e209c79a4d",
        "13d4d5a539a5534a0e90d8610a683c75ff3263c7c1507ca9362f8bd15bf3ceef",
    ),
}


def eligible(npi, ccn, npi_rows, ccn_rows, measures):
    if npi_rows != ccn_rows or len(npi_rows) != 1:
        return False
    r = npi_rows[0]
    if not (
        r["NPI"] == npi
        and r["CCN"] == ccn
        and r["MULTIPLE NPI FLAG"] == "N"
        and r["PROVIDER TYPE CODE"] == "00-09"
        and r["PRACTICE LOCATION TYPE"] == "MAIN/PRIMARY HOSPITAL LOCATION"
        and r["SUBGROUP - ACUTE CARE"] == "Y"
        and r["REH CONVERSION FLAG"] == "N"
        and not r["ADDRESS LINE 2"]
    ):
        return False
    checks = {}
    for row in measures:
        code = row["Measure ID"]
        if code not in ("SM_7", "PC_02", "PC_07a"):
            continue
        if (
            code in checks
            or (
                row["Facility ID"],
                row["State"],
                row["City/Town"],
                row["ZIP Code"],
                row["Start Date"],
                row["End Date"],
            )
            != (
                ccn,
                r["STATE"],
                r["CITY"],
                r["ZIP CODE"][:5],
                "01/01/2025",
                "12/31/2025",
            )
            or not set(street_keys(row["Address"])).intersection(
                street_keys(r["ADDRESS LINE 1"])
            )
        ):
            return False
        checks[code] = row
    return (
        len(checks) == 3
        and checks["SM_7"]["Score"] == "Yes"
        and all(
            checks[code]["Sample"].isdigit() and int(checks[code]["Sample"]) > 0
            for code in ("PC_02", "PC_07a")
        )
    )


@cache
def _measures():
    path = SOURCE / "cms.csv"
    require(
        hashfile(path) == CMS_SHA and hashfile(ENROLL / "links.json") == LINK_SHA,
        "Maternity evidence changed",
    )
    result = {ccn: [] for _, ccn in PAIRS}
    with path.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row["Facility ID"] in result:
                result[row["Facility ID"]].append(row)
    return result


def verify_maternity(npi, ccn):
    """Require a reviewed billing identity and historical site-level evidence."""
    pins = PAIRS.get((npi, ccn))
    if pins is None:
        return False
    evidence = []
    for key, sha in zip((npi, ccn), pins, strict=True):
        path = ENROLL / (key + ".json")
        require(hashfile(path) == sha, "Hospital enrollment changed")
        evidence.append(json.loads(path.read_bytes()))
    return eligible(npi, ccn, *evidence, _measures()[ccn])
