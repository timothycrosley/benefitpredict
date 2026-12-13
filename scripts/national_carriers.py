"""2027 county participation guides, independent of historic plan IDs and networks."""

import hashlib
import re
import subprocess

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

KY = "https://khbe.ky.gov/Plans/Pages/New_Plan_Year_Health_Insurance_Companies.aspx"
VA = "https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/carrier-and-area-list-2027.pdf"
VA_DIGEST = "b55bd149f7d433693f03cb10707521d7e96470fc70a02aa80069feda53fa3d85"

# KHBE combined service and Anthem maps. Reviewed both partitions (108/12
# and 72/48). Names use the same normalized spelling as the premium index.
ANTHEM_ONLY = frozenset(
    [
        "bourbon",
        "fleming",
        "graves",
        "grayson",
        "harrison",
        "marion",
        "mason",
        "montgomery",
        "pulaski",
        "robertson",
        "rowan",
        "wayne",
    ]
)
TRANSITION = frozenset(
    [
        "allen",
        "barren",
        "bell",
        "boone",
        "bourbon",
        "bullitt",
        "butler",
        "campbell",
        "carroll",
        "clark",
        "clinton",
        "cumberland",
        "edmonson",
        "fayette",
        "floyd",
        "gallatin",
        "grant",
        "hardin",
        "harlan",
        "hart",
        "henry",
        "jefferson",
        "jessamine",
        "johnson",
        "kenton",
        "knott",
        "knox",
        "larue",
        "leslie",
        "letcher",
        "logan",
        "magoffin",
        "martin",
        "metcalfe",
        "monroe",
        "morgan",
        "nelson",
        "oldham",
        "pendleton",
        "perry",
        "pike",
        "scott",
        "shelby",
        "simpson",
        "spencer",
        "trimble",
        "warren",
        "woodford",
    ]
)


def kentucky(names):
    if (
        len(names) != 120
        or len(ANTHEM_ONLY) != 12
        or len(TRANSITION) != 48
        or not ANTHEM_ONLY | TRANSITION <= names.keys()
    ):
        raise ValueError("Review Kentucky 2027 service areas")
    listings = {}
    for name, fips in names.items():
        networks = "Pathway HMO"
        if name in TRANSITION:
            networks += " and Transition HMO"
        offers = [
            {
                "name": "Anthem Blue Cross and Blue Shield",
                "network": networks,
                "phone": "855-738-6671",
            }
        ]
        if name not in ANTHEM_ONLY:
            offers.append(
                {"name": "Ambetter by WellCare of Kentucky", "phone": "833-705-2175"}
            )
        listings[fips] = offers
    return listings


def virginia(cache, names):
    pdf = fetch(cache / "virginia.pdf", VA)
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != VA_DIGEST:
        raise ValueError(
            "Review revised Virginia intended participation and ZIP restrictions"
        )
    # Extract only the right-hand column, without page headers or footers.
    pages = (
        subprocess.check_output(
            [
                "pdftotext",
                "-x",
                "182",
                "-y",
                "75",
                "-W",
                "565",
                "-H",
                "430",
                "-layout",
                pdf,
                "-",
            ],
            text=True,
        )
        .strip()
        .split("\f")
    )
    a, b, c, d = [re.split(r"\n\s*\n", page.strip()) for page in pages]
    first, group, health = a
    rest, kaiser = b
    more, optimum, oscar = c
    (sentara,) = d
    carriers = {
        "CareFirst BlueChoice": first,
        "Group Hospitalization and Medical Services": group,
        "HealthKeepers": health + " " + rest,
        "Kaiser Foundation Health Plan of the Mid-Atlantic States": kaiser + " " + more,
        "Optimum Choice": optimum,
        "Oscar Health Insurance Company": oscar,
        "Sentara Health Plans": sentara,
    }
    result = {k: [] for k in names.values()}
    for issuer, body in carriers.items():
        for county, zips in virginia_areas(body, names):
            offer = {"name": issuer}
            if zips:
                offer["zips"] = zips
            result[county].append(offer)
    counts = [
        sum(any(o["name"] == name for o in offers) for offers in result.values())
        for name in carriers
    ]
    if (
        len(result) != 133
        or counts != [7, 7, 129, 20, 44, 37, 133]
        or sum("zips" in o for offers in result.values() for o in offers) != 14
    ):
        raise ValueError("Review Virginia county and ZIP counts")
    return result


def virginia_areas(body, names):
    # Correct spelling and stray punctuation in the September 14 filing.
    text = " ".join(body.lower().split())
    for typo, correct in {
        "buchanan, county": "buchanan county",
        "buchanon county": "buchanan county",
        "clark county": "clarke county",
        "southhampton": "southampton",
        "cumberand": "cumberland",
        "fall church": "falls church",
        "nottaway": "nottoway",
        "rappahanock": "rappahannock",
        "colonial , heights": "colonial heights",
    }.items():
        text = text.replace(typo, correct)
    seen = set()
    while text:
        match = re.match(
            r"([a-z. ]+?) (county|city(?! county))\b(?: \(following zip codes only\): ([\d, ]+))?",
            text,
        )
        if not match:
            raise ValueError(text[:80])
        name, kind, restriction = match.groups()
        key = name.replace(" ", "").replace(".", "") + (
            "city" if kind == "city" else ""
        )
        county = names[key]
        if county in seen:
            raise ValueError("Duplicate carrier for " + county)
        seen.add(county)
        zips = sorted(re.findall(r"\d+", restriction or ""))
        if any(len(z) != 5 for z in zips) or len(set(zips)) != len(zips):
            raise ValueError(restriction)
        yield county, zips
        text = text[match.end() :].lstrip(" ,.")
