"""Offline Rocky Mountain consumer SBC pharmacy controls. No inferred drug amounts."""

import hashlib
import json
import re
from pathlib import Path

from scripts.national_verify import require

RETAIL = Path(__file__).with_name("national_colorado_retail.json")
RETAIL_SHA = "dd5e2a3e1882f2b14bd813866f36b8871f7effa5577b91bc7cf8b9584b811d63"
SEPARATE = {"97879CO0380019", "97879CO0420051", "97879CO0440017"}
LABELS = (
    "Zero Cost- Share Preventive Drugs",
    "Preferred Generic",
    "Preferred Brand",
    "Non-Preferred Brand",
    "Specialty",
)
PROOF = "908363611d9af1a329ed69c5e8b418cb72c79ada3aed584019807deab5be1aef"


def pdf_rows(path, digest):
    import io

    import pdfplumber

    body = path.read_bytes()
    require(hashlib.sha256(body).hexdigest() == digest, "CO consumer SBC changed")
    rows = []
    with pdfplumber.open(io.BytesIO(body), pages=[2, 3, 4]) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for raw in table:
                    row = [" ".join((cell or "").split()) for cell in raw]
                    if len(row) == 5 and row[1].startswith("Tier "):
                        rows.append(row[1:])
    return rows


def charge(text):
    exempt = ", deductible does not apply"
    value = text.removesuffix(exempt)
    if value == "No Charge" and text.endswith(exempt):
        return value
    if re.fullmatch(r"\$[0-9]+ copay /prescription", value):
        result = value.split()[0]
    elif re.fullmatch(r"[0-9]+% coinsurance", value):
        result = value.split()[0]
        if result == "0%":
            result = "No Charge"
    else:
        raise ValueError("Unknown pharmacy term")
    return result if text.endswith(exempt) else result + " after deductible"


def verify_rows(rows):
    require(len(rows) == 5, "Missing prescription tier")
    charges = []
    limits = []
    for n, (row, label) in enumerate(zip(rows, LABELS, strict=True), 1):
        name, inside, outside, note = row
        require(
            name.replace("–", "-") == f"Tier {n} - {label}"
            and outside == "Not Covered",
            "Tier or network scope changed",
        )
        charges.append(charge(inside))
        limits.append(note)
    notes = " ".join(" ".join(limits).replace("’", "'").split()).replace(
        "90- day", "90-day"
    )
    for text in (
        "Retail: One month supply up to a 30-day supply or a 90-day supply at 2.5x the 30-day cost-share.",
        "Mail-Order: Up to a 90-day supply at 2.5x the 30-day cost-share.",
        "Specialty drugs limited to a 30-day supply at a network pharmacy.",
        "Certain drugs may have a preauthorization requirement. If you don't get preauthorization, benefits will not be covered.",
    ):
        require(text in notes, "Supply or authorization exception changed")
    return charges


def separate(pid, terms, cms, tiers):
    if pid not in SEPARATE:
        require(
            terms["drug"] is None and cms["integrated_ded"] == "Yes",
            "Unexpected separate deductible",
        )
        return None
    require(
        terms["drug"]
        == "Yes, Prescription drugs - $4,500 Individual / $9,000 Family Deductible does not apply to Tier 1 and Tier 2 drugs. There are no other deductibles."
        and terms["deductibles"] == [[0, 0]]
        and cms["integrated_ded"] == "No"
        and cms["drug_ded_individual_cents"] == 450000
        and cms["drug_ded_family_cents"] == 900000
        and tiers
        == [
            "No Charge",
            "$25",
            "40% after deductible",
            "45% after deductible",
            "50% after deductible",
        ],
        "Separate pharmacy deductible mismatch",
    )
    return [450000, 900000]


def records(db, reader=None):
    raw = RETAIL.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == RETAIL_SHA, "Retail mapping changed")
    retail = json.loads(raw)
    result = {}
    for (
        pid,
        sbc,
        detail,
    ) in db.execute("""select r.plan,r.terms,d.detail from co_rmhp_design r
        join design_check d on r.plan=d.plan order by r.plan"""):
        r = json.loads(sbc)
        cms = json.loads(detail)
        item = retail[pid]
        require(
            pid not in result
            and r["contract"] == pid + "-01"
            and r["source_sha"] == item["sha256"]
            and r["source"] == f"https://www.uhc.com/ifp/sbc.{pid}-01.en.2027.pdf"
            and cms["plan_id"] == pid
            and cms["effective"] == "2027-01-01"
            and cms["expires"] == "2027-12-31"
            and cms["candidate_2027"]
            and not item["level1"],
            "SBC, year or product scope mismatch",
        )
        tiers = item["tiers"]
        if reader is not None:
            require(
                verify_rows(reader(pid, item["sha256"])) == tiers,
                "Tier charge mismatch",
            )
        pair = separate(pid, r, cms, tiers)
        result[pid] = {
            "contract": r["contract"],
            "source_sha": r["source_sha"],
            "tiers": tiers,
            "drug_deductible_cents": pair,
            "exempt_tiers": [1, 2] if pair else [],
            "supply": "Retail up to 30 days. The 90-day retail or up to 90-day mail option uses 2.5 times the 30-day cost share, subject to drug eligibility.",
            "specialty": "Specialty drugs are limited to 30 days at a network pharmacy.",
            "prior_authorization": "Some drugs require prior authorization for coverage.",
            "outside_network": "Not covered",
        }
    require(len(result) == 38 and SEPARATE <= result.keys(), "Incomplete 2027 roster")
    return result


def digest(result):
    return hashlib.sha256(
        json.dumps(result, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def replay(db, cache):
    """Optional local single pass of the pinned 38 consumer PDFs."""
    return records(db, lambda pid, sha: pdf_rows(cache / (pid + "-01.pdf"), sha))


def load(db):
    """Reuse the pinned replay. No PDF reads during integration."""
    result = records(db)
    require(digest(result) == PROOF, "Colorado pharmacy proof drift")
    return result
