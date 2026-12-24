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


def pooled(pin):
    data = json.loads(Path(__file__).with_name("workplace_release.json").read_bytes())
    summary = data["summary"]
    if summary["market"] != pin["version"]:
        raise ValueError("Rebuild workplace summaries against the new care release")
    volumes = summary["workplace"]
    return {
        "negotiated": pin["stats"]["negotiated"] + volumes["negotiated"],
        "total": pin["stats"]["total"] + sum(volumes.values()),
        "counties": data["combined_counties"],
        "services": summary["services"],
    }


def billions(amount):
    return f"{amount // 10_000_000 / 100:.2f}"


def release():
    return json.loads((ROOT / "scripts/care_release.json").read_bytes())


def directory(report, pin=None):
    markets = coverage(report)
    linked = (pin or release())["stats"]["markets"]
    items = []
    for code, row in sorted(markets.items(), key=lambda pair: pair[1][0]):
        url = target(code)
        description_text = row[4].replace(
            "No verified network matches", "No verified doctor or pharmacy directory matches"
        )
        marker = "" if code in linked else " data-historical-prices"
        note = "" if code in linked else " · No prices linked to 2027 plans"
        items.append(
            f'        <li data-code="{code}"{marker}><a href="{url}"><strong>{escape(row[0])}</strong>'
            f"<span>{escape(description_text)}{note}</span></a></li>"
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


def overview(report, pin=None):
    rows = coverage(report)

    def count(index):
        return sum(number(row[index]) for row in rows.values() if row[index] != "—")

    stats = (pin or release())["stats"]
    pool = pooled(pin or release())
    priced_counties = pool["counties"]
    codes, indexed = stats["codes"], stats["indexed"]
    metrics = [
        ("Searchable prices", f"{billions(pool['total'])}B+"),
        ("Searchable billing codes", f"{pool['services']:,}"),
        ("County areas with prices", f"{priced_counties:,}"),
        ("US coverage", "50 + DC"),
        ("Marketplace plans", f"{count(9):,}"),
        ("Plans with drug lists", f"{count(10):,}"),
        ("Clinician listings", f"{count(16):,}"),
        ("Pharmacy registrations", f"{count(14):,}"),
    ]
    counters = "".join(
        f"<div><dt>{title}</dt><dd>{value}</dd></div>" for title, value in metrics
    )
    plans_2027 = sum(number(row[9]) for row in rows.values() if row[7] == "2027")
    return (
        f"<dl>{counters}</dl>\n"
        "<details><summary>What’s included in these counts?</summary>"
        f"<p>In this release, {priced_counties:,} of {count(8):,} county areas have published prices. "
        "Workplace and Marketplace totals include negotiated rates, fee schedules, facility charges, daily rates and derived estimates. "
        "A single record can contain several amounts.</p>"
        f"<p>The Marketplace downloads contain {codes:,} distinct billing codes "
        f"across all states and years. The explorer includes {indexed:,} of those. The other {codes-indexed:,} "
        "have no eligible amounts in the explorer. "
        '<a href="https://github.com/timothycrosley/benefitpredict/blob/main/docs/pricing-breadth.md">'
        "See pricing coverage by state ↗</a></p>"
        f"<p>Of {plans_2027:,} listed 2027 plans, {stats['linked']:,} have at least one local price somewhere they’re offered. "
        "This includes inferred network matches. A plan may have prices in one county or for one service only.</p>"
        "<p>The plan total counts each plan once per state or DC in the year shown on the map. "
        "It includes 2026 reference plans and plans that require a personal quote. "
        f"Drug list totals include partial and historical lists. {count(11):,} plans have complete 2027 lists.</p>"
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


def render(html, pin):
    report = (ROOT / "docs/us-coverage.md").read_text()
    for section, content in [
        ("states", directory(report, pin)),
        ("tiles", tiles(report)),
        ("overview", overview(report, pin)),
    ]:
        start, end = f"<!-- {section} -->", f"<!-- /{section} -->"
        before, rest = html.split(start)
        _, after = rest.split(end)
        html = before + start + "\n" + content + "\n        " + end + after
    stats = pooled(pin)
    for pattern, value in [
        (r'data-care-release="[^"]+"', f'data-care-release="{pin["version"]}"'),
        (r'[0-9.]+ (?:million|billion) negotiated rates', f'{billions(stats["negotiated"])} billion negotiated rates'),
        (r'[0-9.]+ (?:million|billion) published amounts', f'{billions(stats["total"])} billion published amounts'),
        (r'[0-9.]+ (?:million|billion) searchable prices', f'{billions(stats["total"])} billion searchable prices'),
    ]:
        html, n = re.subn(pattern, value, html)
        if n != 1:
            raise ValueError("Missing or duplicate homepage field " + pattern)
    return html


if __name__ == "__main__":
    area_pages()
    home = ROOT / "site/index.html"
    home.write_text(render(home.read_text(), release()))
    calculator = ROOT / "site/us/index.html"
    calculator.write_text(version_assets(calculator))
