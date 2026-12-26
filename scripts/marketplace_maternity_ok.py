"""Bailey Medical Center. Retained UHC product evidence, never direct pricing."""

import hashlib
import html
import json
import re
import subprocess

from scripts.marketplace_maternity import CMS_SHA, SOURCE, eligible
from scripts.marketplace_maternity_bind import PIN, PROOF, restore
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

SURVEY = ROOT / "raw/national-coverage/maternal-ok-support-qnczb2mk/outcomes.html"
INDEX = "b7377b6a038e322b85fe99c90c368dde071de244130cb465adfa032ae0ae13b3"
NETWORK = "a36c02be139ef67542f1"
PRODUCTS = {"45480OK005", "45480OK011"}
SHA = "d0532f12e293ac4956ffb6dc73bdbfd2f957e1ed31f0b54717103b988eb34cc6"


def check_survey(content):
    # Submission date only. The birth reporting period may precede 2026.
    text = html.unescape(" ".join(re.sub("<[^>]+>", " ", content).split()))
    require(
        "Bailey Medical Center 10502 N. 110th East Ave Owasso, Oklahoma 74055 Survey Submission Date: June 26, 2026"
        in text
        and "896 live births (i.e., liveborn infants) at this hospital location" in text
        and "rate of Cesarean sections is 22.7%" in text,
        "Service capability drift",
    )


def check_scope(r, structure, attributes):
    require(
        [f["location"] for f in structure["in_network_files"]] == [r["source"]],
        "Oklahoma schedule mismatch",
    )
    products = structure["reporting_plans"]
    require(
        len(products) == 2
        and {p["plan_id"] for p in products} == PRODUCTS
        and all(
            p["plan_market_type"] == "individual"
            and p["plan_id_type"] == "HIOS"
            and p["plan_name"] == "Oklahoma-Provider-Network"
            and p["issuer_name"] == "UnitedHealthcare-of-Oklahoma-Inc"
            for p in products
        ),
        "Oklahoma product conflict",
    )
    plans = set()
    for a in attributes:
        pid = a["StandardComponentId"]
        require(
            a["HIOSProductId"] == pid[:10]
            and pid[:10] in PRODUCTS
            and a["PlanId"].startswith(pid + "-")
            and a["QHPNonQHPTypeId"] == "Both"
            and a["NetworkId"] == "OKN011"
            and a["ServiceAreaId"] == "OKS011"
            and a["MultipleInNetworkTiers"] == "No"
            and a["FirstTierUtilization"] == "100%"
            and not a["SecondTierUtilization"],
            "Oklahoma tier drift",
        )
        plans.add(pid)
    (record,) = r["directory"]
    require(
        len(plans) == 15
        and sorted(plans) == r["plans"]
        and not r["exclude"]
        and sorted(record["plans"])
        == [[pid, "NON-PREFERRED"] for pid in sorted(plans)],
        "Incomplete directory",
    )
    return sorted(plans)


def audit_ok():
    require(
        hashfile(PROOF) == PIN
        and hashfile(SURVEY)
        == "52c98ea69c58c96a9472c0f72b9b76e3c6a2ab6cfb83191319cb71fd7b2d9eb9"
        and hashfile(SOURCE / "cms.csv") == CMS_SHA,
        "Maternity evidence drift",
    )
    check_survey(SURVEY.read_text())
    r = json.loads(PROOF.read_bytes())["OK"]
    n, c, g = TARGETS["OK"]
    en = enrollments()
    require(
        (r["npi"], r["ccn"], r["gid"]) == (n, c, g)
        and r["county"] == "40143"
        and r["sha"] == SHA
        and r["directory_sha"] == DIRECTORIES["OK"][1]
        and eligible(n, c, en[n], en[c], capability()[c])
        and exact_facility(r["directory"], en[n][0])
        and key(r["legal"]) == key(en[n][0]["ORGANIZATION NAME"])
        and key(r["billed"])
        == key(en[n][0]["DOING BUSINESS AS NAME"])
        == "BAILEYMEDICALCENTER"
        and r["directory"][0]["addresses"]
        == [["10502 N 110th East Ave", None, "Owasso", "OK", "74055"]],
        "Bailey facility drift",
    )
    for f in ["plan-attributes", "network", "service-area"]:
        path = RAW / (f + "-puf.zip")
        require(hashfile(path) == INPUTS[path], "CMS plan source drift")
    (network,) = puf("network", "OK", "45480")
    (area,) = [a for a in puf("service-area", "OK", "45480") if a["County"] == "40143"]
    require(
        network["NetworkId"] == "OKN011"
        and area["ServiceAreaId"] == "OKS011"
        and area["PartialCounty"] == "No"
        and not area["ZipCodes"],
        "Oklahoma geography",
    )
    path = ROOT / "archive/blobs/b7" / (INDEX + ".json.zst")
    with subprocess.Popen(["zstdcat", path], stdout=subprocess.PIPE) as f:
        content = f.stdout.read(1000001)
        require(hashlib.sha256(content).hexdigest() == INDEX, "Index mismatch")
    index = json.loads(content)
    require(index["last_updated_on"] == "2027-01-01", "Index month")
    return r, check_scope(
        r, index["reporting_structure"][11], puf("plan-attributes", "OK", "45480")
    )


def apply_ok(db):
    return restore(db, *audit_ok(), NETWORK, "45480")
