"""Write stable static county routes. Keep King’s full calculator and home redirect intact."""
from pathlib import Path

from benefitpredict.regions.wa.state_filings import COUNTIES

ROOT = Path("site/wa")


def slug(name):
    return name.lower().replace(" ", "-")


def page(county=""):
    label = f"{county} County" if county else "Washington"
    path = slug(county) + "/" if county else ""
    prefix = "../" if county else "./"
    title = f"2027 health plans in {label}"
    content = '<p id="loading" role="status">Loading plan comparisons…</p>' if county else (
        '<p>Choose your home county to compare 2027 marketplace premiums and benefits. '
        'King County also includes clinic prices, maps and provider searches.</p>'
        '<nav class="directory" aria-label="Washington counties">' +
        "".join(f'<a href="./{slug(c)}/">{c} <span aria-hidden="true">→</span></a>' for c in sorted(COUNTIES)) +
        '</nav>')
    module = '  <script type="module" src="../county.js"></script>' if county else ""
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{title} · BenefitPredict</title>
  <link rel="canonical" href="https://benefitpredict.org/wa/{path}">
  <link rel="icon" href="{prefix}king/mark.svg">
  <link rel="stylesheet" href="{prefix}king/styles.css">
  <link rel="stylesheet" href="{prefix}county.css">
</head>
<body class="state" data-county="{county}">
  <header class="top"><div class="wrap">
    <p class="brand"><a href="{prefix}"><img src="{prefix}king/mark.svg" alt="" width="34" height="34">BenefitPredict</a></p>
    <a href="{prefix}">All counties</a>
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
  </footer>
{module}
</body>
</html>
'''


def generate():
    (ROOT / "index.html").write_text(page())
    for name in sorted(COUNTIES.keys() - {"King"}):
        directory = ROOT / slug(name)
        directory.mkdir(exist_ok=True)
        (directory / "index.html").write_text(page(name))


if __name__ == "__main__":
    generate()
