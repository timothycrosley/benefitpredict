"""Build the no-JavaScript state directory from the audited coverage table."""

import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def description(code, year, plans, drugs, stores, doctors):
    if code == "WA":
        return "2027 plans, premiums and clinic prices · Washington calculator"
    if year == 2026:
        return "2027 county estimates · 2026 plan comparison"
    if code == "CO":
        return f"2027 · {plans} plans · County estimates and personal quotes"
    if code == "DC":
        return "2027 · CareFirst premiums · Kaiser estimates and quotes"
    if code == "NY":
        return "2027 household rates · County availability provisional"
    if code in {"OR", "ID", "RI"}:
        return f"2027 · {plans} plans · Estimated premiums from state rate examples"
    if code == "VT":
        return "2027 household rates · Excludes catastrophic plans"
    matches = (
        "Doctor and pharmacy matches"
        if stores and doctors
        else "Pharmacy matches"
        if stores
        else "Doctor matches"
        if doctors
        else "No verified network matches"
    )
    return f"2027 premiums · {drugs} of {plans} drug lists · {matches}"


def directory(report):
    markets = json.loads((ROOT / "site/us/data/states.json").read_text())
    rows = {}
    for line in report.splitlines():
        cells = [v.strip() for v in line.strip("|").split("|")]
        if len(cells) == 20 and cells[7] in ("2026", "2027"):
            rows[cells[0]] = cells[4]
    if len(rows) != 51 or set(rows) != {name for name, _ in markets.values()}:
        raise ValueError("Expected 50 states and DC in the coverage report")
    items = []
    for code, (name, _) in sorted(markets.items(), key=lambda pair: pair[1][0]):
        url = "./wa/" if code == "WA" else "./us/#" + code
        items.append(
            f'        <li data-code="{code}"><a href="{url}"><strong>{escape(name)}</strong>'
            f"<span>{escape(rows[name])}</span></a></li>"
        )
    return "\n".join(items)


if __name__ == "__main__":
    home = ROOT / "site/index.html"
    before, content = home.read_text().split("<!-- states -->")
    _, after = content.split("<!-- /states -->")
    entries = directory((ROOT / "docs/us-coverage.md").read_text())
    home.write_text(
        before + "<!-- states -->\n" + entries + "\n        <!-- /states -->" + after
    )
