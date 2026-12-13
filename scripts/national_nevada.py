"""Import the visible Nevada DOI individual on-exchange reports and plan schedules."""

import argparse
import html
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

if __package__:
    from .national_sbc import examples
else:
    from national_sbc import examples

US = Path(__file__).resolve().parents[1] / "site/us"
SOURCE = "https://di.nv.gov/nv/r/doi/insurance-rates/health-insurance-rates"
DETAIL = SOURCE.removesuffix("health-insurance-rates") + "health-rates-details?"
COLUMNS = [
    "Plan Name",
    "Metal Tier",
    "Exchange",
    "HSA",
    "County",
    "Partial",
    "Rate",
    "Med Deductible",
    "Rx Deductible",
]


def rows(cache, age):
    products = defaultdict(list)
    issuer = None
    for row in json.loads((cache / f"age{age}.json").read_bytes()):
        if len(row) == 1:
            assert row[0].startswith("Carrier: ")
            issuer = row[0].removeprefix("Carrier: ").replace("Communmity", "Community")
        elif row != COLUMNS:
            name, metal, on, hsa, county, partial, price, ded, drug, *links = row
            assert issuer and on == "Yes" and not partial and hsa in ("Yes", "No")
            assert len(links) == int(age == 21)
            assert re.fullmatch(r"\$[\d,]+\.\d\d", price)
            key = (issuer, name, metal, hsa, ded, drug, county)
            products[key].append((price, links))
    assert len(products) == 1016
    for key, entries in products.items():
        assert len(entries) == 2 and entries[0][0] == entries[1][0], key
        yield key, entries[0][0], [url for _, links in entries for url in links]


def fetch(path, url):
    if not path.exists():
        path.parent.mkdir(exist_ok=True, parents=True)
        raw = subprocess.check_output(
            ["curl", "-fsS", "-b", "", "--retry", "2", "--max-time", "45", url]
        )
        if path.suffix.lower() == ".pdf" and not raw.startswith(b"%PDF"):
            raise ValueError(path.name)
        path.write_bytes(raw)
    return path


def identify(cache, key, price, url):
    assert url.startswith(DETAIL)
    record = re.search(r"[?&]p3_id=(\d+)&", url)[1]
    s = fetch(cache / "details" / (record + ".html"), url).read_text()
    text = " ".join(html.unescape(re.sub("<[^>]*>", " ", s)).split())
    issuer, name, metal, hsa, ded, drug, county = key
    pid = re.search(r'id="P3_PLAN_ID"[^>]*value="(\d{5}NV\d{7})"', s)[1]
    assert (
        f"{issuer} {name} Plan Year: 2027 Market Segment: Individual"
        in text.replace("Communmity", "Community")
    ), pid
    assert (
        f"Rate Status: Approved County: {county} Health Savings: {hsa} Approved Cost: {price} Age: 21"
        in text
    ), (pid, price)
    assert (
        f"Medical Deductible: {ded} Metal Tier: {metal} Exchange: Yes Drug Deductible: {drug}"
        in text
    )
    links = {"Nevada rate search": SOURCE}
    for file, label in re.findall(
        r'href="https?://di.nv.gov/hd/([A-Za-z0-9.-]+)"[^>]*>([^<]+)</a>', s
    ):
        if (
            file.lower().startswith("sb27-")
            and file.lower() != "sb27-" + pid.lower() + ".pdf"
        ):
            continue
        if file.startswith(("SB27-", "EC27-", "PR27-")):
            links[html.unescape(label)] = "https://di.nv.gov/hd/" + file
    return pid, links


def numbers(text):
    return [int(n.replace(",", "")) for n in re.findall(r"\$([\d,]+)", text)]


def text_pdf(cache, url):
    path = fetch(cache / url.split("/")[-1], url)
    return subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)


def ambetter(cache, p):
    p["type"] = "HMO"
    p["issuer"] = "Ambetter from SilverSummit Healthplan"
    p["links"]["Plan documents"] = (
        "https://www.ambetterhealth.com/en/nv/2027-brochures/"
    )
    for suffix in ["01", "04", "05", "06"] if p["metal"] == "Silver" else ["01"]:
        code = p["id"] + "-" + suffix
        url = "https://api.centene.com/SBC/2027/" + code + ".pdf"
        raw = text_pdf(cache, url)
        text = " ".join(raw.split())
        assert code in text and "01/01/2027" in text and "Plan Type: HMO" in text
        if suffix == "01":
            target = p
            p["links"]["Summary of benefits"] = url
            assert (
                "You can see the specialist you choose" in text
                or "referral before you see" in text
            )
            p["referral"] = (
                "No" if "You can see the specialist you choose" in text else "Yes"
            )
        else:
            target = p.setdefault("variants", {}).setdefault(suffix, {"summary": url})
        ded, family, cap, family_cap = numbers(text[:3300])
        assert family == 2 * ded and family_cap == 2 * cap
        assert suffix != "01" or p["ded"] == [ded], code
        assert f"For network providers: ${cap:,}" in text
        target.update(
            ded=[ded],
            max=[cap],
            family={"ded": [[ded, family]], "max": [[cap, family_cap]]},
        )
        target["examples"] = examples(text)
        page = raw.split("\f")[1]
        left = next(
            l.index("Specialist visit")
            for l in page.splitlines()
            if "Specialist visit" in l
        )
        col = (
            " ".join(
                " ".join(l[left + 25 : left + 56] for l in page.splitlines()).split()
            )
            .split("least)")[-1]
            .strip()
        )
        benefits = {"Eligible preventive care": "No Charge"}
        for label in ("Primary care", "Specialist"):
            match = re.match(
                r"(No charge|\$\d+ Copay / visit)(; deductible does not apply)? ", col
            )
            assert match, (code, col[:120])
            value = match[1].split()[0] if match[1].startswith("$") else "No Charge"
            benefits[label] = value + (
                " after deductible" if ded and not match[2] else ""
            )
            col = col[match.end() :]
        assert col.startswith("No charge")
        # Read the retail rows only when both the tier and deductible terms are explicit.
        rx = " ".join(
            " ".join(l[49:79] for l in raw.split("\f")[2].splitlines()).split()
        )
        for tier, label in [
            ("Tier 1a - Preferred Generic Retail", "Preferred generic drugs"),
            ("Tier 1b - Generic Retail", "Generic drugs"),
        ]:
            match = re.search(
                tier
                + r": (No charge|\$\d+ Copay / prescription); deductible does not apply",
                rx,
            )
            if match:
                benefits[label] = (
                    match[1].split()[0] if match[1].startswith("$") else "No Charge"
                )
        target["benefits"] = benefits
    p.pop("unverifiedCSR", None)


def hpn(cache, p):
    raw = text_pdf(cache, p["links"]["Schedule of Benefits"])
    text = " ".join(raw.split())
    assert p["id"] in text and "27H_IX_HMO_" in text
    p["type"] = "HMO"
    pair = re.search(r"and is (\$[\d,]+) per Member and (\$[\d,]+) per family", text)
    cap, group = numbers(pair[0])
    p["max"] = [cap]
    assert "medical Tier I Copayment/Cost-share will not be more than 50%" in text
    if "Tier I HMO Plan Providers" in text:
        assert "Your CYD is $0 for Tier I HMO Plan Providers" in text
        ded = family = 0
    else:
        ded, family = numbers(
            text.split("Calendar Year Deductible (CYD):")[1].split("Coinsurance:")[0]
        )[:2]
    assert p["ded"][0] == ded and family == 2 * ded and group == 2 * cap
    p["family"] = {
        "ded": [[ded, family]] + [[None, None]] * (len(p["ded"]) - 1),
        "max": [[cap, group]],
    }
    for label, name in [
        ("Primary care", "Primary Care Physician Treatment and Surgical Services"),
        ("Specialist", "Specialist Treatment and Surgical Services"),
        ("Urgent care", "Urgent Care Facility"),
        ("Lab tests", "• Lab"),
        ("X-rays", "• X-Ray"),
    ]:
        m = re.search(
            name
            + r" (?:Yes|No) (?:Member pays (\$[\d,]+) per visit\.|After CYD, Member pays (\d+%) of EME\.)",
            text,
        )
        if m:
            p["benefits"][label] = (
                "50% up to " + m[1] if m[1] else m[2] + " after deductible"
            )


def enrich(cache, p):
    # Several state links point to off-exchange versions (-00) of the same ID.
    # Do not use these to price marketplace visits or offer them as evidence.
    if p["id"].startswith("95865"):
        hpn(cache, p)
    else:
        p["links"].pop("Schedule of Benefits", None)
        if p["id"].startswith("45142"):
            ambetter(cache, p)


def catalog(cache):
    products = {}
    by_county = defaultdict(list)
    for key, price, urls in rows(cache, 21):
        issuer, name, metal, hsa, ded, drug, county = key
        if (issuer, name) not in products:
            a, b = [identify(cache, key, price, url) for url in urls]
            assert a == b, (a, b)
            pid, links = a
            p = {
                "id": pid,
                "issuer": issuer,
                "name": name,
                "metal": metal.removeprefix("Expanded "),
                "type": "Type unverified",
                "network": "",
                "referral": "Check with insurer",
                "links": links,
                "hsa": hsa == "Yes",
                "ehb": 1,
                "ded": [int(ded)] + ([] if drug == "Combined" else [int(drug)]),
                "max": [None],
                "examples": [None] * 3,
                "benefits": {},
            }
            if metal == "Silver":
                p["unverifiedCSR"] = True
            enrich(cache, p)
            products[issuer, name] = (p, key[:-1])
        plan, base = products[issuer, name]
        assert key[:-1] == base
        by_county[county].append((key, plan))
    assert len(products) == len({p["id"] for p, _ in products.values()}) == 110
    return by_county


def publish(cache, out=US / "data/NV27"):
    counties = catalog(cache)
    rates = defaultdict(list)
    expected = {key for listings in counties.values() for key, _ in listings}
    for age in range(14, 65):
        table = {
            key: int(price.translate(str.maketrans("", "", ",$.")))
            for key, price, _ in rows(cache, age)
        }
        assert table.keys() == expected
        for key, value in table.items():
            rates[key].append(value)
    index = json.loads((US / "data/NV.json").read_bytes())
    assert {
        name.removesuffix(" County") for name, _, _ in index.values()
    } == counties.keys()
    out.mkdir(exist_ok=True, parents=True)
    for fips, (name, area, _) in index.items():
        plans = []
        for key, p in counties[name.removesuffix(" County")]:
            band = rates[key]
            assert (
                len(band) == 51
                and band == sorted(band)
                and band[0] > 0
                and abs(band[-1] - 3 * band[7]) <= 5
            )
            plans.append({**p, "rates": {area: band}})
        plans.sort(key=lambda p: p["id"])
        (out / (fips + ".json")).write_text(
            json.dumps({"year": 2027, "plans": plans}, separators=(",", ":")) + "\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    publish(parser.parse_args().cache / "nv")
