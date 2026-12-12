"""Cost sharing for every 2026 and 2027 plan sold to King County on Washington Healthplanfinder.

Transcribed from each plan's Summary of Benefits and Coverage (SBC) or schedule of benefits.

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

PREMERA_BRONZE = "$50 $100* $75 $50 $100* 40%* 40%* 40%* 40%* $100* $50 $50 $100* 40%* 40%* 40%* 40%* 40%* $35 40%* 45%* 50%*"

# Premera's on-exchange documents, indexed at
# https://www.premera.com/visitor/summary-benefits-coverage/individual
def _premera_2027(code: str, kind: str = "SBC") -> str:
    return (
        "https://apim.ag.prod.premera.net/api/v1.0/Document/Visitor/PBC%20WA/2027/"
        f"MCA%20PBC%20WA%20Individual%20FINR%20{kind}%20with%20PBC%20WA%20On%20Exchange%20%28{code}%29.pdf"
    )


# Non-standard plans, keyed by HIOS plan id.
OTHER: dict[str, dict] = {
    "61836WA0050008": _design(1450, 9500, "$15 $35 $15 $0 $35 20%* $15 20%* 20%* 20%* $15 $15 $35 20%* 20%* 20%* 20%* 20%* $15 $30 25%* 30%*", assumed=["chiro", "acupuncture", "allergy"], source=AMB.format("61836WA0050008", "01"), tip="A short list of preferred generics costs $3 instead of $15."),
    "80473WA0540001": _design(12000, 12000, _flat("$0*", "$0* $0* $0* $0*"), first=[{"rows": ["pcp", "mental"], "count": 3, "copay": 0}], source=KP, catastrophic=True),
    "80473WA1000017": _design(5500, 8550, "40%* 40%* 40%* $0* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 50%* 50%* 50%* 50%*", assumed=["pt", "allergy", "dme"], source=KP),
    "80473WA1000020": _design(6500, 11000, "$50 $90 $50 $0 $90 40%* $85 $90 40%* $90 $50 $50 $90 40%* $0* $950* 40%* 40%* $30 40%* 50%* 50%*", assumed=["pt", "allergy", "dme"], source=KP),
    "80473WA1000002": _design(1000, 8000, "$10 $45 $10 $0 $45 30%* $40 $45 30%* $45 $10 $10 $45 30%* $0* $450* 30%* 30%* $10 $40 40%* 50%*", assumed=["pt", "allergy", "dme"], source=KP),
    "80473WA1000013": _design(2100, 7000, "$20* $40* $20* $0* $45* 20%* 20%* 20%* 20%* $40* $20* $20* $40* 20%* 20%* 20%* 20%* 20%* $20* 20%* 50%* 50%*", assumed=["pt", "allergy", "dme"], source=KP, hsa=True),
    "49831WA1940001": _design(1500, 7000, "$15 $45 $45 $15 $45 30%* 30%* 30%* 30%* $45 $45 $45 30%* 30%* 30%* 30%* 30%* 30%* $10 30%* 45%* 50%*", first=[{"rows": ["pcp"], "count": 2, "copay": 1}], assumed=["virtual"], source=_premera_2027("6adac2f2f1")),
    "49831WA1940003": _design(6800, 9600, "$50 $100* $75 $50 $100* 40%* 40%* 40%* 40%* $100* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 40%* $35 40%* 45%* 50%*", first=[{"rows": ["pcp"], "count": 2, "copay": 1}], assumed=["virtual"], source=_premera_2027("6adac2f476")),
    "87718WA2170004": _design(9000, 12000, "10%* 10%* 10%* $0 " + " ".join(["10%*"] * 14) + " $15 30%* 40%* 50%*", first=[{"rows": ["pcp", "specialist", "urgent"], "count": 4, "copay": 60}], assumed=["allergy"], source=REG.format("WMW30942")),
    "87718WA2170028": _design(10000, 12000, _flat("50%*", "20%* 30%* 40%* 50%*"), assumed=["allergy"], source=REG.format("WMW30973")),
    "62650WA0020005": _design(11750, 11750, "0%* 0%* 0%* $0 " + " ".join(["0%*"] * 18), assumed=["chiro", "acupuncture", "allergy"], source=UHC.format("62650WA0020005")),
    "62650WA0020006": _design(7600, 11500, "$40 $100 40% $0 $60 $1000* $30 40%* 40%* $100 $100 $100 $100 40%* 40%* 40%* 40%* 40%* $10 40%* 45%* 50%*", assumed=["chiro", "acupuncture", "allergy"], source=UHC.format("62650WA0020006"), hospital={"lab": rule("$150"), "xray": rule("50%*"), "imaging": rule("50%*")}, tip="Labs and scans at a hospital cost far more than at a free-standing center on this plan."),
    "62650WA0020017": _design(0, 11800, "$20 $40 $45 $0 $30 $900 $30 $65 $275 $50 $50 $50 $40 30% $400 $500 $0 $2500 $15 $85* 40%* 50%*", rx_deductible=3200, max_days=3, assumed=["chiro", "acupuncture", "allergy"], source=UHC.format("62650WA0020017"), hospital={"lab": rule("$110"), "xray": rule("$120"), "imaging": rule("$600"), "surgery": rule("$750")}, tip="Labs and scans at a hospital cost about twice what a free-standing center costs on this plan."),
    "62650WA0020020": _design(1000, 9000, "$10 $40 $35 $0 $15 $500* $10 $65* $300* $35* $35* $35* $40 45%* $300* $300* $0* $1500* $3 $60 30%* 40%*", max_days=3, assumed=["chiro", "acupuncture", "allergy"], source=UHC.format("62650WA0020020"), hospital={"lab": rule("$65"), "xray": rule("$120*"), "surgery": rule("$450*")}, tip="Labs and scans at a hospital cost far more than at a free-standing center on this plan."),
}

# ------------------------------------------------------------------------------------------ 2026

CASCADE_2026: dict[str, dict] = {
    "bronze": _design(6000, 10150, "$40 $100 $40 $40 $100 40%* 40%* 40%* 40%* 40%* $40 $40 $100 40%* 40%* 40%* $40 40%* $32 40%* 40%* 40%*", first=_TWO_FOR_A_DOLLAR, source=f"{CHPW}/bronze/CHPW_Individual_and_Family_CascadeSelect_SOB_Bronze_2026.pdf"),
    "silver": _design(2500, 9750, "$20 $65 $20 $20 $65 $800* $40 $65 30%* $40 $20 $20 $65 30%* $200* $600* $20 $800* $25 $75 $250* $250*", first=_TWO_FOR_A_DOLLAR, source=f"{CHPW}/silver/CHPW_Individual_and_Family_CascadeSelect_SOB_Silver_2026.pdf"),
    "vital": _design(1900, 8800, "$15 $40 $15 $15 $35 $800* $30 $30 $300* $30 $15 $15 $40 20%* $75* $350* $15 $650 $10 $75 $200* $200*", source=f"{CHPW}/gold/CHPW_Individual_and_Family_CascadeSelect_SOB_Vital_Gold_2026.pdf"),
    "complete": _design(1000, 7000, "$15 $40 $15 $15 $35 $450* $20 $30 $300* $25 $15 $15 $40 20%* $75* $350* $15 $525 $10 $60 $100 $100", source=f"{CHPW}/gold/CHPW_Individual_and_Family_CascadeSelect_SOB_Complete_Gold_2026.pdf"),
}
AMB_2026 = AMB.replace("/2027/", "/2026/")
UHC_2026 = UHC.replace(".2027.", ".2026.")
KP_2026 = "https://business.kaiserpermanente.org/content/dam/kp/ccp/documents/health-plans/guidelines-kpif-enrollment-guide-en-wa-2026-broker.pdf"
CASCADE_SILVER_CSR_2026: dict[str, dict] = {
    "73": _design(2500, 7950, "$20 $65 $20 $20 $65 $800* $40 $65 30%* $40 $20 $20 $65 30%* $200* $600* $20 $800* $24 $75 $250* $250*", first=_TWO_FOR_A_DOLLAR, source=AMB_2026.format("61836WA0050037", "04")),
    "87": _design(750, 2850, "$5 $30 $5 $5 $30 $425* $20 $40 20%* $20 $5 $5 $30 20%* $120* $325* $5 $425* $12 $35 $160 $160", first=_TWO_FOR_A_DOLLAR, source=AMB_2026.format("61836WA0050037", "05")),
    "94": _design(0, 2400, "$1 $15 $1 $1 $15 $150 $5 $15 15% $5 $1 $1 $15 15% $25 $100 $1 $100 $5 $12 $35 $35", source=AMB_2026.format("61836WA0050037", "06")),
}
_ALT = ["chiro", "acupuncture", "allergy"]
_KP_GAPS = ["pt", "allergy", "dme"]
_LIFEWISE = "https://www.lifewise.com/health-plans-2026-essential-{}/"
_TWO_PCP = [{"rows": ["pcp"], "count": 2, "copay": 1}]
OTHER_2026: dict[str, dict] = {
    "61836WA0050007": _design(8200, 8200, "$30 $60 $30 $0 $50 0%* 0%* 0%* 0%* 0%* $30 $30 $60 0%* 0%* 0%* 0%* 0%* $15 $50 0%* 0%*", assumed=_ALT, source=AMB_2026.format("61836WA0050007", "01")),
    "61836WA0050008": _design(1450, 7500, "$15 $35 $15 $0 $35 20%* $15 20%* 20%* 20%* $15 $15 $35 20%* 20%* 20%* 20%* 20%* $15 $30 25%* 30%*", assumed=_ALT, source=AMB_2026.format("61836WA0050008", "01")),
    "80473WA0540001": _design(10600, 10600, _flat("$0*", "$0* $0* $0* $0*"), first=[{"rows": ["pcp", "mental"], "count": 3, "copay": 0}], source=KP_2026),
    "80473WA0780001": _design(5500, 7500, "40%* 40%* 40%* $0* " + " ".join(["40%*"] * 14) + " 40%* 40%* 50%* 50%*", assumed=_KP_GAPS, source=KP_2026),
    "80473WA0990001": _design(6500, 10100, "$50 $85 $50 $0 $85 40%* $85 $85 40%* $85 $50 $50 $85 40%* $0* $950* 40%* 40%* $30 40%* 50%* 50%*", assumed=["allergy"], source=KP_2026),
    "80473WA1000001": _design(2500, 9200, "$15 $60 $15 $0 $60 35%* $60 $60 35%* $60 $15 $15 $60 35%* $0* $600* 35%* 35%* $20 40%* 50%* 50%*", assumed=_KP_GAPS, source=KP_2026),
    "80473WA1000002": _design(1000, 7500, "$10 $45 $10 $0 $45 30%* $40 $40 30%* $45 $10 $10 $45 30%* $0* $400* 30%* 30%* $10 $40 40%* 50%*", assumed=_KP_GAPS, source=KP_2026),
    "80473WA1000013": _design(2100, 6100, "$15* $30* $15* $0* $45* 20%* 20%* 20%* 20%* $30* $15* $15* $30* 20%* 20%* 20%* 20%* 20%* $20* 20%* 50%* 50%*", assumed=_KP_GAPS, source=KP_2026, hsa=True),
    "38498WA0320001": _design(800, 7600, "$30 $60 $60 $30 $60 30%* 30%* 30%* 30%* 30%* $30 $30 $60 30%* 30%* 30%* 30%* 30%* $10 30%* 40%* 50%*", assumed=["virtual", "dme", *_ALT], source=_LIFEWISE.format("gold")),
    "38498WA0320004": _design(3000, 8375, "$25 $60 $60 $25 $60 30%* 30%* 30%* 30%* 30%* $25 $25 $60 30%* 30%* 30%* 30%* 30%* $20 30%* 40%* 50%*", assumed=["virtual", "dme", *_ALT], source=_LIFEWISE.format("silver")),
    "38498WA0320003": _design(6500, 9200, "$50 $110* $75 $50 $110* 35%* 35%* 35%* 35%* 35%* $50 $50 $110* 35%* 35%* 35%* 35%* 35%* $35 35%* 40%* 50%*", assumed=["virtual", "dme", *_ALT], source=_LIFEWISE.format("bronze")),
    "49831WA1940001": _design(1500, 6800, "$15 $45 $45 $15 $45 30%* 30%* 30%* 30%* $45 $15 $15 $45 30%* 30%* 30%* 30%* 30%* $10 30%* 45%* 50%*", first=_TWO_PCP, assumed=["virtual", *_ALT], source="https://www.premera.com/documents/045675_2026.pdf"),
    "49831WA1940003": _design(6650, 8800, PREMERA_BRONZE, first=_TWO_PCP, assumed=["virtual", *_ALT], source="https://www.premera.com/documents/045681_2026.pdf"),
    "49831WA1940004": _design(4500, 7600, "$25 $65 $65 $25 $65 30%* 30%* 30%* 30%* $40 $25 $25 $65 30%* 30%* 30%* 30%* 30%* $15 30%* 45%* 50%*", first=_TWO_PCP, assumed=["virtual", *_ALT], source="https://www.premera.com/documents/045683_2026.pdf"),
    "49831WA1940008": _design(6800, 8400, _flat("40%*", "40%* 40%* 40%* 50%*"), assumed=["virtual", *_ALT], source="https://www.premera.com/documents/045690_2026.pdf"),
    "87718WA2170004": _design(8500, 10150, "10%* 10%* 10%* $0 " + " ".join(["10%*"] * 14) + " $20 30%* 40%* 50%*", first=[{"rows": ["pcp", "specialist", "urgent"], "count": 4, "copay": 60}], assumed=["allergy"], source=REG.format("WMW30903")),
    "87718WA2170026": _design(7000, 8300, _flat("50%*", "20%* 30%* 40%* 50%*"), assumed=["allergy"], source=REG.format("WMW30900")),
    "62650WA0020005": _design(10150, 10150, "0%* 0%* 0%* $0 " + " ".join(["0%*"] * 18), assumed=_ALT, source=UHC_2026.format("62650WA0020005")),
    "62650WA0020021": _design(6300, 8050, "$50* $100* $100* 0%* $75* 30%* 30%* 30%* 30%* $100* $100* $100* $100* 30%* 30%* 30%* 30%* 30%* $30* 35%* 45%* 50%*", assumed=_ALT, source=UHC_2026.format("62650WA0020021"), hospital={"lab": rule("50%*"), "xray": rule("50%*"), "imaging": rule("50%*"), "surgery": rule("50%*")}, tip="Labs and scans at a hospital cost more than at a free-standing center on this plan."),
    "62650WA0020017": _design(0, 9750, "$20 $40 $45 $0 $75 $900 $20 $65 $275 $50 $50 $50 $40 30% $400 $500 $0 $2500 $20 $85* 40%* 50%*", rx_deductible=2500, max_days=3, assumed=_ALT, source=UHC_2026.format("62650WA0020017"), hospital={"lab": rule("$110"), "xray": rule("$120"), "imaging": rule("$600"), "surgery": rule("$750")}, tip="Labs and scans at a hospital cost about twice what a free-standing center costs on this plan."),
    "62650WA0020020": _design(500, 7500, "$10 $40 $35 $0 $50 $500* $10 $65* $300* $35* $35* $35* $40 45%* $300* $300* 0%* $1500* $3 $60 30%* 40%*", max_days=3, assumed=_ALT, source=UHC_2026.format("62650WA0020020"), hospital={"lab": rule("$65"), "xray": rule("$120*"), "surgery": rule("$450*")}, tip="Labs and scans at a hospital cost far more than at a free-standing center on this plan."),
}

# Carrier-specific booklets for coverage details that vary even on standard plans.
BOOKLETS_2026 = {
    **{f"38498WA032{suffix}": f"https://www.lifewisewa.com/documents/{doc}_2026.pdf" for suffix, doc in {
        "0001": "049025", "0003": "049040", "0004": "049028", "0010": "052232",
        "0011": "052238", "0012": "052241", "0016": "068483",
    }.items()},
    **{f"49831WA194{suffix}": f"https://www.premera.com/documents/{doc}_2026.pdf" for suffix, doc in {
        "0001": "045605", "0003": "045606", "0004": "045607", "0005": "052300",
        "0006": "052303", "0007": "052309", "0008": "045608", "0009": "068523",
    }.items()},
}
BOOKLETS_2027 = {
    f"49831WA194{suffix}": _premera_2027(code, "Medical%20Booklet")
    for suffix, code in {
        "0001": "6adac6b07f", "0003": "6adac6becf", "0005": "6adac6b051",
        "0006": "6adac6b588", "0007": "6adac6ba9c", "0009": "6adac6be22",
    }.items()
}

BY_YEAR = {
    2026: {"cascade": CASCADE_2026, "csr": CASCADE_SILVER_CSR_2026, "other": OTHER_2026, "booklets": BOOKLETS_2026},
    2027: {"cascade": CASCADE, "csr": CASCADE_SILVER_CSR, "other": OTHER, "booklets": BOOKLETS_2027},
}

# The full policies. Their telehealth benefit covers "a remote Provider", not just one video service.
_REG_ESSENTIAL_POLICY = "https://apis.regence.com/v1/publicdocuments/sales/individual/productId/{}/docType/OM/pdf?brand=blu"
# Regence's brochures describe virtual care for every plan; its SBCs don't mention it.
_REG_BROCHURE = {
    2026: "https://beonbrand.getbynder.com/m/4c5755ae6880c0f7/original/Consumer-Plan-Brochure-Regence-Individual-2026-WW.pdf",
    2027: "https://beonbrand.getbynder.com/asset/fa4f6f26-58f5-4e14-8088-bc3466417dc5/Consumer-Plan-Brochure-Regence-Individual-2027-CC.pdf",
}


def virtual_care(plan: dict, design: dict, year: int) -> dict | None:
    """What video visits cost on a plan, where its documents say.

    ``free`` lists the kinds of visit that cost $0 by video, ``copay`` any reduced copays. Free on-demand
    video doctors are for urgent needs, so on most plans they don't replace a regular doctor or therapist.
    ``any_provider`` means any in-network doctor or therapist who offers video, not only the service in ``by``.
    Insurers with nothing documented (Molina, Premera, LifeWise, BridgeSpan) charge the in-person amount.
    """
    carrier, standard = plan["carrier"], plan["standard"]
    if carrier == "regence":
        source = _REG_BROCHURE[year]
        if plan["id"] == "87718WA2170004":  # Bronze Essential
            policy = _REG_ESSENTIAL_POLICY.format({2026: "WMW30903", 2027: "WMW30942"}[year])
            return {"by": "Doctor On Demand", "any_provider": True, "free": ["pcp", "urgent", "mental"], "source": policy}
        if standard and plan["metal"] == "Bronze" and year == 2027:
            return {"by": "Doctor On Demand", "any_provider": True, "copay": {"pcp": 40}, "source": source}
        return None
    if carrier == "kaiser":
        # HSA-style plans charge for video until the deductible is met.
        if not standard and design["rules"]["virtual"]["ded"]:
            return None
        return {"by": "Kaiser phone or video", "free": ["pcp", "urgent"], "source": KP if year == 2027 else KP_2026}
    if carrier == "ambetter":
        return {"by": "Ambetter Virtual 24/7 Care", "free": ["urgent"], "source": "https://www.ambetterhealth.com/en/wa/programs-savings/ambetter-telehealth/"}
    if carrier == "chpw":
        return {"by": "CHPW Virtual Care (MDLive)", "free": ["urgent"], "source": "https://individualandfamily.chpw.org/member-center/virtual-care/"}
    if carrier == "wellpoint":
        return {"by": "Wellpoint's Sydney Health app", "free": ["urgent"], "source": "https://www.wellpoint.com/wa/individual-family/aca-marketplace"}
    if carrier == "uhc":
        if standard:  # its Cascade SBCs charge the urgent care copay
            return {"by": "UnitedHealthcare virtual visits", "same_as": "urgent", "source": UHC.format(plan["id"]) if year == 2027 else UHC_2026.format(plan["id"])}
        if not design["rules"]["virtual"]["ded"]:
            return {"by": "UnitedHealthcare virtual visits", "free": ["urgent"], "source": design["source"]}
    return None


def design_for(plan_id: str, name: str, metal: str, year: int = 2027) -> tuple[str, dict]:
    """Return ``(design key, design)`` for a King County exchange plan."""
    rules = BY_YEAR[year]
    if plan_id in rules["other"]:
        return plan_id, rules["other"][plan_id]
    if "Cascade" not in name:
        raise KeyError(f"No {year} benefits on file for {plan_id} {name}")
    key = "vital" if "Vital" in name else "complete" if "Complete" in name else metal.lower()
    return key, rules["cascade"][key]


# CMS 2026 Washington SBE public-use files, WAPlans05052026.csv. Rows -04/-05/-06,
# in-network tier 1 individual deductible, MOOP, and separate drug deductible.
# WABenefits publishes visit limits but no copay schedule for these variants.
WA_PUF = "https://www.cms.gov/files/zip/washingtonsbepuf2026.zip"
SILVER_LIMITS_2026 = {
    "38498WA0320004": [(3000, 7100, 0), (700, 2500, 0), (100, 1000, 0)],
    "49831WA1940004": [(4350, 6500, 0), (600, 2800, 0), (300, 800, 0)],
    "61836WA0050007": [(7450, 7450, 0), (2650, 2650, 0), (800, 800, 0)],
    "62650WA0020017": [(0, 8100, 1700), (0, 3150, 1500), (0, 1100, 150)],
    "80473WA1000001": [(2500, 7600, 0), (600, 3000, 0), (50, 2000, 0)],
}


def add_limits(designs: dict, year: int) -> None:
    """Enrich copies only. Keep the original SBC tables immutable across builds."""
    if year == 2026:
        for key, variants in SILVER_LIMITS_2026.items():
            if key in designs:
                for level, (ded, oop, rx) in zip(("73", "87", "94"), variants, strict=True):
                    designs[f"{key}-{level}"] = {
                        **designs[key], "deductible": ded, "oop_max": oop,
                        "rx_deductible": rx, "limits_source": WA_PUF, "partial_csr": True,
                    }
    for key, design in designs.items():
        # 2026 WAPlans family tiers. For 2027, Kaiser’s Enrollment Guide
        # (including Cascade CSR), Premera and Ambetter SBCs, and Regence
        # schedules all double both limits. Kaiser HSA Gold aggregates the
        # deductible. Flag unverified 2027 UHC nonstandard limits as modeled.
        designs[key] = {
            **design,
            "family": {
                "deductible": design["deductible"] * 2,
                "oop": design["oop_max"] * 2,
                "rxDeductible": design.get("rx_deductible", 0) * 2,
                "aggregate": key == "80473WA1000013",
                "estimated": year == 2027 and key.startswith("62650"),
            },
            # WAC 284-43-5642 and WA 2026 SBE WABenefits: outpatient rehab (combined)
            # and chiropractic. 2027 Premera and Regence schedules agree.
            "visits": {"pt": 25, "chiro": 10},
        }
