"""Join 2027 Highmark regional benefit tables to Pennsylvania's approved plan IDs."""

import hashlib
import re

import pdfplumber

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

BASE = "https://www.highmark.com/content/dam/digital-marketing/en/highmark/highmarkdotcom/plans/individuals-and-families/2027-pdfs/"
BOOKS = {
    "wpa": (
        "c862b79269ba805b3f73f16b31b2bb882a8d1a0c7fe17af355c8417297a36e8d",
        [31, 37, 43],
    ),
    "cpa": (
        "f499f9287e7553a8e211722d971209a20d855971f0f990b10b273c694a5b3d0d",
        [30, 36],
    ),
    "sepa": ("2125a45c4ca14b71d66acee12513b86cb22c058fbb18f0363ab8ec2d51d83eab", [29]),
    "nepa": ("a0630c128a895640d67261c1b0460321d99cf310cd84da28592e4e598bb64336", [28]),
}
SERVICES = [
    "Primary care",
    "Specialist",
    "Outpatient mental health",
    "Rehabilitative PT and OT",
    "Lab tests",
    "X-rays",
    "Urgent care",
    "Emergency room",
    "Inpatient hospital stay",
]


def catalogs(cache):
    result = {}
    for region, (digest, starts) in BOOKS.items():
        url = BASE + region + "-2027-aca-product-brochure.pdf"
        path = fetch(cache / (region + ".pdf"), url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review updated Highmark catalog " + url)
        with pdfplumber.open(path) as doc:
            for start in starts:
                pages = []
                for n in range(start, start + 5):
                    table = max(doc.pages[n - 1].extract_tables(), key=len)
                    rows = [[" ".join(c.split()) for c in row if c] for row in table][
                        -14:
                    ]
                    if rows[3][0] != "Primary Care Visit" or not rows[12][0].startswith(
                        "Pharmacy Summary"
                    ):
                        raise ValueError((region, n))
                    pages.append(
                        (url + "#page=" + str(n), list(zip(*rows, strict=True))[1:])
                    )
                result[start] = pages
    return result


def group(pid, county):
    # Centre has both western and central products. Use the service area from
    # the filing before choosing the local section of the carrier catalog.
    key = int(pid[7:10])
    if pid.startswith("79962PA"):
        return 28 if key <= 32 else 29
    if key in (94, 95, 96, 112, 145, 148, 149, 150, 151):
        return (
            36
            if county
            in [
                "Centre",
                "Columbia",
                "Fulton",
                "Juniata",
                "Mifflin",
                "Montour",
                "Northumberland",
                "Snyder",
                "Union",
            ]
            else 30
        )
    if county in [
        "Allegheny",
        "Beaver",
        "Butler",
        "Erie",
        "Washington",
        "Westmoreland",
    ]:
        return 31
    if county in ["Armstrong", "Cambria", "Clarion", "Crawford", "Forest", "Warren"]:
        return 37
    return 43


def charge(value):
    value = (
        value.replace(" copay", "")
        .replace(" not subject to deductible", "")
        .replace(",", "")
        .strip()
    )
    if not re.fullmatch(r"(\$\d+|\d+%)( after deductible)?", value):
        raise ValueError(value)
    return value.replace("$0", "No Charge")


def pharmacy(raw):
    raw = raw.replace("ded.", "deductible")
    if raw == "$0 after deductible":
        values = [raw] * 4
    elif raw.startswith("Tier 1:"):
        first, other = raw.split("All other tiers: ")
        values = [first.removeprefix("Tier 1: ").strip().rstrip("/")] + [other] * 3
    else:
        values = raw.split("/")
    if len(values) != 4:
        raise ValueError(raw)
    return {f"Tier {i} drugs": charge(v) for i, v in enumerate(values, 1)}


def limits(cell):
    a, b = re.fullmatch(
        r"Individual: \$(\d+) Family: \$(\d+)", cell.replace(",", "")
    ).groups()
    return int(a), int(b)


def design(column):
    _, ded, maximum, *rules, rx, _ = column
    d, df = limits(ded)
    m, mf = limits(maximum)
    b = {}
    result = {
        "ded": [d],
        "max": [m],
        "family": {"ded": [[df if d == 1800 else d, df]], "max": [[m, mf]]},
        "benefits": b,
    }
    for service, value in zip(SERVICES, rules, strict=True):
        value = value.replace("ded.", "deductible")
        if value.startswith("En: "):
            value, standard = value[4:].split(" St: ")
            result.setdefault("standardTier", {})[service] = charge(standard)
        if value.startswith("Virtual: $0 copay In Office: "):
            result.setdefault("virtualCare", {})[service] = "Highmark Virtual Choice"
            value = value.split("In Office: ")[1]
        if value.startswith("First 3 visits free, then "):
            result["freeVisits"] = {service: 3}
            value = value.split("then ")[1]
        b[service] = charge(value)
    b.update(pharmacy(rx))
    b["Outpatient substance use treatment"] = b["Outpatient mental health"]
    if "standardTier" in result:
        result["standardTier"]["Outpatient substance use treatment"] = result[
            "standardTier"
        ]["Outpatient mental health"]
    result["limits"] = {
        "Rehabilitative PT and OT": {
            "quantity": 30,
            "unit": "Visit(s) per Benefit Period",
        }
    }
    return result


def attach(p, county, books):
    pages = books[group(p["id"], county.removesuffix(" County"))]
    name = (
        p["name"]
        .split(" +")[0]
        .replace("my Priority Blue Major", "my Priority Blue Flex Major")
    )
    choices = [
        (url, col)
        for url, columns in pages[:3]
        for col in columns
        if name in col[0].replace("HSA1", "HSA")
    ]
    if len(choices) != 1:
        raise ValueError((p["id"], name, county, len(choices)))
    url, col = choices[0]
    values = design(col)
    if p["ded"] != values["ded"] or p["max"] != values["max"]:
        raise ValueError((name, p["id"], values["max"], p["max"]))
    if " + Adult" in p["name"] and col[-1] != "Yes":
        raise ValueError(p["id"])
    p.update(values)
    p["links"] = {
        **p["links"],
        "Highmark plan guide": url,
        "Drug list": "https://www.highmark.com/member/blueshield/medical-drug-formulary",
    }
    if p["metal"] != "Silver":
        return
    # Silver 0 without Choice is direct-only. The non-Choice on-exchange
    # design is Silver 6000, with Extra Savings names based on the new deductible.
    choice = " Choice " in name
    variants = [(3, 1), (4, 0), (4, 2)] if choice else [(3, 0), (3, 2), (4, 1)]
    for suffix, (page, index) in zip(("06", "05", "04"), variants, strict=True):
        url, columns = pages[page]
        column = columns[index]
        variant = name.replace(
            "Silver 6000", "Silver 3000" if suffix == "04" else "Silver 0"
        ).replace("Silver ", "Extra Savings Silver ")
        if variant not in column[0]:
            raise ValueError((variant, column[0]))
        p.setdefault("variants", {})[suffix] = {"summary": url, **design(column)}
    p.pop("unverifiedCSR", None)
