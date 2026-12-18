"""Build site/wa/data/off-exchange.json from WA OIC individual rate schedules.

Run `PYTHONPATH=.:src python3 -m benefitpredict.regions.wa.off_exchange --cache build/wa-off-exchange`.

Stores all WA individual off-exchange-only plans ("Outside the Exchange" in OIC
rate schedules) for 2026 and 2027 in one shared, rating-area-deduplicated file
so all 39 WA county pages can load them without duplicating 39 copies.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import state_benefits, state_filings
from .king import benefits
from .king.filings import _field

from . import wa_data_root

OUTPUT = wa_data_root() / "data/off-exchange.json"

ISSUERS = {
    **state_filings.ISSUERS,
    "69364": "asuris",
    "45834": "providence",
}

EXTRA_CARRIERS = {
    "asuris": {
        "name": "Asuris",
        "full": "Asuris Northwest Health",
        "find": "https://www.asuris.com/find-a-doctor",
    },
    "providence": {
        "name": "Providence",
        "full": "Providence Health Plan",
        "find": "https://www.providencehealthplan.com/find-a-provider",
    },
}

# Verified official SBC / brochure URLs
REGENCE_WA_2027 = "https://beonbrand.getbynder.com/asset/6dff67ff-a1a7-4113-90cf-87a5c6b77d0a/Consumer-Plan-Brochure-Regence-Individual-2027-WA.pdf"
REGENCE_CLARK_2026 = "https://beonbrand.getbynder.com/m/5f22af59915ca12c/original/Consumer-Plan-Brochure-Regence-Individual-2026-CC.pdf"
REGENCE_CLARK_2027 = state_benefits._CLARK
REGENCE_HSA_4500 = "https://apis.regence.com/v1/publicdocuments/sales/individual/productId/WMW30908/docType/SM/pdf/SilverHSA4500IndividualConnect-SBC?brand=blu"
ASURIS_SBC = "https://apis.asuris.com/v1/publicdocuments/sales/individual/productId/{}/docType/SM/pdf/SBC?brand=asur"
PROV_2026 = "https://www.providencehealthplan.com/-/media/providence/website/pdfs/indi-fam/2026/sbc/wa/{}.pdf"
KPNW_OFF_2026 = "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/summary-of-benefits/nw/individual-family/2026/{}-00-en-2026.pdf"
KPNW_OFF_2027 = "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/summary-of-benefits/nw/individual-family/2027/{}-00-en-2027.pdf"
UHC_OFF_2027 = "https://www.uhc.com/ifp/sbc.{}-00.en.2027.pdf"

SURGERY_TIP = "Outpatient surgeon fees are included in the facility fee. Include the facility when estimating surgery."
_KP_GAPS = ["pt", "allergy", "dme"]
_ALT = ["chiro", "acupuncture", "allergy"]
_KPNW_GAPS = ["virtual", "chiro", "acupuncture", "allergy"]
_PROV_GAPS = ["virtual", "chiro", "acupuncture", "allergy"]
_TWO_FOR_A_DOLLAR = [
    {"rows": ["pcp", "acupuncture", "chiro"], "count": 2, "copay": 1},
    {"rows": ["mental"], "count": 2, "copay": 1},
]

_d = benefits._design
_r = benefits.rule


def _cambia_designs_2026() -> dict[str, dict]:
    return {
        "cambia_bronze_hsa_7750_2026": _d(
            7750, 8300,
            "50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 20%* 30%* 40%* 50%*",
            assumed=["allergy"], hsa=True,
        ),
        "cambia_bronze_ess_9000_2026": _d(
            9000, 10150,
            "10%* 10%* 10%* $0 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* $15 30%* 40%* 50%*",
            first=[{"rows": ["pcp", "specialist", "urgent"], "count": 4, "copay": 60}],
            assumed=["allergy"],
        ),
        "cambia_bronze_8000_2026": _d(
            8000, 10150,
            "$60 $120 $60 $10 $120 50%* $60 $60 50%* 50%* $60 $60 $120 50%* 50%* 50%* 50%* 50%* $20 30%* 40%* 50%*",
            assumed=["allergy"],
        ),
        "cambia_silver_5000_2026": _d(
            5000, 10150,
            "$20 $70 $20 $10 $70 10%* 10%* 10%* 10%* 10%* $20 $20 $70 10%* 10%* 10%* 10%* 10%* $15 30%* 40%* 50%*",
            assumed=["allergy"],
        ),
        "cambia_silver_hsa_4500_2026": _d(
            4500, 8300,
            "20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 30%* 40%* 50%*",
            assumed=["allergy"], hsa=True,
        ),
        "cambia_gold_2000_2026": _d(
            2000, 10150,
            "$20 $50 $20 $10 $50 10%* 10%* 10%* 10%* 10%* $20 $20 $50 10%* 10%* 10%* 10%* 10%* $10 20%* 40%* 50%*",
            assumed=["allergy"],
        ),
    }


def _cambia_designs_2027() -> dict[str, dict]:
    return {
        "cambia_bronze_basic_10200_2027": _d(
            10200, 12000,
            "50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 20%* 30%* 40%* 50%*",
            assumed=["allergy"], hsa=True,
        ),
        "cambia_bronze_basic_10k_2027": _d(
            10000, 12000,
            "50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 50%* 20%* 30%* 40%* 50%*",
            assumed=["allergy"], hsa=True,
        ),
        "cambia_bronze_ess_9500_2027": _d(
            9500, 12000,
            "10%* 10%* 10%* $0 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* 10%* $15 30%* 40%* 50%*",
            first=[{"rows": ["pcp", "specialist", "urgent"], "count": 4, "copay": 60}],
            assumed=["allergy"], hsa=True,
        ),
        "cambia_bronze_8000_2027": _d(
            8000, 12000,
            "$60 $120 $60 $10 $120 50%* $60 $60 50%* 50%* $45 $45 $120 50%* 50%* 50%* 50%* 50%* $15 30%* 40%* 50%*",
            assumed=["allergy"], hsa=True,
        ),
        "cambia_silver_5000_2027": _d(
            5000, 12000,
            "$40 $80 $40 $10 $80 20%* 20%* 20%* 20%* 20%* $45 $45 $80 20%* 20%* 20%* 20%* 20%* $15 30%* 40%* 50%*",
            assumed=["allergy"],
        ),
        "cambia_silver_hsa_4500_2027": _d(
            4500, 8500,
            "20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 30%* 40%* 50%*",
            assumed=["allergy"], hsa=True,
        ),
        "cambia_gold_2400_2027": _d(
            2400, 12000,
            "$10 $60 $10 $10 $60 10%* 10%* 10%* 10%* 10%* $45 $45 $60 10%* 10%* 10%* 10%* 10%* $10 30%* 40%* 50%*",
            assumed=["allergy"],
        ),
    }


def _designs_2026() -> dict[str, dict]:
    d = _cambia_designs_2026()
    # Providence 2026 (Columbia EPO)
    d.update({
        "45834WA0490001": _d(
            1500, 8200,
            "$30 $50 $30 $30 $50 $250* 20% 20% 20%* 20%* 20%* 20%* $50 20%* 20%* 10%* 20%* 20%* $10 $50 50%* 50%*",
            assumed=_PROV_GAPS,
            hospital={"facility": _r("20%*")},
            source=PROV_2026.format("2026_columbia_1500_gold"),
            tip="ER visits charge a $250 copay plus 20% coinsurance after deductible. Tier 1 preventive generics are $0.",
        ),
        "45834WA0490002": _d(
            5000, 8900,
            "$45 $65 $45 $45 $65 $250* 35% 35% 35%* 35%* 35%* 35%* $65 35%* 35%* 25%* 35%* 35%* $25 $70 50%* 50%*",
            assumed=_PROV_GAPS,
            hospital={"facility": _r("35%*")},
            source=PROV_2026.format("2026_columbia_5000_silver"),
            tip="ER visits charge a $250 copay plus 35% coinsurance after deductible. Tier 1 preventive generics are $0.",
        ),
        "45834WA0490003": _d(
            9200, 9200,
            "$70 $100 $70 $70 $100 $0* $0* $0* $0* $0* $0* $0* $100 $0* $0* $0* $0* $0* $35 $0* $0* $0*",
            assumed=_PROV_GAPS,
            source=PROV_2026.format("2026_columbia_9200_bronze"),
            tip="Tier 1 preventive generics are $0. After the $9,200 deductible/out-of-pocket limit, covered services are $0.",
        ),
    })
    # Kaiser WA 2026 (from KP WA 2026 Enrollment Guide pages 12-15)
    d.update({
        "80473WA0780002": _d(
            3500, 7000,
            "20%* 20%* 20%* $0* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 40%* 50%* 50%*",
            assumed=_KP_GAPS, hsa=True, source=benefits.KP_2026,
        ),
        "80473WA0990003": _d(
            6000, 8750,
            "$50 $100* $50 $0 $100* 40%* 40%* 40%* 40%* 40%* $50 $50 $100* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 50%* 50%*",
            assumed=_KP_GAPS, source=benefits.KP_2026,
        ),
        "80473WA1000004": _d(
            3000, 9200,
            "$30 $85 $30 $0 $85 30%* $55 $55 30%* $85 $30 $30 $85 30%* $0* $600* 30%* 30%* $25 40%* 50%* 50%*",
            assumed=_KP_GAPS, source=benefits.KP_2026,
        ),
        "80473WA1000012": _d(
            4500, 9800,
            "$35 $85 $35 $0 $85 30%* $60 $75 30%* $85 $35 $35 $85 30%* $0* $600* 30%* 30%* $30 $60 50%* 50%*",
            assumed=_KP_GAPS, source=benefits.KP_2026,
        ),
        "80473WA1000014": _d(
            500, 7500,
            "$10 $40 $10 $0 $40 30%* $40 $40 30%* $40 $10 $10 $40 30%* $0* $400* 30%* 30%* $10 $40 40%* 50%*",
            assumed=_KP_GAPS, source=benefits.KP_2026,
        ),
        "80473WA1000015": _d(
            2500, 9200,
            "$15 $60 $15 $0 $65 35%* $60 $60 35%* $60 $15 $15 $60 35%* $0* $600* 35%* 35%* $20 40%* 50%* 50%*",
            assumed=_KP_GAPS, source=benefits.KP_2026,
        ),
    })
    # Kaiser NW 2026 (Clark & Cowlitz, from official -00 SBCs)
    d.update({
        "23371WA1770001": _d(
            1750, 8500,
            "$20 $50 $20 $20 $40 $350* $50 $50 $350* $50 $50 $50 $50 30%* 30%* 30%* 30%* 30%* $10 $50 50% 50%",
            assumed=_KPNW_GAPS, source=KPNW_OFF_2026.format("23371WA1770001"),
        ),
        "23371WA1770002": _d(
            1000, 9200,
            "$35 $65 $35 $35 $60 $750* $50 $100 $750 $65 $65 $65 $65 40%* $0 $750* 40%* 40%* $25 $100 50%* 50%*",
            assumed=_KPNW_GAPS, source=KPNW_OFF_2026.format("23371WA1770002"), tip=SURGERY_TIP,
        ),
        "23371WA1770003": _d(
            0, 8200,
            "$15 $50 $15 $15 $40 $350 $50 $50 $350 $50 $50 $50 $50 30% $0 $350 30% 30% $10 $40 50% 50%",
            assumed=_KPNW_GAPS, source=KPNW_OFF_2026.format("23371WA1770003"), tip=SURGERY_TIP,
        ),
        "23371WA1790001": _d(
            5500, 9500,
            "$40 $65 $40 $40 $70 $400* $60 $60 $400* $65 $65 $65 $65 35%* 35%* 35%* 35%* 35%* $30 $75 50%* 50%*",
            assumed=_KPNW_GAPS, source=KPNW_OFF_2026.format("23371WA1790001"),
        ),
        "23371WA1790002": _d(
            6000, 8900,
            "$50 $125 $50 $50 $100 40%* 40%* 40%* 40%* 40%* 40%* 40%* $125 40%* 40%* 40%* 40%* 40%* $32 40%* 40%* 40%*",
            assumed=_KPNW_GAPS, source=KPNW_OFF_2026.format("23371WA1790002"),
        ),
        "23371WA1790003": _d(
            9100, 9100,
            "$75 $0* $0 $75 $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $30 $0* $0* $0*",
            assumed=_KPNW_GAPS, source=KPNW_OFF_2026.format("23371WA1790003"),
        ),
        "23371WA1790004": _d(
            3600, 7900,
            "35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* $20* $65* 50%* 50%*",
            assumed=_KPNW_GAPS, hsa=True, source=KPNW_OFF_2026.format("23371WA1790004"),
        ),
        "23371WA1790005": _d(
            7100, 7100,
            "$0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0*",
            assumed=_KPNW_GAPS, hsa=True, source=KPNW_OFF_2026.format("23371WA1790005"),
        ),
        "23371WA1790006": _d(
            2100, 6000,
            "20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* $20* 20%* 50%* 50%*",
            assumed=_KPNW_GAPS, hsa=True, source=KPNW_OFF_2026.format("23371WA1780005"),
        ),
    })
    return d


def _designs_2027() -> dict[str, dict]:
    d = _cambia_designs_2027()
    # Kaiser WA 2027 (from KP WA 2027 Enrollment Guide pages 12-15)
    d.update({
        "80473WA1000018": _d(
            3600, 8000,
            "20%* 20%* 20%* $0* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 40%* 50%* 50%*",
            assumed=_KP_GAPS, hsa=True, source=benefits.KP,
        ),
        "80473WA1000019": _d(
            6500, 9800,
            "$50 $100* $50 $0 $100* 40%* 40%* 40%* 40%* 40%* $50 $50 $100* 40%* 40%* 40%* 40%* 40%* 40%* 40%* 50%* 50%*",
            assumed=_KP_GAPS, source=benefits.KP,
        ),
        "80473WA1000004": _d(
            3000, 10000,
            "$30 $85 $30 $0 $85 30%* $60 $65 30%* $85 $30 $30 $85 30%* $0* $700* 30%* 30%* $25 40%* 50%* 50%*",
            assumed=_KP_GAPS, source=benefits.KP,
        ),
        "80473WA1000012": _d(
            4500, 10250,
            "$35 $85 $35 $0 $85 30%* $60 $75 30%* $85 $35 $35 $85 30%* $0* $800* 30%* 30%* $30 30%* 50%* 50%*",
            assumed=_KP_GAPS, source=benefits.KP,
        ),
        "80473WA1000014": _d(
            500, 7800,
            "$10 $45 $10 $0 $45 30%* $40 $40 30%* $45 $10 $10 $45 30%* $0* $425* 30%* 30%* $10 $40 40%* 50%*",
            assumed=_KP_GAPS, source=benefits.KP,
        ),
        "80473WA1000015": _d(
            2500, 9500,
            "$20 $70 $20 $0 $70 35%* $60 $60 35%* $70 $20 $20 $70 35%* $0* $600* 35%* 35%* $25 40%* 50%* 50%*",
            assumed=_KP_GAPS, source=benefits.KP,
        ),
    })
    # Kaiser NW 2027 (Clark & Cowlitz, from official -00 SBCs)
    d.update({
        "23371WA1770001": _d(
            2000, 9000,
            "$20 $50 $20 $20 $50 $350* $50 $50 $350* $50 $50 $50 $50 30%* 30%* 30%* 30%* 30%* $15 $50 50% 50%",
            assumed=_KPNW_GAPS, source=KPNW_OFF_2027.format("23371WA1770001"),
        ),
        "23371WA1770002": _d(
            1500, 10000,
            "$35 $65 $35 $35 $65 $750* $50 $100 $750 $65 $65 $65 $65 40%* $0 $750* 40%* 40%* $25 $100 50%* 50%*",
            assumed=_KPNW_GAPS, source=KPNW_OFF_2027.format("23371WA1770002"), tip=SURGERY_TIP,
        ),
        "23371WA1770003": _d(
            0, 10000,
            "$15 $50 $15 $15 $50 $350 $40 $40 $350 $50 $50 $50 $50 30% $0 $350 30% 30% $15 $40 50% 50%",
            assumed=_KPNW_GAPS, source=KPNW_OFF_2027.format("23371WA1770003"), tip=SURGERY_TIP,
        ),
        "23371WA1790001": _d(
            5500, 11000,
            "$40 $65 $40 $40 $65 $400* $60 $60 $400* $65 $65 $65 $65 35%* 35%* 35%* 35%* 35%* $30 $75 50%* 50%*",
            assumed=_KPNW_GAPS, source=KPNW_OFF_2027.format("23371WA1790001"),
        ),
        "23371WA1790002": _d(
            6000, 10000,
            "$50 $125 $50 $50 $100 40%* 40%* 40%* 40%* 40%* 40%* 40%* $125 40%* 40%* 40%* 40%* 40%* $32 40%* 40%* 40%*",
            assumed=_KPNW_GAPS, source=KPNW_OFF_2027.format("23371WA1790002"),
        ),
        "23371WA1790003": _d(
            9500, 9500,
            "$75 $0* $0 $75 $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $30 $0* $0* $0*",
            assumed=_KPNW_GAPS, source=KPNW_OFF_2027.format("23371WA1790003"),
        ),
        "23371WA1790004": _d(
            3800, 8700,
            "35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* 35%* $20* $65* 50%* 50%*",
            assumed=_KPNW_GAPS, hsa=True, source=KPNW_OFF_2027.format("23371WA1790004"),
        ),
        "23371WA1790005": _d(
            7800, 7800,
            "$0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0* $0*",
            assumed=_KPNW_GAPS, hsa=True, source=KPNW_OFF_2027.format("23371WA1790005"),
        ),
        "23371WA1790006": _d(
            2100, 6800,
            "20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* 20%* $20* 20%* 50%* 50%*",
            assumed=_KPNW_GAPS, hsa=True, source=KPNW_OFF_2027.format("23371WA1790006"),
        ),
    })
    # UnitedHealthcare 2027 off-exchange (10 plans, from official -00 SBCs)
    uhc_hosp_tip = "Labs, scans, and outpatient surgery at a hospital cost far more than at a free-standing center on this plan."
    d.update({
        "62650WA0020022": _d(
            0, 11800,
            "$40 $100 $40 $0 $60 $2005 $50 $100 $200 $100 $100 $100 $100 50% $500 $550 $0 $3000 $25 40%* 45%* 50%*",
            rx_deductible=4500, max_days=3, assumed=_ALT,
            source=UHC_OFF_2027.format("62650WA0020022"),
            hospital={"lab": _r("$150"), "xray": _r("$150"), "imaging": _r("$800"), "facility": _r("$850"), "surgery": _r("$900")},
            tip=uhc_hosp_tip,
        ),
        "62650WA0020023": _d(
            6300, 8200,
            "$50* $100* 30%* $0* $75* 30%* 30%* 30%* 30%* $100* $100* $100* $100* 30%* 30%* 30%* 30%* 30%* $30* 35%* 45%* 50%*",
            assumed=_ALT, hsa=True, source=UHC_OFF_2027.format("62650WA0020023"),
            hospital={"lab": _r("50%*"), "xray": _r("50%*"), "imaging": _r("50%*"), "surgery": _r("50%*")},
            tip=uhc_hosp_tip,
        ),
        "62650WA0020024": _d(
            4000, 8500,
            "$40* $75* 25%* $0* $60* 25%* 25%* 25%* 25%* 25%* 25%* 25%* $75* 25%* 25%* 25%* 25%* 25%* $10* $35* 25%* 30%*",
            assumed=_ALT, hsa=True, source=UHC_OFF_2027.format("62650WA0020024"),
        ),
        "62650WA0020025": _d(
            2800, 11200,
            "$20 $65 $20 $0 $65 $805* $40 $65 30%* $40 $20 $20 $65 30%* $200* $600* $0* $800* $25 $75 $250* $250*",
            first=_TWO_FOR_A_DOLLAR, max_days=5, assumed=_ALT,
            source=UHC_OFF_2027.format("62650WA0020025"),
        ),
        "62650WA0020027": _d(
            0, 11800,
            "$20 $40 $45 $0 $30 $900 $30 $65 $275 $50 $50 $50 $40 30% $400 $500 $0 $2500 $15 $85* 40%* 50%*",
            rx_deductible=3200, max_days=3, assumed=_ALT,
            source=UHC_OFF_2027.format("62650WA0020027"),
            hospital={"lab": _r("$110"), "xray": _r("$120"), "imaging": _r("$600"), "facility": _r("$850"), "surgery": _r("$750")},
            tip=uhc_hosp_tip,
        ),
        "62650WA0020028": _d(
            3500, 4000,
            "$20* $50* 20%* $0* $30* 20%* 20%* 20%* 20%* 20%* 20%* 20%* $50* 20%* 20%* 20%* 20%* 20%* $3* 20%* 45%* 50%*",
            assumed=_ALT, hsa=True, source=UHC_OFF_2027.format("62650WA0020028"),
        ),
        "62650WA0020029": _d(
            0, 7000,
            "$10 $45 $10 $0 $75 $1205 $15 $65 $300 $75 $75 $75 $45 45% $350 $400 $0 $1200 $10 $30 45% 50%",
            max_days=3, assumed=_ALT,
            source=UHC_OFF_2027.format("62650WA0020029"),
            hospital={"lab": _r("$65"), "xray": _r("$100"), "imaging": _r("$600"), "facility": _r("$500"), "surgery": _r("$450")},
            tip=uhc_hosp_tip,
        ),
        "62650WA0030001": _d(
            7600, 11500,
            "$40 $100 40% $0 $60 $1000* $30 40%* 40%* $100 $100 $100 $100 40%* 40%* 40%* 40%* 40%* $10 40%* 45%* 50%*",
            assumed=_ALT, source=UHC_OFF_2027.format("62650WA0030001"),
            hospital={"lab": _r("$150"), "xray": _r("50%*"), "imaging": _r("50%*")},
            tip=uhc_hosp_tip,
        ),
        "62650WA0030002": _d(
            0, 11800,
            "$20 $40 $45 $0 $30 $900 $30 $65 $275 $50 $50 $50 $40 30% $400 $500 $0 $2500 $15 $85* 40%* 50%*",
            rx_deductible=3200, max_days=3, assumed=_ALT,
            source=UHC_OFF_2027.format("62650WA0030002"),
            hospital={"lab": _r("$110"), "xray": _r("$120"), "imaging": _r("$600"), "facility": _r("$850"), "surgery": _r("$750")},
            tip=uhc_hosp_tip,
        ),
        "62650WA0030003": _d(
            1000, 9000,
            "$10 $40 $35 $0 $15 $500* $10 $65* $300* $35* $35* $35* $40 45%* $300* $300* $0* $1500* $3 $60 30%* 40%*",
            max_days=3, assumed=_ALT,
            source=UHC_OFF_2027.format("62650WA0030003"),
            hospital={"lab": _r("$65"), "xray": _r("$120*"), "surgery": _r("$450*")},
            tip=uhc_hosp_tip,
        ),
    })
    return d


# Map Asuris & Regence HIOS IDs to their shared Cambia design key and plan-specific SBC/brochure URL.
CAMBIA_MAP_2026: dict[str, tuple[str, str]] = {
    "69364WA1220006": ("cambia_bronze_hsa_7750_2026", ASURIS_SBC.format("WMA17194")),
    "69364WA1220004": ("cambia_bronze_ess_9000_2026", ASURIS_SBC.format("WMA17198")),
    "69364WA1220016": ("cambia_bronze_8000_2026", ASURIS_SBC.format("WMA17196")),
    "69364WA1220014": ("cambia_gold_2000_2026", ASURIS_SBC.format("WMA17190")),
    "69364WA1220008": ("cambia_silver_5000_2026", ASURIS_SBC.format("WMA17192")),
    "87718WA2150001": ("cambia_bronze_ess_9000_2026", REGENCE_CLARK_2026 + "#page=8"),
    "87718WA2150005": ("cambia_bronze_hsa_7750_2026", REGENCE_CLARK_2026 + "#page=8"),
    "87718WA2150029": ("cambia_bronze_8000_2026", REGENCE_CLARK_2026 + "#page=8"),
    "87718WA2150026": ("cambia_gold_2000_2026", REGENCE_CLARK_2026 + "#page=8"),
    "87718WA2150003": ("cambia_silver_5000_2026", REGENCE_CLARK_2026 + "#page=8"),
    "87718WA2150004": ("cambia_silver_hsa_4500_2026", REGENCE_HSA_4500),
    "71281WA1350023": ("cambia_bronze_hsa_7750_2026", REGENCE_CLARK_2026 + "#page=8"),
    "71281WA1350025": ("cambia_bronze_ess_9000_2026", REGENCE_CLARK_2026 + "#page=8"),
    "71281WA1350027": ("cambia_bronze_8000_2026", REGENCE_CLARK_2026 + "#page=8"),
    "71281WA1350020": ("cambia_gold_2000_2026", REGENCE_CLARK_2026 + "#page=8"),
    "71281WA1350022": ("cambia_silver_5000_2026", REGENCE_CLARK_2026 + "#page=8"),
    "71281WA1350029": ("cambia_bronze_8000_2026", REGENCE_CLARK_2026 + "#page=10"),
    "71281WA1350030": ("cambia_bronze_ess_9000_2026", REGENCE_CLARK_2026 + "#page=10"),
    "71281WA1350028": ("cambia_silver_5000_2026", REGENCE_CLARK_2026 + "#page=10"),
}

CAMBIA_MAP_2027: dict[str, tuple[str, str]] = {
    "69364WA1220004": ("cambia_bronze_ess_9500_2027", ASURIS_SBC.format("WMA17206")),
    "69364WA1220016": ("cambia_bronze_8000_2027", ASURIS_SBC.format("WMA17204")),
    "69364WA1220017": ("cambia_bronze_basic_10k_2027", ASURIS_SBC.format("WMA17208")),
    "69364WA1220014": ("cambia_gold_2400_2027", ASURIS_SBC.format("WMA17200")),
    "69364WA1220008": ("cambia_silver_5000_2027", ASURIS_SBC.format("WMA17202")),
    "87718WA2150001": ("cambia_bronze_ess_9500_2027", REGENCE_WA_2027 + "#page=7"),
    "87718WA2150029": ("cambia_bronze_8000_2027", REGENCE_WA_2027 + "#page=7"),
    "87718WA2150030": ("cambia_bronze_basic_10200_2027", REGENCE_WA_2027 + "#page=7"),
    "87718WA2150026": ("cambia_gold_2400_2027", REGENCE_WA_2027 + "#page=7"),
    "87718WA2150003": ("cambia_silver_5000_2027", REGENCE_WA_2027 + "#page=7"),
    "87718WA2150004": ("cambia_silver_hsa_4500_2027", REGENCE_WA_2027 + "#page=7"),
    "71281WA1350025": ("cambia_bronze_ess_9500_2027", REGENCE_CLARK_2027 + "#page=7"),
    "71281WA1350027": ("cambia_bronze_8000_2027", REGENCE_CLARK_2027 + "#page=7"),
    "71281WA1350031": ("cambia_bronze_basic_10200_2027", REGENCE_CLARK_2027 + "#page=7"),
    "71281WA1350020": ("cambia_gold_2400_2027", REGENCE_CLARK_2027 + "#page=7"),
    "71281WA1350022": ("cambia_silver_5000_2027", REGENCE_CLARK_2027 + "#page=7"),
    "71281WA1350029": ("cambia_bronze_8000_2027", REGENCE_CLARK_2027 + "#page=9"),
    "71281WA1350030": ("cambia_bronze_ess_9500_2027", REGENCE_CLARK_2027 + "#page=9"),
    "71281WA1350032": ("cambia_bronze_basic_10200_2027", REGENCE_CLARK_2027 + "#page=9"),
    "71281WA1350028": ("cambia_silver_5000_2027", REGENCE_CLARK_2027 + "#page=9"),
}


_CARRIER_PREFIXES = (
    "UnitedHealthcare of Oregon, Inc. ", "Community Health Plan of Washington ",
    "Premera Blue Cross ", "Kaiser Permanente ", "Ambetter ", "BridgeSpan ",
    "Molina ", "Regence ", "Wellpoint ", "LifeWise ", "UHC ",
    "Providence ", "KP ", "Asuris ",
)


def _clean_name(name: str, carrier: str) -> str:
    n = name
    for prefix in _CARRIER_PREFIXES:
        n = n.removeprefix(prefix)
    # Remove redundant "(Off-Exchange Only)" suffix since the UI renders an Off-exchange badge.
    n = re.sub(r"\s*\(Off-Exchange Only\)", "", n)
    n = n.replace("(Off-Exchange Only with Dental + Vision)", "(with Dental + Vision)")
    return n.strip()


def _drug_list(carrier: str, year: int) -> str | None:
    if carrier in ("kaiser", "kaiser_nw", "regence", "regence_or", "uhc"):
        return f"{carrier}@{year}"
    return None


def _premiums(block: str, plan_id: str, available: dict[int, list[str]]) -> dict[int, list[float]]:
    """Extract non-smoker age 0-14..64+ premiums; allow tobacco surcharge on age 21+."""
    rates: dict[int, list[float]] = {area: [] for area in available}
    for row in re.finditer(r"^[ \t]*(0-14|\d\d)(?:\s*(?:\+|and\s+\w+))?[ \t]+([\d,]+\.\d\d.*)$", block, re.M):
        age = 14 if row[1] == "0-14" else int(row[1])
        values = [float(value.replace(",", "")) for value in row[2].split()]
        n = len(rates)
        if len(values) != 2 * n:
            raise ValueError(f"{plan_id}: unexpected column count {len(values)} != {2 * n} for age {age}")
        non_smoker, smoker = values[:n], values[n:]
        if smoker != non_smoker and (age < 21 or any(s < ns for ns, s in zip(non_smoker, smoker, strict=True))):
            raise ValueError(f"{plan_id}: unexpected smoker rates for age {age}")
        for area, price in zip(rates, non_smoker, strict=True):
            if age != len(rates[area]) + 14 or not price > 0:
                raise ValueError(f"{plan_id}: unexpected age or price for area {area}, age {age}")
            rates[area].append(price)
    if any(len(prices) != 51 for prices in rates.values()):
        raise ValueError(f"{plan_id}: expected ages 0-14 through 64+")
    return rates


def _parse_year(cache_dir: Path, year: int) -> dict:
    oic_html = (cache_dir / "oic.html").read_text()
    url_by_file = {}
    for u in state_filings.schedule_urls(oic_html, year):
        fname = unquote(Path(urlsplit(u).path).name).replace(" ", "_")
        url_by_file[fname] = u

    raw_designs = _designs_2026() if year == 2026 else _designs_2027()
    cambia_map = CAMBIA_MAP_2026 if year == 2026 else CAMBIA_MAP_2027

    plans = []
    used_designs: dict[str, dict] = {}
    year_dir = cache_dir / str(year)

    for pdf in sorted(year_dir.glob("*.pdf")):
        text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
        blocks = text.split("Plan Name:")[1:]
        for body in blocks:
            block = "Plan Name:" + body
            if _field(block, "Exchange Status").lower() != "outside the exchange":
                continue
            pid = _field(block, "HIOS Plan ID")
            if not re.fullmatch(r"\d{5}WA\d{7}", pid) or _field(block, "Effective Date") != f"1/1/{year}":
                raise ValueError(f"{pid}: invalid HIOS ID or effective date for {year}")
            carrier = ISSUERS[pid[:5]]
            raw_name = _field(block, "Plan Name")
            metal = _field(block, "Metal Level")
            if year == 2026 and pid.startswith("80473"):
                m = re.search(r"\b(Gold|Silver|Bronze|Catastrophic)\b", metal)
                if m:
                    metal = m[1]
            if metal not in ("Bronze", "Silver", "Gold", "Catastrophic"):
                raise ValueError(f"{pid}: unexpected metal {metal!r}")

            avail = state_filings._availability(block, pid)
            prices = _premiums(block, pid, avail)

            if pid in cambia_map:
                dkey, src = cambia_map[pid]
            elif pid in raw_designs:
                dkey = pid
                src = raw_designs[pid]["source"]
            else:
                raise KeyError(f"Missing benefit design for {year} off-exchange plan {pid} ({raw_name})")

            design = raw_designs[dkey]
            used_designs[dkey] = design

            row: dict = {
                "id": pid,
                "carrier": carrier,
                "name": _clean_name(raw_name, carrier),
                "metal": metal,
                "standard": False,
                "offExchange": True,
                "design": dkey,
                "source": src,
                "areas": {
                    str(area): {"counties": counties, "premiums": prices[area]}
                    for area, counties in avail.items()
                },
            }
            if drugs := _drug_list(carrier, year):
                row["drugs"] = drugs
            if metal == "Bronze" or design.get("hsa"):
                row["hsa"] = True
            if video := benefits.virtual_care(
                {"id": pid, "carrier": carrier, "name": raw_name, "standard": False}, design, year
            ):
                row["virtual"] = video
            plans.append(row)

    plans.sort(key=lambda p: p["id"])
    benefits.add_limits(used_designs, year)
    # Strip redundant family.estimated=False / source on shared designs if not set
    return {"designs": used_designs, "plans": plans}


def build(cache_dir: Path) -> dict:
    return {
        "checked": date.today().isoformat(),
        "source": state_filings.OIC_PAGE,
        "carriers": EXTRA_CARRIERS,
        "2026": _parse_year(cache_dir, 2026),
        "2027": _parse_year(cache_dir, 2027),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("build/wa-off-exchange"))
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args()
    snapshot = build(args.cache)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")) + "\n"
    args.out.write_text(text)
    print(
        f"Wrote {args.out} ({len(text):,} bytes): "
        f"2026={len(snapshot['2026']['plans'])} plans ({len(snapshot['2026']['designs'])} designs), "
        f"2027={len(snapshot['2027']['plans'])} plans ({len(snapshot['2027']['designs'])} designs)"
    )


if __name__ == "__main__":
    main()
