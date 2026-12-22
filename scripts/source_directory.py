"""Build the public source guide and searchable audit index, without network requests."""

import ast
import json
import re
import subprocess
from html import escape, unescape
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from .national import sources
else:
    from national import sources

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "site/sources"
REPO = "https://github.com/timothycrosley/benefitpredict/blob/main/"
STATES = json.loads((ROOT / "site/us/data/states.json").read_text())
USES = {
    "Plan benefits": "Plan summaries and policies document cost sharing, covered services and exclusions for the comparison.",
    "Premiums": "Filing and rate tables supply or cross-check premiums, rating areas and benchmark examples.",
    "Drug coverage": "Formularies identify listed medicines, tiers and restrictions where available.",
    "Drug prices": "Drug identifiers, quantities and price records support prescription and cash price estimates.",
    "Provider directories": "Insurer directories help check participating providers. A finder link alone does not confirm a match.",
    "Pharmacies": "Store directories and search tools help check pharmacy participation for a plan and year.",
    "Care prices": "Published rates supply service prices before deductibles, copays and coinsurance are applied.",
    "Hospitals and assistance": "Facility records and assistance policies describe locations, quality measures or financial help.",
    "Quality and claims": "Reporting records and policies provide context for ratings, claims and member experience.",
    "Preapproval": "Coverage rules and request records help identify services that may require approval.",
    "Service areas": "Area and network documents help identify where a plan offers coverage or care away from home.",
    "Video care": "Benefit records identify services with separate virtual visit terms.",
    "Plan extras": "Member materials describe optional programs and the assumptions used for rewards.",
    "Household savings": "Eligibility rules and thresholds inform estimates of household assistance or tax savings.",
    "Geography": "Geographic files connect ZIP areas, counties, maps and approximate distances.",
    "Appeals and rights": "Reference for billing disputes, coverage decisions and review processes.",
    "Public directories": "Registry and facility records supply identifiers and locations for local searches.",
    "Care examples": "Survey records inform examples of visit frequency.",
    "Methods and checks": "Background or validation reference. Inclusion here does not mean it supplies a price or a network match.",
}
TOPICS = [
    ("pharmac|finder|drugstore", "Pharmacies"),
    ("drug_price|rx_identity|nadac|rxnorm|costplus|medicines", "Drug prices"),
    ("drug|formular|_rx|retail|tiers|rx\\.", "Drug coverage"),
    ("complaint|marketplace|evidence|quality|claim", "Quality and claims"),
    ("approval|authorization", "Preapproval"),
    (
        "hospital_price|carrier|_rates|_networks|_moda|_sanford|_kaiser|prices",
        "Care prices",
    ),
    ("eligib|assistance|family|subsid", "Household savings"),
    ("community|hospital", "Hospitals and assistance"),
    (
        "clinician|groups|mixed|facilities|ambetter_network|provider|specialties",
        "Provider directories",
    ),
    ("registry|nppes|places|locations", "Public directories"),
    ("map|zips|distance|tiger|census", "Geography"),
    ("premium|filing|rate review|approved.*rate", "Premiums"),
    ("area|travel", "Service areas"),
    ("appeal", "Appeals and rights"),
    ("video", "Video care"),
    ("reward", "Plan extras"),
    ("meps", "Care examples"),
    ("benefit|sbc|coverage|standard|plan", "Plan benefits"),
]


def topic(text):
    return next(
        (t for pattern, t in TOPICS if re.search(pattern, text, re.IGNORECASE)),
        "Methods and checks",
    )


def clean(url):
    url = unescape(url.strip()).replace(" ", "%20")
    if re.search(
        r'[\\<>"`{}\s\x00-\x1f]|(?:token|signature|api[_-]?key|password|credential)=',
        url,
        re.IGNORECASE,
    ):
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        return None
    if (
        parts.scheme not in ("http", "https")
        or parts.username is not None
        or parts.password is not None
        or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]+", host)
    ):
        return None
    if host in {
        "www.w3.org",
        "benefitpredict.org",
        "pnw.kids",
        "timothycrosley.com",
        "github.com",
        "localhost",
    }:
        return None
    return url


def guide():
    html = []
    for line in (ROOT / "scripts/source_guide.txt").read_text().splitlines():
        if line.startswith("# "):
            if html:
                html.append("</dl></details>")
            html.append(f"<details><summary>{escape(line[2:])}</summary><dl>")
        else:
            _, _, title, url, use = line.split("|")
            if not clean(url) and not url.startswith(REPO):
                raise ValueError(url)
            html.append(
                f'<dt><a href="{escape(url)}">{escape(title)} ↗</a></dt><dd>{escape(use)}</dd>'
            )
    return "\n".join(html + ["</dl></details>"])


def state_codes():
    return {
        county[:2]: code
        for code in STATES
        if code != "WA"
        for county in json.loads((ROOT / f"site/us/data/{code}.json").read_text())
        if re.fullmatch(r"\d{5}", county)
    }


def references(value, field="", plan=""):
    if isinstance(value, str):
        if value.startswith(("https://", "http://")):
            yield value, field, plan
    elif isinstance(value, dict):
        if "id" in value and "name" in value and isinstance(value["name"], str):
            plan = " · ".join(
                str(value.get(k))
                for k in ("issuer", "carrier", "name", "id")
                if value.get(k)
            )
        for key, item in value.items():
            if key.startswith(("https://", "http://")):
                yield key, field, plan
            if isinstance(item, (dict, list, str)):
                yield from references(item, key, plan)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, (dict, list, str)):
                yield from references(item, field, plan)


def published():
    fips = state_codes()
    categories = {
        "data": "Plan benefits",
        "filings": "Plan benefits",
        "approvals": "Preapproval",
        "rx": "Drug coverage",
        "prices": "Care prices",
        "standards": "Plan benefits",
        "premiums": "Premiums",
        "video": "Video care",
        "travel": "Service areas",
        "services": "Drug coverage",
        "drugs": "Drug coverage",
        "areas": "Service areas",
        "marketplace": "Quality and claims",
        "quotes": "Plan benefits",
        "review": "Premiums",
        "plans": "Plan benefits",
        "locations": "Public directories",
        "pharmacies": "Pharmacies",
        "hospital-prices": "Care prices",
        "community": "Hospitals and assistance",
    }
    if __package__:
        from .wa_site_r2 import STAGE_DIR, wa_data_root
    else:
        from wa_site_r2 import STAGE_DIR, wa_data_root

    wa_root = wa_data_root()
    json_files = [(p, str(p.relative_to(ROOT)), False) for p in sorted((ROOT / "site/us").rglob("*.json"))]
    for p in sorted(wa_root.rglob("*.json")):
        if p.name in ("manifest.json", "data-release.json"):
            continue
        ref = "site/wa/data-release.json" if wa_root == STAGE_DIR else str(p.relative_to(ROOT))
        json_files.append((p, ref, True))
    for path, ref, wa in json_files:
        raw = path.read_bytes()
        if b"https:" not in raw and b"http:" not in raw:
            continue
        rel = path.relative_to(ROOT)
        key = path.stem if wa else rel.parts[2]
        code = "WA" if wa else rel.parts[3][:2]
        if code not in STATES:
            code = fips.get(path.stem[:2], "") if key != "rx" else ""
        obj = json.loads(raw)
        year = obj.get("year") if isinstance(obj, dict) else None
        base = categories.get(key, topic(key))
        for url, field, plan in references(obj):
            kind = base
            if field in ("Drug list", "formulary") or "@20" in field:
                kind = "Drug coverage"
            elif field in (
                "find",
                "Find providers",
                "Find doctors",
                "Provider & RX Links",
                "network",
            ):
                kind = "Provider directories"
            elif field == "cash_url":
                kind = "Drug prices"
            elif field == "policy" and not wa:
                kind = "Quality and claims"
            elif (
                re.search(r"rate|premium|exhibit", field, re.IGNORECASE)
                or key == "filings"
                and wa
            ):
                kind = "Premiums"
            label = (
                field
                if field[:1].isupper() or "@20" in field
                else {
                    "summary": "Summary of benefits",
                    "cash_url": "Cash price",
                    "limits_source": "Coverage limits",
                    "find": "Provider finder",
                    "tierSource": "Hospital assistance tier",
                }.get(field, "")
            )
            yield url, kind, code, label, plan, ref, year


def files():
    yield ROOT / "README.md"
    for folder in ["scripts", "src", "docs", "site/us", "site/wa", "ingest/src"]:
        for path in sorted((ROOT / folder).rglob("*")):
            if (
                path.suffix
                not in {
                    ".md",
                    ".py",
                    ".rs",
                    ".js",
                    ".mjs",
                    ".cjs",
                    ".html",
                    ".txt",
                    ".json",
                    ".csv",
                }
                or "vendor" in path.parts
            ):
                continue
            if path.suffix in (".json", ".txt", ".csv") and folder not in (
                "scripts",
                "src",
            ):
                continue
            if path.stem in {
                "source_links",
                "source_directory",
                "source_guide",
                "national_home",
                "reddit",
                "preview",
                "launch-report",
            }:
                continue
            if (
                folder == "site/wa"
                and path.parent != ROOT / folder
                and "king" not in path.parts
            ):
                continue
            yield path


def code_links(path):
    text = path.read_text()
    if path.suffix == ".md":
        for match in re.finditer(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", text):
            yield match[2], match[1], text.count("\n", 0, match.start()) + 1
    elif path.suffix == ".py":
        tree = ast.parse(text)
        # Never turn the literal prefix of a computed URL into a download.
        partial = {
            id(n)
            for expr in ast.walk(tree)
            if isinstance(expr, (ast.JoinedStr, ast.BinOp))
            for n in ast.walk(expr)
        }
        for node in ast.walk(tree):
            if id(node) in partial:
                continue
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and node.value.startswith(("https://", "http://"))
                and not re.search(r"[\s]|[-_=/]$", node.value)
                and not node.value.endswith((".", "%"))
            ):
                yield node.value, "", node.lineno
    else:
        for n, line in enumerate(text.splitlines(), 1):
            if (
                path.suffix in (".js", ".mjs", ".cjs")
                and ("${" in line or " + " in line)
                and "http" in line
            ):
                line = re.sub(r"""https?://[^\s"'<>`]+(?=["'`]\s*\+|\$\{)""", "", line)
            for url in re.findall(r"""https?://[^\s"'<>`]+""", line):
                if not url.endswith(
                    (
                        "-",
                        "_",
                        "=",
                        "/sbc/",
                        "/plans/2027/",
                        "/output_cache/",
                        "/dataset/",
                        "/cascade-select/content",
                    )
                ) or path.suffix in (".txt", ".json"):
                    yield url, "", n


def build():
    index = {}

    def add(url, kind, code, label, plan, path, year, origin):
        url = clean(url)
        if not url:
            return
        row = index.setdefault(
            url,
            {
                "url": url,
                "origin": origin,
                "ref": path,
                "topics": set(),
                "states": set(),
                "plans": set(),
                "years": set(),
                "label": "",
            },
        )
        if code and not row.get("shared"):
            row["states"].add(code)
        if plan:
            row["plans"].add(plan)
        if year in (2026, 2027):
            row["years"].add(year)
        if label and not row["label"]:
            row["label"] = label
        if origin == row["origin"] or origin == "Source guide":
            row["topics"].add(kind)

    for record in published():
        add(*record, "Published data")
    computed = subprocess.check_output(
        ["node", "scripts/source_links.mjs"], cwd=ROOT, text=True
    )
    for line in computed.splitlines():
        add(*json.loads(line), "Calculator reference")
    for name, url in sources():
        kind = (
            "Service areas"
            if name.startswith("gra/") or "service-area" in name
            else "Plan benefits"
        )
        if "rate-" in name or "sbepuf" in name or name == "urr.zip":
            kind = "Premiums"
        elif "qrs" in name or "transparency" in name:
            kind = "Quality and claims"
        elif "Gaz" in name:
            kind = "Geography"
        add(
            url,
            kind,
            name[-2:].upper() if name.startswith("gra/") else "",
            "",
            "",
            "scripts/national.py",
            None,
            "Import and review",
        )
    methods = []
    for item in (ROOT / "scripts/source_guide.txt").read_text().splitlines():
        if not item.startswith("# "):
            scope, category, name, url, description = item.split("|")
            if category not in USES or (scope != "US" and scope not in STATES):
                raise ValueError(item)
            add(
                url,
                category,
                scope if scope != "US" else "",
                name,
                "",
                "scripts/source_guide.txt",
                None,
                "Source guide",
            )
            if url in index:
                index[url]["shared"] = scope == "US"
                index[url]["use"] = description
                index[url]["label"] = name
    for path in files():
        rel = str(path.relative_to(ROOT))
        wa = rel.startswith(
            (
                "site/wa",
                "src/benefitpredict/regions/wa",
                "src/benefitpredict/carriers",
                "scripts/wa_",
            )
        )
        kind = topic("carriers" if "/carriers/" in rel else path.stem)
        origin = (
            "Documentation"
            if path.suffix == ".md"
            else "Calculator reference"
            if rel.startswith("site/")
            else "Import and review"
        )
        if path.suffix in (
            ".py",
            ".cjs",
            ".rs",
            ".json",
            ".txt",
            ".csv",
        ) and not rel.startswith("site/"):
            methods.append(rel)
        for url, title, line in code_links(path):
            try:
                url_path = urlsplit(url).path
            except ValueError:
                continue
            if kind == "Methods and checks" or path.stem in (
                "national_progress",
                "national",
                "index",
                "app",
                "us-coverage",
                "us-premium-audit",
                "data-sources",
            ):
                category = topic(title + " " + url_path)
            else:
                category = kind
            add(
                url,
                category,
                "WA" if wa else "",
                title,
                "",
                rel + "#L" + str(line),
                None,
                origin,
            )
    plans = sorted({plan for row in index.values() for plan in row["plans"]})
    ids = {name: i for i, name in enumerate(plans)}
    rows = []
    for row in index.values():
        for field in ("topics", "states", "plans", "years"):
            row[field] = sorted(row[field])
        row["plans"] = [ids[name] for name in row["plans"]]
        rows.append(row)
    return {
        "plans": plans,
        "uses": USES,
        "states": {k: v[0] for k, v in STATES.items()},
        "methods": methods,
        "rows": rows,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUT)
    destination = parser.parse_args().output
    data = build()
    destination.mkdir(exist_ok=True, parents=True)
    print(len(data["rows"]), "references")
    (destination / "directory.json").write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
            '},{"url":', '},\n{"url":'
        )
        + "\n"
    )
    page = OUT / "index.html"
    before, rest = page.read_text().split("<!-- guide -->")
    _, after = rest.split("<!-- /guide -->")
    (destination / 'index.html').write_text(before + "<!-- guide -->\n" + guide() + "\n<!-- /guide -->" + after)
