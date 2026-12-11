"""2027 cost sharing for every plan sold to King County on Washington Healthplanfinder.

Transcribed from each plan's 2027 Summary of Benefits and Coverage (SBC) or schedule of benefits.

Rule shorthand, one per benefit row:
    "$45"    copay, deductible waived          "$800*"  copay after the deductible
    "40%"    coinsurance, deductible waived    "40%*"   coinsurance after the deductible
"""

from __future__ import annotations

import re

ROWS = (
    "pcp", "specialist", "mental", "virtual", "urgent", "er", "lab", "xray", "imaging", "pt", "chiro",
    "acupuncture", "allergy", "dme", "surgery", "facility", "maternity", "inpatient",
    "rx1", "rx2", "rx3", "rx4",
)

CHPW = "https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content/plan"
AMB = "https://api.centene.com/SBC/2027/{}-{}.pdf"
REG = "https://apis.regence.com/v1/publicdocuments/sales/individual/productId/{}/docType/SM/pdf/SBC?brand=blu"
UHC = "https://uhc.com/ifp/sbc.{}-01.en.2027.pdf"
KP = "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/forms/enrollment-guide-en.pdf"


def rule(text: str) -> dict:
    """Parse the shorthand into ``{"copay"|"coins": n, "ded": bool}``."""
    m = re.fullmatch(r"(\$)?([\d.]+)(%)?(\*)?", text.replace(",", ""))
    if not m or bool(m[1]) == bool(m[3]):
        raise ValueError(f"Bad cost-share rule: {text!r}")
    value = float(m[2])
    return {"copay": value, "ded": bool(m[4])} if m[1] else {"coins": value / 100, "ded": bool(m[4])}


def _design(ded: float, moop: float, rows: str, **extra) -> dict:
    """Rows are listed in ROWS order."""
    parts = rows.split()
    if len(parts) != len(ROWS):
        raise ValueError(f"Expected {len(ROWS)} rows, got {len(parts)}")
    return {"deductible": ded, "oop_max": moop, "rules": dict(zip(ROWS, map(rule, parts))), **extra}


def _flat(share: str, rx: str) -> str:
    """Every medical row shares one rule; four drug tiers follow."""
    return " ".join([share] * 18) + " " + rx


_TWO_FOR_A_DOLLAR = [
    {"rows": ["pcp", "acupuncture", "chiro"], "count": 2, "copay": 1},
    {"rows": ["mental"], "count": 2, "copay": 1},
]

# Washington's standard ("Cascade") designs: identical cost sharing at every insurer.
#                              pcp spec mental virt urg er    lab  xray img   pt   chiro acu allergy dme surgery facility maternity inpatient rx1 rx2 rx3 rx4
CASCADE: dict[str, dict] = {
    "bronze": _design(7000, 11800, "$45 $100 $45 $45 $100 40%* 40%* 40%* 40%* 40%* $45 $45 $100 40%* 40%* 40%* $45 40%* $32 40%* 40%* 40%*", first=_TWO_FOR_A_DOLLAR, source=f"{CHPW}/bronze/CHPW_Individual_and_Family_CascadeSelect_SOB_Bronze_2027.pdf"),
    "silver": _design(2800, 11200, "$20 $65 $20 $20 $65 $800* $40 $65 30%* $40 $20 $20 $65 30%* $200* $600* $20 $800* $25 $75 $250* $250*", first=_TWO_FOR_A_DOLLAR, source=f"{CHPW}/silver/CHPW_Individual_and_Family_CascadeSelect_SOB_Silver_2027.pdf"),
    "vital": _design(2200, 11000, "$15 $40 $15 $15 $35 $800* $30 $30 $300* $30 $15 $15 $40 20%* $75* $350* $15 $650* $10 $75 20%* 20%*", source=f"{CHPW}/gold/CHPW_Individual_and_Family_CascadeSelect_SOB_Vital_Gold_2027.pdf"),
    "complete": _design(1700, 7000, "$15 $40 $15 $15 $35 $450* $30 $30 $300* $25 $15 $15 $40 20%* $75* $350* $15 $525 $10 $60 $100 $100", source=f"{CHPW}/gold/CHPW_Individual_and_Family_CascadeSelect_SOB_Complete_Gold_2027.pdf"),
}

# Cost-sharing reductions: the same Silver plan with lower costs, unlocked by income.
CASCADE_SILVER_CSR: dict[str, dict] = {
    "73": _design(2600, 9600, "$20 $65 $20 $20 $65 $800* $40 $65 30%* $40 $20 $20 $65 30%* $200* $600* $20 $800* $20 $75 $250* $250*", first=_TWO_FOR_A_DOLLAR, source=AMB.format("61836WA0050037", "04")),
    "87": _design(550, 4000, "$5 $20 $5 $5 $30 $425* $20 $30 20%* $20 $5 $5 $20 20%* $120* $325* $5 $425* $10 $35 $160 $160", first=_TWO_FOR_A_DOLLAR, source=AMB.format("61836WA0050037", "05")),
    "94": _design(0, 4000, "$1 $15 $1 $1 $15 $225 $15 $20 15% $15 $1 $1 $15 15% $65 $100 $1 $100 $5 $15 $35 $35", source=AMB.format("61836WA0050037", "06")),
}

# Non-standard plans, keyed by HIOS plan id.
OTHER: dict[str, dict] = {
    "61836WA0050008": _design(1450, 7500, "$15 $35 $15 $0 $35 20%* $15 20%* 20%* 20%* $15 $15 $35 20%* 20%* 20%* 20%* 20%* $15 $30 25%* 30%*", assumed=["chiro", "acupuncture", "allergy"], source=AMB.format("61836WA0050008", "01"), tip="A short list of preferred generics costs $3 instead of $15."),
    "80473WA0540001": _design(12000, 12000, _flat("$0*", "$0* $0* $0* $0*"), first=[{"rows": ["pcp", "mental"], "count": 3, "copay": 0}], source=KP, catastrophic=True),
    "80473WA1000017": _design(5500, 8550, "40%* 40%* 40%* $0* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 50%* 50%* 50%* 50%*", assumed=["pt", "allergy", "dme"], source=KP),
    "80473WA1000020": _design(6500, 11000, "$50 $90 $50 $0 $90 40%* $85 $90 40%* $90 $50 $50 $90 40%* $0* $950* 40%* 40%* $30 40%* 50%* 50%*", assumed=["pt", "allergy", "dme"], source=KP),
    "80473WA1000002": _design(1000, 8000, "$10 $45 $10 $0 $45 30%* $40 $45 30%* $45 $10 $10 $45 30%* $0* $450* 30%* 30%* $10 $40 40%* 50%*", assumed=["pt", "allergy", "dme"], source=KP),
    "80473WA1000013": _design(2100, 7000, "$20* $40* $20* $0* $45* 20%* 20%* 20%* 20%* $40* $20* $20* $40* 20%* 20%* 20%* 20%* 20%* $20* 20%* 50%* 50%*", assumed=["pt", "allergy", "dme"], source=KP, hsa=True),
    "49831WA1940001": _design(1500, 6800, "$15 $45 $45 $15 $45 30%* 30%* 30%* 30%* 30%* $15 $15 $45 30%* 30%* 30%* 30%* 30%* $10 30%* 45%* 50%*", first=[{"rows": ["pcp"], "count": 2, "copay": 1}], assumed=["virtual", "pt", "chiro", "acupuncture", "allergy", "dme"], stale="Premera has not posted a 2027 benefit summary for this plan. Its 2027 premium and deductible are confirmed; copays and the out-of-pocket limit are from 2026.", source="https://www.premera.com/documents/045675_2026.pdf"),
    "49831WA1940003": _design(6800, 8400, _flat("40%*", "40%* 40%* 40%* 50%*"), assumed=["virtual", "pt", "chiro", "acupuncture", "allergy", "dme"], stale="Premera has not posted a 2027 benefit summary for this plan. Its 2027 premium and deductible are confirmed; copays and the out-of-pocket limit are from 2026.", source="https://www.premera.com/documents/045690_2026.pdf"),
    "87718WA2170004": _design(9000, 12000, _flat("10%*", "$15 30%* 40%* 50%*"), first=[{"rows": ["pcp", "specialist", "urgent"], "count": 4, "copay": 60}], assumed=["virtual", "chiro", "acupuncture", "allergy"], source=REG.format("WMW30942")),
    "87718WA2170028": _design(10000, 12000, _flat("50%*", "20%* 30%* 40%* 50%*"), assumed=["virtual", "chiro", "acupuncture", "allergy"], source=REG.format("WMW30973")),
    "62650WA0020005": _design(11750, 11750, "0%* 0%* 0%* $0 " + " ".join(["0%*"] * 18), assumed=["chiro", "acupuncture", "allergy"], source=UHC.format("62650WA0020005")),
    "62650WA0020006": _design(7600, 11500, "$40 $100 40% $0 $60 $1000* $30 40%* 40%* $100 $100 $100 $100 40%* 40%* 40%* 40%* 40%* $10 40%* 45%* 50%*", assumed=["chiro", "acupuncture", "allergy"], source=UHC.format("62650WA0020006"), tip="Labs and scans at a hospital cost far more than at a free-standing center on this plan."),
    "62650WA0020017": _design(0, 11800, "$20 $40 $45 $0 $30 $900 $30 $65 $275 $50 $50 $50 $40 30% $400 $500 $0 $2500 $15 $85* 40%* 50%*", rx_deductible=3200, max_days=3, assumed=["chiro", "acupuncture", "allergy"], source=UHC.format("62650WA0020017"), tip="Labs and scans at a hospital cost about twice what a free-standing center costs on this plan."),
    "62650WA0020020": _design(1000, 9000, "$10 $40 $35 $0 $15 $500* $10 $65* $300* $35* $35* $35* $40 45%* $300* $300* $0* $1500* $3 $60 30%* 40%*", max_days=3, assumed=["chiro", "acupuncture", "allergy"], source=UHC.format("62650WA0020020"), tip="Labs and scans at a hospital cost far more than at a free-standing center on this plan."),
}

# Insurers whose own virtual-care service is free on their standard plans (stated in plan documents).
FREE_VIRTUAL = {"ambetter", "kaiser", "uhc"}


def design_for(plan_id: str, name: str, metal: str) -> tuple[str, dict]:
    """Return ``(design key, design)`` for a King County exchange plan."""
    if plan_id in OTHER:
        return plan_id, OTHER[plan_id]
    if "Cascade" not in name:
        raise KeyError(f"No benefits on file for {plan_id} {name}")
    key = "vital" if "Vital" in name else "complete" if "Complete" in name else metal.lower()
    return key, CASCADE[key]
