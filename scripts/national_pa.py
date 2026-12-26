"""Join PA approved exchange county cells to the detailed non-tobacco age tables."""

import argparse
import hashlib
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import defaultdict
from decimal import Decimal
from itertools import pairwise
from pathlib import Path

if __package__:
    from . import (
        national_geisinger,
        national_highmark,
        national_ibx,
        national_jefferson,
        national_upmc,
    )
    from .national_sbc import ambetter, examples, fetch
else:
    import national_geisinger
    import national_highmark
    import national_ibx
    import national_jefferson
    import national_upmc
    from national_sbc import ambetter, examples, fetch

US = Path(__file__).resolve().parents[1] / "site/us"
GEISINGER = "https://www.geisinger.org/-/media/OneGeisinger/Files/PDFs/Geisinger%20Marketplace/2027/3744300%20GHP%20Marketplace%20Individual%20All%20Plans%20OEP%202027%20-%20Web.pdf"
INDEX = "https://www.pa.gov/agencies/insurance/posted-filings-reports-company-orders/posted-product-and-rate-filings/aca-health-rate-filings"
ISSUERS = {
    "ah": "Ambetter Health of Pennsylvania",
    "ahs": "Ambetter Health Solutions of Pennsylvania",
    "caac": "Capital Advantage Assurance Company",
    "ghp": "Geisinger Health Plan",
    "gqo": "Geisinger Quality Options",
    "hbg": "Highmark Benefits Group",
    "highmark": "Highmark Inc.",
    "hpp": "Jefferson Health Plans (HMO)",
    "khpc": "Keystone Health Plan Central",
    "khpe": "Keystone Health Plan East",
    "oscar": "Oscar Health Plan of Pennsylvania",
    "pic": "Jefferson Health Plans (PPO)",
    "qcc": "QCC Insurance Company",
    "upmchn": "UPMC Health Network",
    "upmchp": "UPMC Health Plan",
}
ID = r"\d{5}PA\d{7}"


def words(path, start, end):
    data = subprocess.check_output(
        ["pdftotext", "-f", str(start), "-l", str(end), "-bbox", path, "-"]
    )

    def center(word, axis):
        return (float(word.attrib[axis + "Min"]) + float(word.attrib[axis + "Max"])) / 2

    for pg in ET.fromstring(data).findall(".//{*}page"):
        yield sorted(
            (center(w, "x"), center(w, "y"), w.text) for w in pg.findall("{*}word")
        )


def schedules(text):
    rates = defaultdict(list)
    # In four filings Poppler puts the age on the following line. The rate
    # column always runs from 0–14 through 64+, in exactly 51 ordered rows.
    for pid, area, age, value in re.findall(
        rf"({ID})\s+Rat[i ]ng Area (\d)\s+Tobacco User/Non-Tobacco User[ \t]+(?:(0-14|\d+)(?: and over)?[ \t]+)?([\d,]+\.\d\d)",
        text,
    ):
        band = rates[pid, area]
        if age:
            assert age == ("0-14" if len(band) % 51 == 0 else str(14 + len(band) % 51))
        band.append(int(value.replace(",", "").replace(".", "")))
    return rates


def product(key, row):
    for old, new in [
        ("Si l ver", "Silver"),
        ("Gol d", "Gold"),
        ("Expa nded", "Expanded"),
        ("Si mpl e", "Simple"),
        ("Adva nce", "Advance"),
        ("Ca pi ta l Adva nta ge", "Capital Advantage"),
        ("Conveni ence", "Convenience"),
    ]:
        row = row.replace(old, new)
    if key == "upmchp":
        row = re.sub(r"\b\w*C Advantage", "UPMC Advantage", row)
        row = re.sub(r"Standard Ne\w*", "Standard Network", row)
    match = re.fullmatch(
        rf"({ID}) (.+) (HMO|PPO|EPO|POS) (?:Expanded )?(Bronze|Silver|Gold|Platinum|Catastrophic)",
        row,
    )
    assert match, row
    pid, name, kind, metal = match.groups()
    p = {
        "id": pid,
        "issuer": ISSUERS[key],
        "name": name,
        "metal": metal,
        "type": kind,
        "network": "",
        "referral": "Check with insurer",
        "links": {},
        "ehb": 1,
        "hsa": "HSA" in name or metal in ("Bronze", "Catastrophic"),
        "ded": [None],
        "max": [None],
        "examples": [None] * 3,
        "benefits": {},
    }
    if metal == "Silver":
        p["unverifiedCSR"] = True
    return p


def matrix(path, key, parts, county, prices):
    start = next(i for i, p in enumerate(parts) if "RATES FOR AGE 21" in p.upper())
    end = start + 1
    while end < len(parts) and (
        "RATES FOR AGE 21" in parts[end].upper()
        or "RATING AREA " in parts[end][:200].upper()
    ):
        end += 1
    plans = {}
    seen = set()
    available = set()
    for page, items in enumerate(words(path, start + 1, end), start + 1):
        # Continuation pages can omit the left columns but retain identical
        # row heights. Every visible premium must match that plan's area rate.
        ids = sorted((y, w) for x, y, w in items if re.fullmatch(ID, w))
        if ids:
            positions = ids
            if page == start + 1:
                for yy, pid in ids:
                    row = " ".join(w for x, y, w in items if abs(y - yy) < 0.16)
                    if " On/Off" in row:
                        plans[pid] = product(key, row.split(" On/Off")[0])
        columns = [
            (x, w.lower())
            for x, y, w in items
            if w.lower() in county and y < positions[0][0] - 0.2
        ]
        assert columns
        for x, y, w in items:
            if y < positions[0][0] - 0.2 or x < columns[0][0] - 1:
                continue
            if not re.fullmatch(r"\$[\d,]+\.\d\d|#{3,}", w):
                # The final Perry column uses plain numbers and drops trailing
                # zeroes. Require both the exact header and a matching age rate.
                right, label = max(columns)
                if not (
                    (key, page) in {("highmark", 144), ("upmchn", 70)}
                    and label == "perry"
                    and 0 <= x - right <= 6
                    and re.fullmatch(r"[0-9]{3,4}\.[0-9]{1,2}", w)
                ):
                    continue
            yy, pid = min(positions, key=lambda v: abs(v[0] - y))
            if pid not in plans:
                continue
            _, name = min(columns, key=lambda v: abs(v[0] - x))
            fips, area = county[name]
            assert abs(yy - y) < 0.2 and (pid, fips) not in seen
            seen.add((pid, fips))
            available.add((pid, area))
            band = prices[pid, area]
            assert (
                len(band) == 51
                and sorted(band) == band
                and band[0] > 0
                and abs(band[-1] - 3 * band[7]) <= 4
            )
            # Narrow Capital columns show Excel overflow hashes. They mark
            # populated cells. Prices always come from the full age table.
            if w.startswith("#"):
                assert key == "caac"
            else:
                assert abs(
                    band[7] - int(Decimal(w.removeprefix("$").replace(",", "")) * 100)
                ) <= (2 if key == "oscar" else 0)
            yield plans[pid], fips, area, band, page
    assert set(plans) == {pid for pid, _ in seen}
    assert {(pid, area) for pid, area in prices if pid in plans} == available


def terms(page, plans):
    def height(token):
        return min((x, y) for x, y, w in page if w == token)[1]

    start = height("(On")
    off = height("(Off")
    unit = abs(start - off)
    ids = [
        (x, w[:14])
        for x, y, w in page
        if abs(y - start) < unit * 0.18 and w[:14] in plans
    ]
    centers = [x for x, y, w in page if abs(y - off) < unit * 0.18 and re.match(ID, w)]
    step = min((b - a for a, b in pairwise(centers)), default=1000)
    rows = [height(t) for t in ("Deductible", "OOP", "Copays")]
    for center, pid in ids:
        yield (
            pid,
            tuple(
                " ".join(
                    w
                    for x, y, w in page
                    if abs(x - center) < step * 0.48
                    and abs(y - h) < unit * 0.2
                    and w != "=>"
                )
                for h in rows
            ),
        )


def benefits(key, p, values):
    ded, cap, copay = values

    def amounts(value):
        return [int(n) for n in re.findall(r"\d+", value.replace(",", ""))]

    d, m = amounts(ded), amounts(cap)
    if key in ("upmchn", "upmchp"):
        assert d[1] == 2 * d[0] and m[1] == 2 * m[0]
        p["family"] = {"ded": [d], "max": [m]}
    if key == "qcc" and m[0] > 12000:
        # The amounts are outside the individual range. Leave both unpriced.
        assert p["id"] == "31609PA0160001"
        return
    assert 0 < m[0] <= 12000 and 0 <= d[0] <= m[0]
    p["ded"] = d if key in ("ghp", "gqo", "caac") else d[:1]
    p["max"] = m[:1]
    b = p["benefits"]
    if key in ("highmark", "hbg"):
        match = re.fullmatch(r"(\$[\d.]+)( A/D)? PCP", copay)
        if match:
            b["Primary care"] = match[1] + (" after deductible" if match[2] else "")
    elif key in ("ghp", "gqo"):
        # Geisinger's plan guide, pp. 10–15. The Extra office rate applies
        # at designated locations only. The general PCP entry uses $50.
        page = {
            0: 10,
            500: 10,
            3250: 10,
            250: 11,
            2500: 11,
            4000: 11,
            4900: 13,
            10500: 14,
            8400: 14,
            8000: 14,
            8500: 14,
            12000: 15,
        }[d[0]]
        if "Premier" in p["name"] and d[0] == 3250:
            page = 11
        p["links"]["Geisinger plan guide"] = GEISINGER + "#page=" + str(page)
        p["network"] = "Premier" if "Premier" in p["name"] else "All-Access"
        if copay == "0% After Deductible":
            b["Specialist"] = "No Charge after deductible"
            if p["metal"] != "Catastrophic":
                b["Primary care"] = "No Charge after deductible"
        else:
            assert re.fullmatch(r"\$\d+ / \$\d+", copay)
            b["Primary care"], b["Specialist"] = copay.split(" / ")
        if "Extra HMO" in p["name"]:
            b["Primary care at a Geisinger Extra site"] = "$10"
        if d[0] in (0, 500, 3250, 250, 2500, 4000, 4900):
            b["Emergency room"] = {
                0: "$500",
                500: "$300",
                3250: "$350",
                250: "$350",
                2500: "$300",
                4000: "$300",
                4900: "$300 after deductible",
            }[d[0]]
        national_geisinger.attach(p, page)
    elif key == "caac":
        assert re.fullmatch(r"\$\d+/\$\d+/\$\d+ PCP/SPC/ER", copay)
        b["Primary care"], b["Specialist"], b["Emergency room"] = copay.split()[
            0
        ].split("/")


def oscar(cache, p):
    p["referral"] = "No"
    p["links"]["Plan documents"] = "https://www.hioscar.com/forms/2027/pa"
    for suffix in ["01", "04", "05", "06"] if p["metal"] == "Silver" else ["01"]:
        name = "2027_" + p["id"] + suffix + ".pdf"
        url = "https://d3ul0st9g52g6o.cloudfront.net/2027/PA/sbc/" + name
        path = fetch(cache / name, url)
        raw = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
        text = " ".join(raw.replace("\u200b", "").split())
        assert (
            "PY27 PA SBC " + p["id"] + "-" + suffix in text
            and "You can see the specialist you choose" in text
        )
        if suffix == "01":
            target = p
            p["links"]["Summary of benefits"] = url
        else:
            target = p.setdefault("variants", {}).setdefault(suffix, {"summary": url})
        amounts = [
            int(v.replace(",", ""))
            for v in re.findall(
                r"\$([\d,]+) (?:individual|family)", text[:3100], re.IGNORECASE
            )
        ]
        assert len(amounts) in (4, 6)
        pairs = list(zip(amounts[::2], amounts[1::2], strict=True))
        assert all(a * 2 == b for a, b in pairs)
        target.update(
            ded=amounts[:-2:2],
            max=amounts[-2:-1],
            family={"ded": pairs[:-1], "max": pairs[-1:]},
            examples=examples(text),
        )
        # Page two, in-network column only. Preserve both generic tiers.
        col = subprocess.check_output(
            [
                "pdftotext",
                "-layout",
                "-x",
                "240",
                "-y",
                "114",
                "-W",
                "171",
                "-H",
                "430",
                "-f",
                "2",
                "-l",
                "3",
                path,
                "-",
            ],
            text=True,
        )
        col = (
            " ".join(col.replace("\u200b", "").split())
            .replace("copayment/ ", "copayment/")
            .replace("prescription deductible", "deductible")
        )
        values = [
            free.replace("charge", "Charge")
            if free
            else term.split()[0] + ("" if waived else " after deductible")
            for term, waived, free in re.findall(
                r"(\$[\d,]+ copayment/\w+|\d+% coinsurance)( not)? subject to deductible|(No charge)",
                col,
            )
        ]
        if "(x-ray/lab work)" in col:
            values.insert(4, values[3])
        assert (
            len(values) >= 9 and values[2] == "No Charge" and "(retail, Tier 1B)" in col
        ), (name, values, col[:400])
        labels = [
            "Primary care",
            "Specialist",
            "Eligible preventive care",
            "X-rays",
            "Lab tests",
            "Imaging",
            "Preferred generic drugs",
            "Generic drugs",
            "Preferred brand drugs",
        ]
        target["benefits"] = dict(zip(labels, values[:9], strict=True))
    p.pop("unverifiedCSR", None)


def publish(cache, out=US / "data/PA27"):
    # The emergency and Extra site copays are manually checked against
    # pages 10–15. Re-review them if the carrier revises the guide.
    national_upmc.verify(cache)
    highmark = national_highmark.catalogs(cache)
    jefferson = national_jefferson.schedules()
    ibx = national_ibx.guide(cache)
    remaining_ibx = set(national_ibx.BASE)
    guide = fetch(cache / "geisinger.pdf", GEISINGER)
    if (
        hashlib.sha256(guide.read_bytes()).hexdigest()
        != "95bdbaca69c916e885311350538b872d1320ae9c3bee6a6611e66d41ebfa5701"
    ):
        raise ValueError("Review revised Geisinger plan guide before publishing")
    index = fetch(cache / "index.html", INDEX).read_text()
    links = {
        k: "https://www.pa.gov" + url
        for url, k in re.findall(
            r'href="(/content/[^"]+/plan-year-2027/individual-market/([a-z]+)-rate-change-decision-indv-mkt.pdf)"',
            index,
        )
    }
    assert links.keys() == ISSUERS.keys()
    counties = json.loads((US / "data/PA.json").read_bytes())
    county = {
        n.removesuffix(" County").lower(): (f, a) for f, (n, a, _) in counties.items()
    }
    data = defaultdict(list)
    for key, url in sorted(links.items()):
        path = fetch(cache / (key + ".pdf"), url)
        raw = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
        parts = raw.split("\f")
        rows = list(matrix(path, key, parts, county, schedules(raw)))
        if not rows:
            assert key in ("ahs", "khpc")
            continue
        plans = {p["id"]: p for p, *_ in rows}
        pages = [i + 1 for i, part in enumerate(parts) if "OOP Maximum" in part]
        checks = {}
        for page, items in enumerate(words(path, pages[0], pages[-1]), pages[0]):
            for pid, values in terms(items, plans):
                assert checks.setdefault(pid, values) == values
                p = plans[pid]
                benefits(key, p, values)
                p["links"].setdefault("Filed benefits", url + "#page=" + str(page))
        assert plans.keys() - checks.keys() <= {"16481PA0120038", "98517PA0010058"}
        for p in plans.values():
            if key == "ah":
                # The filing exhibit quotes the 73% Silver variant. Link the
                # actual selected summary instead of showing conflicting limits.
                exhibit = p["ded"], p["max"]
                ambetter(cache, p)
                reported = p["variants"]["04"] if p["metal"] == "Silver" else p
                assert exhibit == (reported["ded"], reported["max"])
                del p["links"]["Filed benefits"]
            elif key in ("pic", "hpp"):
                national_jefferson.attach(cache / "jefferson", p, jefferson)
            elif key in ("qcc", "khpe"):
                remaining_ibx.remove(p["id"])
                national_ibx.attach(p, ibx)
            elif key in ("upmchn", "upmchp"):
                national_upmc.attach(p)
            elif key == "oscar":
                oscar(cache, p)
                p["links"].pop("Filed benefits", None)
        for p, fips, area, band, page in rows:
            if key in ("highmark", "hbg"):
                p = dict(p)
                national_highmark.attach(p, counties[fips][0], highmark)
            data[fips].append(
                {
                    **p,
                    "links": {**p["links"], "County rates": url + "#page=" + str(page)},
                    "rates": {area: band},
                }
            )
    if jefferson:
        raise ValueError(jefferson.keys())
    if remaining_ibx:
        raise ValueError(remaining_ibx)
    assert data.keys() == counties.keys()
    assert sum(map(len, data.values())) == 3878
    assert len({p["id"] for rows in data.values() for p in rows}) == 326
    out.mkdir(exist_ok=True, parents=True)
    for fips, rows in data.items():
        rows.sort(key=lambda p: p["id"])
        (out / (fips + ".json")).write_text(
            json.dumps({"year": 2027, "plans": rows}, separators=(",", ":")) + "\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    publish(parser.parse_args().cache / "pa")
