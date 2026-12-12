"""Approved premiums, read from the rate schedules insurers filed with the state.

Source: Washington Office of the Insurance Commissioner, "2027 plan rates" PDFs.
"""

from __future__ import annotations

import json
import re
import subprocess
from functools import cache
from pathlib import Path


def filings_path(year: int) -> Path:
    return Path(__file__).with_name(f"king_county_{year}_filings.json")

OIC_PAGE = "https://www.insurance.wa.gov/insurance-resources/health-insurance/health-insurance-coverage/individual-and-family-health-plans-premiums"

CARRIER_BY_ISSUER = {
    "53732": "bridgespan", "18581": "chpw", "61836": "ambetter", "80473": "kaiser", "84481": "molina",
    "49831": "premera", "87718": "regence", "62650": "uhc", "12435": "wellpoint",
    "38498": "lifewise",
}


@cache
def marketplace_filings(year: int = 2027) -> list[dict]:
    """Every plan that year sold to King County residents on Washington Healthplanfinder."""
    return json.loads(filings_path(year).read_text(encoding="utf-8"))


def _field(block: str, label: str) -> str:
    return re.search(label + r":\s+(.*)", block)[1].strip()


def parse_rate_schedule(text: str) -> list[dict]:
    """King County (rating area 1) exchange plans in one insurer's filing, with premium by age."""
    plans = []
    for block in re.split(r"(?=Plan Name:)", text)[1:]:
        area = re.search(r"^\s*1\s+(Yes|No|N/A)\s*(.*)$", block, re.M)
        exchange = _field(block, "Exchange Status").lower()
        sold_on_exchange = "both" in exchange or not exchange.startswith("outside")
        if not (area and area[1] == "Yes" and "King" in area[2] and sold_on_exchange):
            continue
        ages: dict[int, float] = {}
        for line in block.splitlines():
            m = re.match(r"\s*(0-14|\d\d)(?:\s*(?:\+|and\s+\w+))?\s+([\d,]+\.\d\d)", line)
            if m:
                ages[14 if m[1] == "0-14" else int(m[1])] = float(m[2].replace(",", ""))
        if sorted(ages) != list(range(14, 65)):
            raise ValueError(f"{_field(block, 'HIOS Plan ID')}: expected ages 0-14 through 64, got {sorted(ages)}")
        plan_id = _field(block, "HIOS Plan ID")
        plans.append({
            "id": plan_id,
            "carrier": CARRIER_BY_ISSUER[plan_id[:5]],
            "name": _field(block, "Plan Name"),
            # Kaiser's 2026 filing repeats the plan name in the metal field.
            "metal": next(m for m in ("Catastrophic", "Bronze", "Silver", "Gold") if m in _field(block, "Metal Level")),
            "standard": not _field(block, "Plan Type").startswith("Non-"),
            "premiums": [ages[a] for a in range(14, 65)],
        })
    return plans


def parse_filings(folder: Path) -> list[dict]:
    plans: list[dict] = []
    for pdf in sorted(folder.glob("*.pdf")):
        text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
        plans += parse_rate_schedule(text)
    return sorted(plans, key=lambda p: p["id"])
