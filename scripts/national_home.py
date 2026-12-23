"""Build the no-JavaScript state directory from the audited coverage table."""

import hashlib
import json
import re
import unicodedata
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def description(code, year, plans, drugs, stores, doctors):
    if code == "WA":
        return "2027 plans, premiums and clinic prices · Washington calculator"
    if year == 2026:
        return "2027 estimates · 2026 plans for reference"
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


def coverage(report):
    markets = json.loads((ROOT / "site/us/data/states.json").read_text())
    rows = {}
    for line in report.splitlines():
        cells = [v.strip() for v in line.strip("|").split("|")]
        if len(cells) == 20 and cells[7] in ("2026", "2027"):
            rows[cells[0]] = cells
    if len(rows) != 51 or set(rows) != {name for name, _ in markets.values()}:
        raise ValueError("Expected 50 states and DC in the coverage report")
    return {code: rows[name] for code, (name, _) in markets.items()}


def target(code):
    return f"./{code.lower()}/"


def directory(report):
    items = []
    for code, row in sorted(coverage(report).items(), key=lambda pair: pair[1][0]):
        url = target(code)
        items.append(
            f'        <li data-code="{code}"><a href="{url}"><strong>{escape(row[0])}</strong>'
            f"<span>{escape(row[4])}</span></a></li>"
        )
    return "\n".join(items)


# Equal-sized targets keep small states and DC usable on narrow screens.
GRID = """
AK .. .. .. .. .. .. .. .. .. .. ME
WA ID MT ND MN WI .. MI .. .. VT NH
OR NV WY SD IA IL IN OH PA NY MA ..
CA UT CO NE MO KY WV VA MD NJ CT RI
.. AZ NM KS AR TN .. NC DC DE .. ..
.. .. .. OK LA MS AL GA SC .. .. ..
HI .. .. TX .. .. .. .. FL .. .. ..
"""


def number(value):
    return int(value.replace(",", ""))


def tiles(report):
    rows = coverage(report)
    links = []
    for y, line in enumerate(GRID.strip().splitlines(), 1):
        for x, code in enumerate(line.split(), 1):
            if code == "..":
                continue
            row = rows.pop(code)
            plans = number(row[9])
            band = 1 if plans < 50 else 2 if plans < 100 else 3 if plans < 200 else 4
            label = (
                f"{escape(row[0])} · 2027 estimates · {row[9]} plans (2026 reference)"
                if row[7] == "2026"
                else f"{escape(row[0])} · {row[9]} plans · {row[7]}"
            )
            links.append(
                f'            <a href="{target(code)}" class="band{band}" '
                f'style="grid-area:{y}/{x}" aria-label="{label}">{code}</a>'
            )
    if rows:
        raise ValueError(f"Missing map tiles: {list(rows)}")
    return "\n".join(links)


def overview(report):
    rows = coverage(report)

    def count(index):
        return sum(number(row[index]) for row in rows.values() if row[index] != "—")

    metrics = [
        (8, "County areas"),
        (9, "Marketplace plans"),
        (10, "Plans with drug lists"),
        (16, "Clinician listings"),
        (14, "Pharmacy registrations"),
    ]
    stats = "".join(
        f"<div><dt>{title}</dt><dd>{count(index):,}</dd></div>"
        for index, title in metrics
    )
    stats += "<div><dt>Billing codes with prices</dt><dd>20,742</dd></div>"
    return (
        f"<dl>{stats}</dl>\n"
        "<details><summary>What’s included in these counts?</summary>"
        "<p>Each billing code counts once across all states, DC and available years. "
        "Prices depend on the plan, county and billing unit. "
        '<a href="https://github.com/timothycrosley/benefitpredict/blob/main/docs/pricing-breadth.md">'
        "See pricing coverage by state ↗</a></p>"
        "<p>Each state contributes its displayed plan year (2026 or 2027). "
        "Plans are counted once per state, even when offered in several counties. "
        "Some plans require a personal quote.</p>"
        "<p>Directory totals exclude Washington’s separate directories. "
        f"{count(17):,} clinician listings and {count(15):,} pharmacy registrations "
        "have a match to at least one plan. Listings can repeat across locations. "
        "A missing match leaves participation unknown. "
        '<a href="https://github.com/timothycrosley/benefitpredict/blob/main/docs/us-coverage.md">'
        "Coverage report ↗</a></p></details>"
    )


def version_assets(page):
    """Keep the national directory's markup and cached styles/scripts in sync."""

    def version(match):
        path = match[2]
        digest = hashlib.sha256((page.parent / path).read_bytes()).hexdigest()[:10]
        return f'{match[1]}"{path}?v={digest}"'

    return re.sub(
        r'(src=|href=)"(\.{1,2}/[^"?]+\.(?:css|js))(?:\?v=[a-f0-9]+)?"',
        version,
        page.read_text(),
    )


def area_pages():
    """Write small entry points for direct links on static hosts."""
    site = ROOT / "site"
    template = (site / "us/index.html").read_text()
    footer = re.search(r"<footer\b.*?</footer>", template, re.DOTALL)[0]
    for code, (state, _) in json.loads(
        (site / "us/data/states.json").read_text()
    ).items():
        if code == "WA":
            continue
        areas = json.loads((site / f"us/data/{code}.json").read_text())
        seen = {"ai"}  # Reserved for the shared AI guide.
        for fips, (name, *_) in [("", [state]), *areas.items()]:
            slug = ""
            if fips:
                bare = re.sub(
                    r" (County|Parish|Borough|Census Area|Municipality)$", "", name
                )
                plain = (
                    unicodedata.normalize("NFKD", bare)
                    .encode("ascii", "ignore")
                    .decode()
                )
                slug = re.sub("[^a-z0-9]+", "-", plain.lower()).strip("-")
            if slug in seen:
                raise ValueError((code, slug))
            seen.add(slug)
            folder = site / code.lower() / slug
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "index.html").write_text(
                f'<!doctype html><html lang="en" data-state="{code}" data-county="{fips}">'
                '<head><meta charset="utf-8"><base href="/us/">'
                '<meta name="viewport" content="width=device-width, initial-scale=1">'
                '<link rel="icon" href="../wa/king/mark.svg">'
                f"<title>{escape(name)} · BenefitPredict</title>"
                '<script type="module" src="./area.js"></script></head>'
                '<body>Loading BenefitPredict… <a href="/">All states</a>'
                f"<noscript>Enable JavaScript to use the calculator.{footer}</noscript></body></html>\n"
            )


if __name__ == "__main__":
    area_pages()
    home = ROOT / "site/index.html"
    html = home.read_text()
    report = (ROOT / "docs/us-coverage.md").read_text()
    for section, render in [
        ("states", directory),
        ("tiles", tiles),
        ("overview", overview),
    ]:
        start, end = f"<!-- {section} -->", f"<!-- /{section} -->"
        before, content = html.split(start)
        _, after = content.split(end)
        html = before + start + "\n" + render(report) + "\n        " + end + after
    home.write_text(html)
    calculator = ROOT / "site/us/index.html"
    calculator.write_text(version_assets(calculator))
