"""Build county-level 2026 or 2027 exchange rates from OIC individual rate schedules.

Run `uv run --frozen python -m benefitpredict.regions.wa.state_filings`.
Use --cache DIR to retain an OIC snapshot and reparse without network access.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

import httpx

from . import wa_data_root
from .king.filings import CARRIER_BY_ISSUER, OIC_PAGE, _field

YEAR = 2027
OUTPUT = wa_data_root() / "data/filings.json"
ISSUERS = {**CARRIER_BY_ISSUER, "23371": "kaiser_nw", "71281": "regence_or"}

# The same rating area can have several *different* sets of counties for sale.
# Validate geographic names here, but derive availability only from each filing.
RATING_AREAS = {
    1: ("King",),
    2: ("Clallam", "Cowlitz", "Grays Harbor", "Jefferson", "Kitsap", "Lewis", "Pacific", "Wahkiakum"),
    3: ("Clark", "Klickitat", "Skamania"),
    4: ("Ferry", "Lincoln", "Pend Oreille", "Spokane", "Stevens"),
    5: ("Mason", "Pierce", "Thurston"),
    6: ("Benton", "Franklin", "Kittitas", "Yakima"),
    7: ("Adams", "Chelan", "Douglas", "Grant", "Okanogan"),
    8: ("Island", "San Juan", "Skagit", "Snohomish", "Whatcom"),
    9: ("Asotin", "Columbia", "Garfield", "Walla Walla", "Whitman"),
}
COUNTIES = {county: area for area, names in RATING_AREAS.items() for county in names}


def schedule_urls(html: str, year: int = YEAR) -> list[str]:
    section = re.search(rf"<h2>{year} plans</h2>(.*?)</table>", html, re.S | re.I)
    if not section:
        raise ValueError(f"Missing OIC {year} plan table")
    paths = re.findall(r'href="(/sites/default/files/[^"]+\.pdf)"', section[1], re.I)
    expected = {2026: 14, 2027: 13}[year]
    if len(set(paths)) != expected or len(paths) != expected:
        raise ValueError(f"Expected {expected} OIC schedules including off-exchange issuers, review changes")
    return [urljoin(OIC_PAGE, path) for path in paths]


def _availability(block: str, plan_id: str) -> dict[int, list[str]]:
    rows = re.findall(r"^[ \t]*([1-9])\s+(Yes|No|N/A)\b(.*)$", block, re.M)
    if [int(area) for area, _, _ in rows] != list(RATING_AREAS):
        raise ValueError(f"{plan_id}: missing or unordered geography rows")
    available = {}
    for number, status, names in rows:
        if status != "Yes":
            continue
        area = int(number)
        counties = re.split(r",\s*(?:and\s+)?|\s+and\s+", names.strip())
        if any(COUNTIES.get(county) != area for county in counties):
            raise ValueError(f"{plan_id}: unexpected county for area {number}: {names}")
        available[area] = counties
    if not available:
        raise ValueError(f"{plan_id}: no available counties")
    return available


def _premiums(block: str, plan_id: str, available: dict[int, list[str]]) -> dict[int, list[float]]:
    # Unavailable areas have blank columns. Only consume prices for "Yes" rows,
    # in area order. All 2027 schedules repeat identical rates for smokers.
    rates = {area: [] for area in available}
    for row in re.finditer(r"^[ \t]*(0-14|\d\d)(?:\s*(?:\+|and\s+\w+))?[ \t]+([\d,]+\.\d\d.*)$", block, re.M):
        age = 14 if row[1] == "0-14" else int(row[1])
        values = [float(value.replace(",", "")) for value in row[2].split()]
        n = len(rates)
        if len(values) != 2 * n or values[:n] != values[n:]:
            raise ValueError(f"{plan_id}: missing, shifted or distinct smoker rates for age {age}")
        for area, price in zip(rates, values[:n], strict=True):
            if age != len(rates[area]) + 14 or not price > 0:
                raise ValueError(f"{plan_id}: unexpected age or price for area {area}, age {age}")
            rates[area].append(price)
    if any(len(prices) != 51 for prices in rates.values()):
        raise ValueError(f"{plan_id}: expected ages 0-14 through 64+")
    return rates


def parse_schedule(text: str, source: str, year: int = YEAR) -> dict[str, list[dict]]:
    """Return exchange plans by county. A plan ID can have different premiums across areas."""
    result: dict[str, list[dict]] = {}
    blocks = text.split("Plan Name:")[1:]
    if not blocks or len(blocks) != text.count("HIOS Plan ID:"):
        raise ValueError(f"{source}: unexpected schedule layout")
    for body in blocks:
        block = "Plan Name:" + body
        plan_id = _field(block, "HIOS Plan ID")
        if not re.fullmatch(r"\d{5}WA\d{7}", plan_id) or _field(block, "Effective Date") != f"1/1/{year}":
            raise ValueError(f"{plan_id}: invalid HIOS ID or effective date")
        exchange = _field(block, "Exchange Status").lower()
        if exchange == "outside the exchange":
            continue
        if exchange not in ("both inside and outside the exchange", "inside the exchange", "in the exchange"):
            raise ValueError(f"{plan_id}: unknown exchange status {exchange}")
        available = _availability(block, plan_id)
        prices = _premiums(block, plan_id, available)
        plan = {
            "id": plan_id, "carrier": ISSUERS[plan_id[:5]], "name": _field(block, "Plan Name"),
            "metal": _field(block, "Metal Level"), "standard": not _field(block, "Plan Type").startswith("Non-"),
            "source": source,
        }
        # Kaiser's 2026 metal field sometimes repeats the entire product name.
        if year == 2026 and plan_id.startswith("80473"):
            match = re.search(r"\b(Gold|Silver|Bronze|Catastrophic)\b", plan["metal"])
            if match:
                plan["metal"] = match[1]
        if plan["metal"] not in ("Bronze", "Silver", "Gold", "Catastrophic"):
            raise ValueError(f"{plan_id}: unexpected metal")
        for area, names in available.items():
            for county in names:
                result.setdefault(county, []).append({**plan, "premiums": prices[area]})
    return result


def build(folder: Path, year: int = YEAR) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    timestamps = []

    def fetch(url: str, filename: str) -> Path:
        path = folder / filename
        if not path.exists():
            response = httpx.get(url, follow_redirects=True, timeout=60)
            response.raise_for_status()
            path.write_bytes(response.content)
        timestamps.append(path.stat().st_mtime)
        return path

    counties = {county: [] for county in sorted(COUNTIES)}
    for url in schedule_urls(fetch(OIC_PAGE, "oic.html").read_text(), year):
        pdf = fetch(url, Path(urlsplit(url).path).name)
        text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
        for county, plans in parse_schedule(text, url, year).items():
            counties[county].extend(plans)
    for county, plans in counties.items():
        plans.sort(key=lambda row: row["id"])
        if not plans or len({row["id"] for row in plans}) != len(plans):
            raise ValueError(f"{county}: duplicate or missing plans")
    if {plan["carrier"] for plans in counties.values() for plan in plans} != set(ISSUERS.values()):
        raise ValueError("Unexpected issuer coverage")
    # Reprocessing cached inputs must not make old schedules look fresh.
    checked = datetime.fromtimestamp(min(timestamps), ZoneInfo("America/Los_Angeles")).date()
    return {"year": year, "checked": checked.isoformat(), "source": OIC_PAGE, "counties": counties}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        snapshot = build(args.cache or Path(temp))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{len(snapshot['counties'])} counties, {sum(map(len, snapshot['counties'].values()))} county plan listings")


if __name__ == "__main__":
    main()
