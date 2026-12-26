"""Write stable static county routes. Every calculator uses the shared app entry point."""
import hashlib
import json
from pathlib import Path

from benefitpredict.regions.wa.state_filings import COUNTIES

if __package__:
    from .national_home import washington
else:
    from national_home import washington

ROOT = Path("site/wa")


def slug(name):
    return name.lower().replace(" ", "-")


def page(county=""):
    if not county:
        return quote_page()
    html = (ROOT / "king/index.html").read_text()
    html = html.replace("King County", county + " County").replace('/wa/king/"', f'/wa/{slug(county)}/"')
    html = html.replace('<body id="home">', f'<body id="home" data-county="{county}">')
    html = html.replace('placeholder="98101"', 'placeholder="ZIP code"')
    html = html.replace("BenefitPredict: estimate your medical bill before you get care", f"{county} County health plans and care costs · BenefitPredict")
    for asset in ("mark.svg", "styles.css", "family.css", "app.js"):
        html = html.replace(f'"./{asset}', f'"../king/{asset}')
    return html.replace('<div id="choose-picker"></div>', '<div id="choose-picker"></div>\n            <p class="small"><a href="./quotes.html">Compare plans using your own price quotes →</a></p>')


def quote_page(county=""):
    label = f"{county} County" if county else "Washington"
    path = slug(county) + "/" if county else ""
    prefix = "../" if county else "./"
    title = f"2027 health plans in {label}"
    if county:
        title = f"Compare quotes in {label}"
    content = '<p id="loading" role="status">Loading plan comparisons…</p>' if county else (
        '<p>Choose your home county to compare Marketplace plans, explore Apple Health, or estimate care costs with Original Medicare, workplace coverage or self-pay. '
        'Explore local clinic prices, maps and provider directories.</p>' + washington() +
        '<nav class="directory" data-wa-counties aria-label="Washington counties">' +
        "".join(f'<a href="./{slug(c)}/">{c} <span aria-hidden="true">→</span></a>' for c in sorted(COUNTIES)) +
        '</nav><p>On Apple Health (Medicaid)? <a href="./apple-health/">Compare Apple Health plans’ extra benefits '
        'and prior authorization rules →</a></p>'
        '<p>Want to ask an AI assistant? <a href="./ai/">Connect Claude, ChatGPT, or a private local LLM '
        'to Washington plan and care cost data (MCP) →</a></p>')
    directory_css = '' if county else '\n  <link rel="stylesheet" href="../counties.css">\n  <link rel="stylesheet" href="./directory.css">'
    module = '  <script type="module" src="../county.js"></script>' if county else (
        '  <script type="module" src="./directory.js?v=' +
        hashlib.sha256((ROOT / "directory.js").read_bytes()).hexdigest()[:10] + '"></script>'
    )
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{title} · BenefitPredict</title>
  <link rel="canonical" href="https://benefitpredict.org/wa/{path}">
  <link rel="icon" href="{prefix}king/mark.svg">
  <link rel="stylesheet" href="{prefix}king/styles.css">
  <link rel="stylesheet" href="{prefix}county.css{"" if county else "?v=d7861b873e"}">{directory_css}
</head>
<body class="state" data-county="{county}">
  <header class="top"><div class="wrap">
    <p class="brand"><a href="{'../../' if county else '../'}"><img src="{prefix}king/mark.svg" alt="" width="34" height="34">BenefitPredict</a></p>
    {'<a href="./">Back to calculator</a>' if county else '<a href="../us/workplace/?state=WA">Workplace rates</a> <a href="./king/">King County</a> <a href="../">Other states →</a>'}
  </div></header>
  <div class="banner"><div class="wrap">
    <div class="eyebrow">Washington · Individual and family plans</div>
    <h1>{title}</h1>
    <div id="dates"></div>
  </div></div>
  <main class="wrap" id="market">{content}</main>
  <footer class="wrap foot">Estimates only. Verify your plan, network and savings with
    <a href="https://www.wahealthplanfinder.org/">Washington Healthplanfinder</a>.
    <a href="{prefix}king/terms.html">Terms</a> · <a href="https://github.com/timothycrosley/benefitpredict">Open source</a>
    <p class="project-credit">Made in Seattle by <a href="https://timothycrosley.com">Timothy Crosley</a>. <a href="https://github.com/timothycrosley/benefitpredict/fork">Fork the project</a>.</p>
  </footer>
{module}
</body>
</html>
'''


def household_manifest(county, *, app_only=False):
    # These URLs resolve relative to each county, even when installed from a shared link.
    return json.dumps({
        "name": "BenefitPredict",
        "short_name": "BenefitPredict",
        "id": "./?care=import" if app_only else "./",
        "scope": "./",
        "start_url": "./?care=import" if app_only else "./?care",
        "display": "standalone",
        "theme_color": "#09504c",
        "background_color": "#f5f8f6",
        "icons": [
            {"src": f"/offline/icon-{size}.png", "sizes": f"{size}x{size}", "type": "image/png"}
            for size in (192, 512)
        ],
    }, indent=2, ensure_ascii=False) + "\n"


def install_pages():
    for name in COUNTIES:
        folder = ROOT / slug(name)
        folder.mkdir(exist_ok=True)
        (folder / "household.webmanifest").write_text(household_manifest(name))
        (folder / "app-only.webmanifest").write_text(household_manifest(name, app_only=True))
        if name != "King":
            for filename in ("install.html", "setup.html"):
                template = (ROOT / "king" / filename).read_text()
                (folder / filename).write_text(template.replace("King County", f"{name} County"))


def generate():
    (ROOT / "index.html").write_text(page())
    install_pages()
    for name in sorted(COUNTIES.keys() - {"King"}):
        directory = ROOT / slug(name)
        directory.mkdir(exist_ok=True)
        (directory / "index.html").write_text(page(name))
        (directory / "quotes.html").write_text(quote_page(name))
        terms = (ROOT / "king/terms.html").read_text().replace("/wa/king/", f"/wa/{slug(name)}/")
        (directory / "terms.html").write_text(terms.replace('href="./mark', 'href="../king/mark').replace('href="./styles', 'href="../king/styles'))


if __name__ == "__main__":
    generate()
