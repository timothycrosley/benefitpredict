"""Prescription prices.

Insurers are not yet publishing usable negotiated drug prices, so a plan's price is estimated from what
pharmacies actually pay (CMS's weekly NADAC survey) plus a dispensing fee. Copays and deductibles then
apply as usual. The cash alternative is a real, current Cost Plus Drugs price.
"""

from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

DISPENSING_FEE = 10.0
COST_PLUS_SHIPPING = 5.0
COST_PLUS_LABOR = 5.0


@dataclass(frozen=True)
class Drug:
    id: str
    name: str
    nadac: str
    """Exact NADAC description."""
    qty: float
    """NADAC units in a 30-day supply."""
    tier: int
    """Typical formulary tier: 1 generic, 2 preferred brand, 3 non-preferred, 4 specialty."""
    words: str = ""
    note: str = ""
    preventive: bool = False
    insulin: bool = False
    cost_plus: tuple[str, str, str, float] | None = None
    """(medication_name, strength, form contains, units for 30 days)."""


_PA = "Plans usually require prior authorization."

DRUGS: list[Drug] = [
    Drug("rx_atorvastatin", "Atorvastatin 20 mg (Lipitor)", "ATORVASTATIN 20 MG TABLET", 30, 1, "cholesterol statin heart", "Often $0 as preventive care at ages 40–75 with heart risk.", cost_plus=("Atorvastatin", "20mg", "Tablet", 30)),
    Drug("rx_lisinopril", "Lisinopril 10 mg", "LISINOPRIL 10 MG TABLET", 30, 1, "blood pressure", cost_plus=("Lisinopril", "10mg", "Tablet", 30)),
    Drug("rx_amlodipine", "Amlodipine 5 mg (Norvasc)", "AMLODIPINE BESYLATE 5 MG TAB", 30, 1, "blood pressure", cost_plus=("Amlodipine", "5mg", "Tablet", 30)),
    Drug("rx_losartan", "Losartan 50 mg (Cozaar)", "LOSARTAN POTASSIUM 50 MG TAB", 30, 1, "blood pressure", cost_plus=("Losartan", "50mg", "Tablet", 30)),
    Drug("rx_metformin", "Metformin 500 mg, twice daily", "METFORMIN HCL 500 MG TABLET", 60, 1, "diabetes blood sugar", cost_plus=("Metformin", "500mg", "Tablet", 60)),
    Drug("rx_levothyroxine", "Levothyroxine 50 mcg (Synthroid)", "LEVOTHYROXINE 50 MCG TABLET", 30, 1, "thyroid", cost_plus=("Levothyroxine", "50mcg", "Tablet", 30)),
    Drug("rx_sertraline", "Sertraline 50 mg (Zoloft)", "SERTRALINE HCL 50 MG TABLET", 30, 1, "depression anxiety ssri antidepressant", cost_plus=("Sertraline", "50mg", "Tablet", 30)),
    Drug("rx_escitalopram", "Escitalopram 10 mg (Lexapro)", "ESCITALOPRAM 10 MG TABLET", 30, 1, "depression anxiety ssri antidepressant", cost_plus=("Escitalopram", "10mg", "Tablet", 30)),
    Drug("rx_bupropion", "Bupropion XL 150 mg (Wellbutrin)", "BUPROPION HCL XL 150 MG TABLET", 30, 1, "depression antidepressant", cost_plus=("Bupropion XL", "150mg", "Extended", 30)),
    Drug("rx_adderall", "Adderall XR 20 mg, generic", "DEXTROAMP-AMPHET ER 20 MG CAP", 30, 1, "adhd stimulant amphetamine"),
    Drug("rx_vyvanse", "Vyvanse 30 mg, generic", "LISDEXAMFETAMINE 30 MG CAPSULE", 30, 1, "adhd stimulant lisdexamfetamine", "Some plans put this generic on a higher tier."),
    Drug("rx_concerta", "Concerta 36 mg, generic", "METHYLPHENIDATE ER 36 MG TAB", 30, 1, "adhd stimulant methylphenidate ritalin"),
    Drug("rx_omeprazole", "Omeprazole 20 mg (Prilosec)", "OMEPRAZOLE DR 20 MG CAPSULE", 30, 1, "acid reflux heartburn gerd", cost_plus=("Omeprazole", "20mg", "Capsule", 30)),
    Drug("rx_albuterol", "Albuterol inhaler", "ALBUTEROL HFA 90 MCG INHALER", 8.5, 1, "asthma rescue proair ventolin", "Washington caps some asthma inhalers at $35 a month.", cost_plus=("Albuterol HFA", "90mcg", "Inhaler", 1)),
    Drug("rx_advair", "Advair Diskus 250/50, generic (Wixela)", "FLUTICASONE-SALMETEROL 250-50", 60, 1, "asthma copd inhaler controller", "Washington caps some asthma inhalers at $35 a month."),
    Drug("rx_montelukast", "Montelukast 10 mg (Singulair)", "MONTELUKAST SOD 10 MG TABLET", 30, 1, "allergy asthma", cost_plus=("Montelukast", "10mg", "Tablet", 30)),
    Drug("rx_fluticasone", "Fluticasone nasal spray (Flonase)", "FLUTICASONE PROP 50 MCG SPRAY", 16, 1, "allergy sinus", "Also sold over the counter.", cost_plus=("Fluticasone Propionate", "50mcg", "Nasal", 1)),
    Drug("rx_azelastine", "Azelastine nasal spray (Astelin)", "AZELASTINE 0.1% (137 MCG) SPRY", 30, 1, "allergy sinus astepro", "Also sold over the counter.", cost_plus=("Azelastine HCl", "0.10%", "Nasal", 1)),
    Drug("rx_sumatriptan", "Sumatriptan 50 mg, 9 tablets (Imitrex)", "SUMATRIPTAN SUCC 50 MG TABLET", 9, 1, "migraine headache", cost_plus=("Sumatriptan", "50mg", "Tablet", 9)),
    Drug("rx_gabapentin", "Gabapentin 300 mg, 3 times daily", "GABAPENTIN 300 MG CAPSULE", 90, 1, "nerve pain neurontin", cost_plus=("Gabapentin", "300mg", "Capsule", 90)),
    Drug("rx_spironolactone", "Spironolactone 50 mg", "SPIRONOLACTONE 50 MG TABLET", 30, 1, "acne blood pressure hormone", cost_plus=("Spironolactone", "50mg", "Tablet", 30)),
    Drug("rx_valacyclovir", "Valacyclovir 500 mg (Valtrex)", "VALACYCLOVIR HCL 500 MG TABLET", 30, 1, "herpes cold sore", cost_plus=("Valacyclovir", "500mg", "Tablet", 30)),
    Drug("rx_dapagliflozin", "Farxiga 10 mg, generic", "DAPAGLIFLOZIN 10 MG TABLET", 30, 1, "diabetes heart failure kidney dapagliflozin", cost_plus=("Dapagliflozin Propanediol", "10mg", "Tablet", 30)),
    Drug("rx_prep", "PrEP, generic Truvada", "EMTRICITABINE-TENOFOVIR DISOPROXIL FUMARATE 200-300 MG TAB", 30, 1, "hiv prevention", "Free as preventive care for HIV prevention.", preventive=True),
    Drug("rx_birth_control", "Birth control pill, generic", "NORG-ETHIN ESTRA 0.25-0.035 MG", 28, 1, "contraceptive oral contraception sprintec", preventive=True),
    Drug("rx_lantus", "Insulin glargine (Lantus), 1 vial", "LANTUS 100 UNIT/ML VIAL", 10, 2, "diabetes long acting", insulin=True),
    Drug("rx_lispro", "Insulin lispro (Humalog), 1 vial", "INSULIN LISPRO 100 UNIT/ML VL", 10, 2, "diabetes rapid acting", insulin=True),
    Drug("rx_eliquis", "Eliquis 5 mg, twice daily", "ELIQUIS 5 MG TABLET", 60, 2, "blood thinner clot apixaban afib brand"),
    Drug("rx_xarelto", "Xarelto 20 mg", "XARELTO 20 MG TABLET", 30, 2, "blood thinner clot rivaroxaban brand"),
    Drug("rx_jardiance", "Jardiance 10 mg", "JARDIANCE 10 MG TABLET", 30, 2, "diabetes heart empagliflozin brand"),
    Drug("rx_ozempic", "Ozempic 1 mg weekly", "OZEMPIC 1 MG/DOSE (4 MG/3 ML) PEN", 3, 2, "glp1 semaglutide diabetes", "Covered for diabetes, not weight loss. " + _PA),
    Drug("rx_mounjaro", "Mounjaro 5 mg weekly", "MOUNJARO 5 MG/0.5 ML PEN", 2, 2, "glp1 tirzepatide diabetes", "Covered for diabetes, not weight loss. " + _PA),
    Drug("rx_nurtec", "Nurtec, 8 tablets", "NURTEC ODT 75 MG TABLET", 8, 3, "migraine rimegepant brand", _PA),
    Drug("rx_aimovig", "Aimovig 70 mg monthly", "AIMOVIG 70 MG/ML AUTOINJECTOR", 1, 3, "migraine injection cgrp", _PA),
    Drug("rx_dupixent", "Dupixent 300 mg, 2 pens", "DUPIXENT 300 MG/2 ML PEN", 4, 4, "eczema asthma biologic specialty", _PA + " Manufacturer copay cards can cut this sharply."),
    Drug("rx_humira", "Humira, 2 pens", "HUMIRA PEN 40 MG/0.8 ML", 2, 4, "arthritis crohn's biologic specialty adalimumab", _PA + " Much cheaper biosimilars exist; ask which one your plan prefers."),
]


def load_prices(nadac_csv: Path, cost_plus_json: Path) -> tuple[dict[str, dict], list[str]]:
    """Return ``{drug id: {"price", "cash", "cash_url"}}`` and a list of drugs that found no price."""
    newest: dict[tuple[str, str], tuple[tuple[str, str, str], float]] = {}
    wanted = {d.nadac for d in DRUGS}
    with nadac_csv.open(encoding="utf-8", errors="replace", newline="") as fh:
        for r in csv.DictReader(fh):
            desc = r["NDC Description"]
            if desc not in wanted:
                continue
            mm, dd, yy = r["Effective Date"].split("/")
            key = (desc, r["NDC"])
            if key not in newest or (yy, mm, dd) >= newest[key][0]:
                newest[key] = ((yy, mm, dd), float(r["NADAC Per Unit"]))
    unit: dict[str, list[float]] = defaultdict(list)
    for (desc, _), (_, price) in newest.items():
        unit[desc].append(price)

    catalog = json.loads(cost_plus_json.read_text(encoding="utf-8"))["results"]
    out, missing = {}, []
    for d in DRUGS:
        if d.nadac not in unit:
            missing.append(d.id)
            continue
        entry = {"price": round(statistics.median(unit[d.nadac]) * d.qty + DISPENSING_FEE, 2)}
        if d.cost_plus:
            name, strength, form, units = d.cost_plus
            hits = [
                (float(x["unit_price"].strip("$").replace(",", "")), x["url"]) for x in catalog
                if x["medication_name"].lower().startswith(name.lower()) and "/" not in x["medication_name"]
                and x["strength"].replace(" ", "").lower() == strength.lower() and form.lower() in x["form"].lower()
            ]
            if hits:
                price, url = min(hits)
                # Single-container items (inhalers, sprays) are priced per package.
                entry |= {"cash": round(price * units + COST_PLUS_LABOR + COST_PLUS_SHIPPING, 2), "cash_url": url}
            else:
                missing.append(d.id + " (cost plus)")
        out[d.id] = entry
    return out, missing
