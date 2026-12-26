"""Reinstate only reviewed Tennessee inferred product maternity observations.

Regenerate the private raw and directory replay with marketplace_maternity_gaps.
Oklahoma is verified separately in marketplace_maternity_ok.
"""

import hashlib
import json
import subprocess

from scripts.marketplace_maternity import CMS_SHA, SOURCE, eligible
from scripts.marketplace_maternity_gaps import (
    DIRECTORIES,
    TARGETS,
    capability,
    enrollments,
    exact_facility,
    key,
)
from scripts.marketplace_ne_plans import INPUTS, RAW, puf
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

PROOF = ROOT / "reports/national-discovery/maternity-review-20teya0t/checks.json"
PIN = "07f8f1dd2a6f0a58781aaa9cebe598d3ef500842173ad7939f9c0b220775a8fb"
SITE = ROOT / "raw/national-coverage/maternal-sites-i9eqs1wi/TN.html"
INDEX = "63e44d3c36b45af01921ff5114d4358a6ea28c59af2a0cf1421e4bcf82699e50"
NETWORK = "d142f349e31bebb0cd86"
PRODUCTS = {"69443TN014", "69443TN018"}
SHA = "4453c5ca013e749f02ece1fd32670c98b92608decdf813c71f249806a0321dad"


def reviewed_ids(r, structure, attributes):
    require(
        [f["location"] for f in structure["in_network_files"]] == [r["source"]],
        "UHC source drift",
    )
    products = structure["reporting_plans"]
    require(
        len(products) == 2
        and {p["plan_id"] for p in products} == PRODUCTS
        and all(
            p["plan_market_type"] == "individual"
            and p["plan_id_type"] == "HIOS"
            and p["plan_name"] == "Tennessee-Provider-Network"
            and p["issuer_name"] == "UnitedHealthcare-Insurance-Company"
            for p in products
        ),
        "Tennessee product drift",
    )
    plans = set()
    for a in attributes:
        pid = a["StandardComponentId"]
        require(
            a["HIOSProductId"] == pid[:10]
            and a["PlanId"].startswith(pid + "-")
            and a["QHPNonQHPTypeId"] == "Both"
            and a["NetworkId"] == "TNN011"
            and a["ServiceAreaId"] == "TNS011"
            and a["MultipleInNetworkTiers"] == "No"
            and a["FirstTierUtilization"] == "100%"
            and not a["SecondTierUtilization"],
            "Tennessee tier drift",
        )
        plans.add(pid)
    (record,) = r["directory"]
    require(
        plans == set(r["plans"]) | set(r["exclude"])
        and r["exclude"] == ["69443TN0140042"]
        and sorted(record["plans"])
        == [[pid, "NON-PREFERRED"] for pid in sorted(r["plans"])],
        "Directory mismatch",
    )
    ids = [p for p in r["plans"] if p[:10] in PRODUCTS]
    require(len(set(ids)) == len(ids) == 13, "Tennessee plan count")
    return ids


def audit():
    require(
        hashfile(PROOF) == PIN
        and hashfile(SITE)
        == "60b1004cc2baa4dce36ebc7dc2203028aee0eb1ba41ffbd863b90731f6910ede"
        and hashfile(SOURCE / "cms.csv") == CMS_SHA,
        "Maternity evidence drift",
    )
    r = json.loads(PROOF.read_bytes())["TN"]
    n, c, g = TARGETS["TN"]
    en = enrollments()
    require(
        (r["npi"], r["ccn"], r["gid"]) == (n, c, g)
        and r["county"] == "47179"
        and r["sha"] == SHA
        and r["directory_sha"] == DIRECTORIES["TN"][1]
        and eligible(n, c, en[n], en[c], capability()[c])
        and exact_facility(r["directory"], en[n][0])
        and key(r["legal"]) == key(r["billed"]) == key(en[n][0]["ORGANIZATION NAME"]),
        "Franklin Woods facility drift",
    )
    for f in ["plan-attributes", "network", "service-area"]:
        path = RAW / (f + "-puf.zip")
        require(hashfile(path) == INPUTS[path], "CMS plan source drift")
    (network,) = puf("network", "TN", "69443")
    (area,) = puf("service-area", "TN", "69443")
    require(
        network["NetworkId"] == "TNN011"
        and area["ServiceAreaId"] == "TNS011"
        and area["CoverEntireState"] == "Yes"
        and not any(area[k] for k in ("County", "PartialCounty", "ZipCodes")),
        "Tennessee geography",
    )
    path = ROOT / "archive/blobs/63" / (INDEX + ".json.zst")
    with subprocess.Popen(["zstdcat", path], stdout=subprocess.PIPE) as f:
        content = f.stdout.read(19000001)
        require(hashlib.sha256(content).hexdigest() == INDEX, "Index mismatch")
    index = json.loads(content)
    require(index["last_updated_on"] == "2027-01-01", "Index month")
    return r, reviewed_ids(
        r, index["reporting_structure"][131], puf("plan-attributes", "TN", "69443")
    )


def apply(db):
    return restore(db, *audit(), NETWORK, "69443")


def restore(db, r, plans, network, issuer):
    state, county, sha = r["state"], r["county"], r["sha"]
    with db:
        for pid in plans:
            require(
                db.execute(
                    "select network from offering where state=? and plan=? and county=? and issuer=?",
                    (state, pid, county, issuer),
                ).fetchone()
                == (network,),
                "Offering drift",
            )
            for code, cents in r["prices"].items():
                unit = (state, county, pid, network, code, sha)
                existing = db.execute(
                    """select network,sha,basket,prior from hospital_unit where state=? and county=? and plan=? and code=?""",
                    (state, county, pid, code),
                ).fetchall()
                require(existing in ([], [(network, sha, 1, 0)]), "Competing service")
                count = db.execute(
                    """delete from admission_hold where state=? and county=? and plan=? and network=? and code=? and sha=? and basket=1 and prior=0 and reason='unverified billing organization'""",
                    unit,
                ).rowcount
                require(count == int(not existing), "Unexpected admissions hold")
                require(
                    db.execute(
                        """update facility set route=?,routed=1 where state=? and county=? and plan=? and npi=? and code=? and cents=? and sha=? and tier='NON-PREFERRED' and updated='2026-12-15' and directory_sha=? and basket=1 and ((route is null and routed=0) or (route=? and routed=1))""",
                        (
                            network,
                            state,
                            county,
                            pid,
                            r["npi"],
                            code,
                            cents,
                            sha,
                            r["directory_sha"],
                            network,
                        ),
                    ).rowcount
                    == 1,
                    "Facility mismatch",
                )
                db.execute(
                    "insert or ignore into hospital_unit values(?,?,?,?,?,?,1,0)", unit
                )
                db.execute(
                    "insert or ignore into contribution values('admission_inferred',?,'integration',?)",
                    (f"{pid}/{county}/{code}", str(PROOF)),
                )
        db.execute(
            "replace into imported values(?,?)",
            (state.lower() + "_maternity", str(PROOF)),
        )
    return len(plans) * len(r["prices"])
