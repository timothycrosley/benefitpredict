"""Shared restrictions for exchange drug list PDF imports."""

import re

NOTES = {
    "BE": "Possible benefit exclusion",
    "DO": "Dose optimization",
    "SP": "Specialty pharmacy",
    "LD": "Limited distribution",
    "$0": "Check preventive benefit",
    "$0 ($0 copay for pre-exposure prophylaxis)": "Check preventive benefit for pre-exposure prophylaxis",
    "INF": "Infertility",
    "LMSP": "Lumicera specialty pharmacy required",
    "MSP": "Specialty pharmacy required",
    "M": "Medical benefit",
    "OTC": "Over the counter",
    "RDX": "Diagnosis restriction",
    "RS": "Specialist restriction",
    "SF": "Two 15-day fills per month for the first three months",
    "SMKG": "Smoking cessation",
    "VAC": "Vaccine program",
    "¢": "RxCENTS",
}


def rule(name, tier, codes, united_plan=False):
    flags = "".join("1" if c in codes else "0" for c in ("PA", "ST", "QL"))
    notes = []
    if not re.search(
        r"\d+(?:\.\d+)?\s*(?:mcg|mg|gm|ml|%|units?)",
        name.split("(QL=")[0],
        re.IGNORECASE,
    ):
        notes.append("Strength unspecified")
    if "prior authorization" in name.lower():
        flags = "?" + flags[1:]
        notes.append("Check preapproval conditions in this entry")
    for c in codes:
        if not c or c in ("PA", "ST", "QL"):
            continue
        if united_plan and c.startswith(
            (
                "Maximum quantity",
                "Benefit maximum",
                "$0 Copay",
                "$0 copay",
                "Maximum ",
                "Maxiumum of ",
                "1 vaccination dose",
            )
        ):
            notes.append(c.replace("Maxiumum", "Maximum"))
        elif united_plan and c in {"SP", "MME", "7D"}:
            notes.append(
                {
                    "SP": "Specialty medication",
                    "MME": "Morphine milligram equivalent limit",
                    "7D": "7-day limit",
                }[c]
            )
        else:
            notes.append(NOTES[c])
    return tier, flags, " · ".join(notes)
