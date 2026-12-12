"""Hospital systems, and which ones an insurer's own published network leaves out.

Insurer rate files can list providers who are not in the plan's network. LifeWise's 2026 file tags
thousands of UW Medicine doctors "Lifewise Primary", while LifeWise's own hospital list for that
network has no UW hospital. Where the two disagree, the published list wins: wrongly calling a
hospital in network can cost someone thousands of dollars.
"""

from __future__ import annotations

import re

# System -> clinic names that belong to it.
HOSPITAL_SYSTEMS: dict[str, str] = {
    "UW Medicine": r"^uw |uw medicine|harborview|university of washington",
    "Fred Hutchinson": r"fred hutch",
    "Virginia Mason": r"^virginia mason",
    "EvergreenHealth": r"^evergreenhealth|king county public hospital district no 2",
    "Overlake": r"^overlake (medical|hospital)",
    "Valley Medical Center": r"^valley (medical|laboratory)|public hospital district 1 of king",
    "MultiCare": r"^multicare",
    "Swedish": r"^swedish|swed cancer",
    "Providence": r"^providence",
    "Seattle Children's": r"^seattle child|^child(rens|ren's) university med",
    "Virginia Mason Franciscan": r"franciscan medical|commonspirit|highline medical center|^(st|saint) (elizabeth|francis|anne|anthony|joseph|clare)\b",
    "Snoqualmie Valley": r"^snoqualmie valley|public hosp\w* dist\w* no 4",
}

# Insurer -> (source, systems with a King County hospital that its published list leaves out).
NOT_IN_NETWORK: dict[str, tuple[str, tuple[str, ...]]] = {
    "lifewise": (
        "https://www.lifewisewa.com/documents/050819_2026.pdf",
        ("UW Medicine", "Fred Hutchinson", "Virginia Mason", "EvergreenHealth", "Overlake", "Valley Medical Center", "MultiCare"),
    ),
    # Missing from both its hospital list and the provider groups its rate file tags "Washington Individual
    # Connect Network". Its Find Care directory agreed on the first three, checked December 2026.
    "regence": (
        "https://beonbrand.getbynder.com/m/272d1ebeceedbf3c/original/2026-WA-Network-Map-and-Fact-Sheet-IAFN-ICON-Digital.pdf",
        ("UW Medicine", "Virginia Mason", "EvergreenHealth", "Fred Hutchinson", "Overlake", "Valley Medical Center", "MultiCare"),
    ),
}


def hospital_system(clinic: str) -> str | None:
    """The hospital system a clinic belongs to, if any."""
    return next((s for s, pattern in HOSPITAL_SYSTEMS.items() if re.search(pattern, clinic, re.I)), None)


def needs_referral(carrier: str, clinic: str) -> bool:
    """Kaiser pays outside groups mostly on referral, so a price in its file isn't open access.

    Its 2027 benefit summary: the plan covers a specialist "only if you have a referral".
    """
    return carrier == "kaiser" and not re.search(r"\b(kaiser|permanente)\b", clinic, re.I)


# For clinics, Regence's own file says who is in Individual Connect, and its Find Care directory agreed every
# time we checked. Equipment suppliers are the exception: the directory lists local ones the file reaches only
# through BlueCard. Add a name after looking it up there. A mail-order supplier wasn't listed (December 2026).
BLUECARD_CONFIRMED = r"^(performance home medical|lincare|bellevue healthcare|sound oxygen service)$"
BLUECARD_ABSENT = r"^(aeroflow health|neighborcare health|navos)$"


def bluecard_confirmed(clinic: str) -> bool:
    return bool(re.search(BLUECARD_CONFIRMED, clinic, re.I))


def out_of_network(carrier: str, clinic: str) -> bool:
    if carrier == "bluecard":  # only Regence uses it
        return bool(re.search(BLUECARD_ABSENT, clinic, re.I)) or out_of_network("regence", clinic)
    return carrier in NOT_IN_NETWORK and hospital_system(clinic) in NOT_IN_NETWORK[carrier][1]
