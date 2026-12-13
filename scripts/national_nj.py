"""Join NJ marketplace premiums to issuer service areas and reviewed benefit documents."""

import argparse
import csv
import hashlib
import json
import re
import subprocess
from pathlib import Path

if __package__:
    from .national_sbc import examples
else:
    from national_sbc import examples

REVIEW = json.loads(Path(__file__).with_name("national_nj_review.json").read_bytes())
SOURCE = "https://www.nj.gov/dobi/division_insurance/ihcseh/ihcrates2027.pdf"
ROOT = Path(__file__).resolve().parents[1] / "site/us/data"


def build(path):
    text = subprocess.run(
        ["pdftotext", "-layout", str(path), "-"],
        capture_output=True,
        check=True,
        encoding="utf8",
    ).stdout
    assert "2027 New Jersey Individual Health Benefits Plans and Rates" in text
    plans = []
    factors = {}
    for line in text.splitlines():
        age = re.match(
            r"\s*(\d+|0-14)\s+(\d\.\d{3})(?:\s+(\d+)[+]?\s+(\d\.\d{3}))?", line
        )
        if age:
            a, v, b, w = age.groups()
            if a.isdigit() or a == "0-14":
                factors[14 if a == "0-14" else int(a)] = round(float(v) * 1000)
            if b:
                factors[int(b)] = round(float(w) * 1000)
        if not re.search(r"\sC\s+M(?:\s|$)", line) or re.search(
            r"off.exchange", line, re.IGNORECASE
        ):
            continue
        row = re.fullmatch(
            r"\s*(Gold|Silver|Bronze|Catastrophic)\s+(.+?)\s+EPO\s+\$([\d,]+\.\d\d)\s+(.+?)(?:\s{2,}(7))?(?:\s{2,}(8))?\s+C\s+M(?:\s+.*)?",
            line,
        )
        if not row:
            raise ValueError(line)
        metal, company, base, name, hsa, limited = row.groups()
        plans.append(
            [
                company.split()[0],
                metal,
                name,
                round(float(base.replace(",", "")) * 100),
                bool(hsa),
                bool(limited),
            ]
        )
    assert len(plans) == 40 and sum(p[-1] for p in plans) == 15
    return {
        "source": SOURCE,
        "plans": plans,
        "factors": [factors[i] for i in range(14, 65)],
    }


AH = "https://www.amerihealth.com/pdfs/explore-plans/individuals/2027-individual-health-plans-brochure.pdf"
AMB = "https://www.ambetterhealth.com/en/nj/health-plans/coverage-map/"
GRID = "https://www.ambetterhealth.com/content/dam/centene/Centene%20Corporate/web-files/Grid/2027-AMB-Grid-Brochure-V3.csv"
OSCAR = "https://www.hioscar.com/forms/2027/nj"


def fetch(folder, name, url):
    path = folder / name
    if not path.exists():
        data = subprocess.check_output(
            [
                "curl",
                "-fsSL",
                "--proto",
                "=https",
                "--max-time",
                "75",
                "--max-filesize",
                "15000000",
                url,
            ]
        )
        if name.endswith(".pdf") and not data.startswith(b"%PDF"):
            raise ValueError(url)
        path.write_bytes(data)
    # Column positions and manually transcribed benefits depend on the reviewed edition.
    if (
        name.endswith(".pdf")
        and name != "nj27.pdf"
        and hashlib.sha256(path.read_bytes()).hexdigest() != REVIEW.get(name)
    ):
        raise ValueError(
            f"Review changed New Jersey benefit document before publishing: {name}"
        )
    return path


def plan_links(cache):
    links = {}
    for row in csv.DictReader(
        fetch(cache, "grid.csv", GRID).read_text(encoding="utf-8-sig").splitlines()
    ):
        pid = row["HiosID"]
        if row["State"] == "NJ" and pid[-2:] in ("01", "04", "05", "06"):
            name = row["PlanMktgName1"].replace("$", "")
            links.setdefault(name, {})[pid[-2:]] = (
                pid[:14],
                "https://api.centene.com/SBC/2027/" + pid + ".pdf",
            )
    page = fetch(cache, "oscar", OSCAR).read_text()
    sbcs = {}
    for block in page.split("<h3")[1:]:
        for url, pid, suffix in re.findall(
            r'href="(https://d3ul0st9g52g6o.cloudfront.net/2027/NJ/sbc/2027_(23818NJ\d{7})(0[1456]).pdf)"',
            block,
        ):
            sbcs.setdefault(pid, {})[suffix] = (pid, url)
            if suffix == "01":
                name = block.split("</h3>")[0].split(">")[-1]
                links[name] = sbcs[pid]
    assert len(links) == 14 and sum(map(len, links.values())) == 41
    return links


def thresholds(target, deds, cap):
    assert all(b == 2 * a for a, b in deds + [cap])
    target.update(
        ded=[v for v, _ in deds], max=[cap[0]], family={"ded": deds, "max": [cap]}
    )


def summary(cache, p, suffix, url):
    amb = p["issuer"] == "Ambetter from WellCare"
    path = fetch(cache, url.split("/")[-1], url)
    raw = subprocess.check_output(
        ["pdftotext", "-layout", path, "-"], text=True
    ).replace("\u200b", "")
    text = " ".join(raw.split())
    assert (
        "01/01/2027" in text
        and p["id"] + "-" + suffix in text
        and "Plan Type: EPO" in text
    )
    assert "You can see the specialist you choose" in text
    p["referral"] = "No"
    if suffix == "01":
        target = p
        p["links"]["Summary of benefits"] = url
    else:
        target = p.setdefault("variants", {}).setdefault(suffix, {"summary": url})
    first = text[:3300]
    if amb:
        amounts = re.findall(r"\$([\d,]+) (?:individual|family)", first, re.IGNORECASE)
        cap = re.search(r"For network providers: \$([\d,]+)", first)[1]
        amounts.insert(-1, cap)
    else:
        amounts = re.findall(r"\$([\d,]+) (?:individual|family)", first, re.IGNORECASE)
    assert len(amounts) in (4, 6), (path, amounts)
    numbers = [int(v.replace(",", "")) for v in amounts]
    assert (
        not numbers[0] or "own individual deductible" in first
    ) and "own out-of-pocket" in first
    thresholds(
        target,
        [numbers[i : i + 2] for i in range(0, len(numbers) - 2, 2)],
        numbers[-2:],
    )
    target["examples"] = examples(text)
    target["benefits"] = ambetter(raw, target, p["id"]) if amb else oscar(path)


def ambetter(raw, target, pid):
    # The NJ comparison grid has a consistent row order, with the in-network
    # column shifted slightly by page. Count only that column's cost tokens.
    col = " ".join(
        " ".join(
            l[55:86].strip()
            for l in page.splitlines()
            if not any(w in l for w in ("least", "Network Provider", "What You"))
        )
        for page in raw.split("\f")[1:4]
    )
    terms = re.findall(
        r"(\$\d+) Copay|(\d+)% Coinsurance|(No charge)", " ".join(col.split())
    )
    vals = [
        money or (percent + "%" if percent else "No Charge")
        for money, percent, _ in terms
    ]
    assert len(vals) >= 18 and vals[2] == "No Charge" and vals[7] == vals[8]
    secure = pid.endswith("0003")

    def cost(i):
        value = vals[i]
        return value + (
            " after deductible"
            if target["ded"][0] and (secure or value.endswith("%")) and i != 2
            else ""
        )

    b = {
        name: cost(i)
        for i, name in enumerate(
            [
                "Primary care",
                "Specialist",
                "Eligible preventive care",
                "Lab tests",
                "X-rays",
                "Hospital outpatient diagnostics",
                "Imaging",
            ]
        )
    }
    for i, name in enumerate(
        [
            "Outpatient facility fee",
            "Outpatient surgery professional fee",
            "Emergency room",
            "Emergency ambulance",
            "Urgent care",
            "Inpatient hospital stay",
            "Inpatient physician and surgery fees",
        ],
        11,
    ):
        b[name] = cost(i)
    # The professional-fee line can cross a page break and shift left.
    hospital = re.findall(r"Physician/surgeon fees\s+(\d+)% Coinsurance", raw)
    assert hospital and cost(16).startswith(hospital[-1] + "%")
    b["Inpatient physician and surgery fees"] = cost(16)
    # Secure Silver's cap applies even before the deductible. Keep that
    # distinct from copays with a cap only after meeting the deductible.
    if secure:
        assert "$150" in raw
        b["Generic drugs"] = vals[7] + " after deductible with $150 total cap"
    else:
        b["Generic drugs"] = vals[7]
    return b


def oscar(path):
    # Extract the in-network column only. The Silver Classic Saver Plus
    # standard PDF has a narrower column than its reduced-cost variants.
    narrow = path.name.endswith("000801.pdf")
    raw = subprocess.check_output(
        [
            "pdftotext",
            "-layout",
            "-r",
            "72",
            "-x",
            "240",
            "-y",
            "114",
            "-W",
            "145" if narrow else "170",
            "-H",
            "430",
            "-f",
            "2",
            "-l",
            "5",
            path,
            "-",
        ],
        text=True,
    )
    col = (
        " ".join(raw.replace("\u200b", "").split())
        .replace("copayment/ ", "copayment/")
        .replace("prescription deductible", "deductible")
    )
    matches = re.findall(
        r"(\$\d+ copayment/(?:visit|prescription)|\d+% coinsurance)( not)? subject to deductible|(No charge)",
        col,
    )
    vals = [
        free.replace("charge", "Charge")
        if free
        else rule.split()[0] + ("" if waive else " after deductible")
        for rule, waive, free in matches
    ]
    assert len(vals) >= 15 and vals[2] == "No Charge", (path, vals)
    if "(x-ray/lab work)" in col:
        vals.insert(4, vals[3])
    assert "(x-ray" in col
    labels = [
        "Primary care",
        "Specialist",
        "Eligible preventive care",
        "X-rays",
        "Lab tests",
        "Imaging",
        "Generic drugs",
        "Preferred brand drugs",
        "Non-preferred brand drugs",
        "Specialty drugs",
        "Outpatient facility fee",
        "Outpatient surgery professional fee",
        "Emergency room",
        "Emergency ambulance",
        "Urgent care",
    ]
    benefits = dict(zip(labels, vals[:15], strict=True))
    # Per-prescription limits shown on the retail rows.
    if path.name.endswith("000101.pdf"):
        for tier in labels[8:10]:
            benefits[tier] = benefits[tier].replace("%", "% up to $250")
    elif path.name[-9:-6] in ("003", "007"):
        for tier in labels[7:10]:
            benefits[tier] = benefits[tier].replace("%", "% up to $150")
    return benefits


# 2027 AmeriHealth brochure, printed pp.14-21, in-network tier 1. The
# Local Value and Regional Preferred HSA $50/$75 plans share a column.
# Keyed by the distinct published base rate. A trailing d means after deductible.
AH_ROWS = {
    41776: (16, 6000, 8700, "25d 50d 30%d 30%d 50%d 50%d 50d 50d 35d 50%d"),
    44807: (16, 6000, 8700, "50d 75d 30%d 50%d 50%d 50%d 75d 75d 35d 50%d"),
    48096: (17, 6000, 8700, "50%d 50%d 50%d 50%d 50%d 50%d 50%d 50%d 50%d 50%d"),
    52994: (17, 3000, 12000, "50d 75d 50%d 50%d 50%d 50%d 75d 75d 35d 25"),
    50697: (19, 2500, 8600, "40%d 40%d 40%d 40%d 50%d 50%d 40% 40%d 40%d 20"),
    51733: (19, 2500, 12000, "25 60 20%d 20%d 50%d 0 60 60 35 25"),
    54998: (20, 2400, 8700, "50d 75d 20%d 20%d 50%d 0d 75d 75d 35d 10d"),
    57181: (20, 2500, 8400, "50 75 20% 20%d 50%d 0d 75 75 35 20"),
    64939: (22, 2500, 8700, "50d 75d 85d 100d 30%d 0d 75d 75d 35d 20d"),
    110777: (22, 2500, 8700, "50d 75d 85d 100d 30%d 0d 75d 75d 35d 20d"),
    129118: (23, 1700, 7650, "30 50 75 100d 20%d 0 50 50 35 10"),
}


def amerihealth(p, base, pages):
    page, ded, cap, terms = AH_ROWS[base]
    for value in [ded, cap]:
        assert f"${value:,}/${value * 2:,}" in pages[page - 1]
    thresholds(p, [[ded, ded * 2]], [cap, cap * 2])
    if base in (54998, 64939, 110777):
        p["family"]["ded"][0][0] = 2 * ded
    if base == 51733:
        p["ded"].append(250)
        p["family"]["ded"].append([250, None])
    names = [
        "Primary care",
        "Specialist",
        "Urgent care",
        "Emergency room",
        "Imaging",
        "Lab tests",
        "Outpatient mental health",
        "Rehabilitative PT and OT",
        "Chiropractic care",
        "Generic drugs",
    ]
    for key, v in zip(names, terms.split(), strict=True):
        val = v.removesuffix("d")
        price = val if val.endswith("%") else ("No Charge" if val == "0" else "$" + val)
        p["benefits"][key] = price + (" after deductible" if v.endswith("d") else "")
    p["benefits"]["X-rays"] = p["benefits"]["Imaging"]
    p["benefits"]["Medical equipment"] = "50% after deductible"
    p["limits"] = {
        "Chiropractic care": {"quantity": 30, "unit": "Visit(s) per Benefit Period"}
    }
    p["network"] = (
        "Regional Preferred" if "Regional Preferred" in p["name"] else "Local Value"
    )
    p["links"]["AmeriHealth benefits"] = AH + "#page=" + str(page)


def publish(cache, out=ROOT / "NJ27"):
    cache.mkdir(parents=True, exist_ok=True)
    data = build(fetch(cache, "nj27.pdf", SOURCE))
    assert len(data["factors"]) == 51 and data["factors"][0] == 765
    counties = json.loads((ROOT / "NJ.json").read_bytes())
    all_names = {row[0].removesuffix(" County") for row in counties.values()}
    assert len(all_names) == 21
    pages = subprocess.check_output(
        ["pdftotext", "-layout", fetch(cache, "ah.pdf", AH), "-"], text=True
    ).split("\f")
    notes = " ".join(pages[31].split())
    assert "The Local Value network is not available in Hunterdon County" in notes
    assert (
        "Hospital Advantage plans are not available to residents in Hunterdon County"
        in " ".join(" ".join(pages).split())
    )
    limited = set(
        re.search(r"following counties: (Atlantic, .*?Union)\.", notes)[1]
        .replace("and ", "")
        .split(", ")
    )
    amap = fetch(cache, "am", AMB).read_text()
    assert "NJ-CountyMap-2027" in amap
    amb = {
        name
        for name in all_names
        if re.search("<li>" + name + r"\s*(?:<br|</li>)", amap)
    }
    assert len(amb) == 18 and len(limited) == 13 and limited <= all_names, (
        amb,
        limited,
    )
    links = plan_links(cache)
    rows = {}
    for issuer, metal, name, base, hsa, restricted in data["plans"]:
        selected = all_names
        if issuer == "WellCare":
            selected = amb
        elif issuer == "AmeriHealth" and restricted:
            selected = (
                limited
                if "AmeriHealth Advantage" in name
                else all_names - {"Hunterdon"}
            )
        assert restricted == (selected != all_names)
        p = {
            "id": f"NJ27-{base}",
            "localId": True,
            "issuer": issuer,
            "name": name,
            "metal": metal,
            "type": "EPO",
            "referral": "Check with insurer",
            "network": "",
            "hsa": hsa,
            "ehb": 1,
            "links": {"New Jersey rate sheet": SOURCE},
            "ded": [None],
            "max": [None],
            "benefits": {},
            "examples": [None] * 3,
            "rates": {
                "1": [(base * factor + 500) // 1000 for factor in data["factors"]]
            },
        }
        if issuer in ("WellCare", "Oscar"):
            options = links[name]
            assert set(options) == (
                {"01", "04", "05", "06"} if metal == "Silver" else {"01"}
            )
            p["id"] = options["01"][0]
            del p["localId"]
            if issuer == "WellCare":
                p["issuer"] = "Ambetter from WellCare"
                p["name"] = re.sub(r"(?<!\d)0 ", "$0 ", name)
                p["links"]["Service area"] = AMB
            else:
                p["links"]["Plan documents"] = OSCAR
            for suffix, (pid, url) in options.items():
                assert pid == p["id"]
                summary(cache, p, suffix, url)
        elif issuer == "AmeriHealth":
            amerihealth(p, base, pages)
        if metal == "Silver" and not p.get("variants"):
            p["unverifiedCSR"] = True
        assert p["id"] not in rows
        rows[p["id"]] = (p, selected)
    for fips, (county, area, _) in counties.items():
        assert area == "1"
        plans = [
            p
            for p, selected in rows.values()
            if county.removesuffix(" County") in selected
        ]
        out.mkdir(exist_ok=True, parents=True)
        (out / (fips + ".json")).write_text(
            json.dumps({"year": 2027, "plans": plans}, separators=(",", ":")) + "\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    publish(parser.parse_args().cache / "nj")
