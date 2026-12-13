"""Read both 2027 HealthSource RI comparison charts, including cell shading."""

import argparse
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from itertools import pairwise
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_oregon import CURVE
    from .national_sbc import examples
else:
    from national import SITE, save
    from national_oregon import CURVE
    from national_sbc import examples

URL = "https://healthsourceri.com/wp-content/uploads/OE2027-{}_English_Web.pdf"
# Explicit local identifiers. HealthSource RI gives no HIOS IDs in these charts.
# The 21-year-old rate uniquely joins each of the six Silver designs to its
# three variants. Check both additional ages, issuer and type on each join.
NAMES = {
    719: "VantageBlue Direct Plan 950/1900",
    630: "VantageBlue Direct Plan 1600/3200",
    603: "BasicBlue Direct 2500/5000",
    451: "Neighborhood PLUS 1600/3200",
    583: "BlueSolutions for HSA Direct 1900/3800",
    554: "BlueCHiP Direct 2300/4600",
    478: "BlueCHiP Direct Advance 2300/4600",
    442: "Neighborhood PLUS 2750/5500",
    665: "VantageBlue Direct Plan 6000/12000",
    624: "BlueSolutions for HSA Direct 4100/8200",
    617: "BlueCHiP Direct 5000/10000",
    533: "BlueCHiP Direct Advance 4950/9900",
    492: "Neighborhood PRIMARY 5500/11000",
    459: "Neighborhood PRIMARY 3950/7900 HSA",
    404: "BlueCHiP Direct 7100/14200",
    382: "BlueSolutions for HSA Direct 6700/13400",
    323: "Neighborhood SELECT 7600/15200 HSA",
    303: "Neighborhood SELECT 8000/16000 HSA",
}
ROWS = [
    "Primary care",
    "Specialist",
    "Eligible preventive care",
    "Urgent care",
    "Emergency room",
    "Inpatient hospital stay",
    "X-rays",
    "Imaging",
    "Outpatient mental health",
    "Rehabilitative PT and OT",
    "Lab tests",
    "Skilled nursing",
    "Outpatient surgery and services",
    "Abortion coverage",
    *[f"Tier {n} drugs" for n in range(1, 6)],
]


def chart(path, kind):
    # Poppler sometimes emits control characters for non-text cover artwork.
    xml = subprocess.check_output(["pdftotext", "-bbox", path, "-"])
    pages = ET.fromstring(re.sub(rb"[\x00-\x08\x0b-\x1f]", b"", xml)).findall(
        ".//{*}page"
    )
    assert len(pages) == (7 if kind == "IF" else 6)
    for n, page in enumerate(pages[-4:], len(pages) - 3):
        words = [
            (
                t.text,
                (float(t.get("xMin")) + float(t.get("xMax"))) / 2,
                (float(t.get("yMin")) + float(t.get("yMax"))) / 2,
            )
            for t in page
            if t.text
        ]
        assert any(t == "2027" for t, x, y in words)
        heads = sorted(
            (int(x), t) for t, x, y in words if t in ("BCBSRI", "NHPRI") and y < 80
        )
        xs = [x for x, t in heads]
        assert 3 <= len(xs) <= 5
        pix = subprocess.check_output(
            ["pdftoppm", "-singlefile", "-r", "72", "-f", str(n), "-l", str(n), path]
        ).split(b"\n", 3)[3]
        assert len(pix) == 612 * 792 * 3

        def pixel(x, y, pix=pix):
            index = (y * 612 + x) * 3
            return tuple(pix[index : index + 3])

        # Gray horizontal rules separate the benefit rows. Locate them relative
        # to Specialist because the first primary-care cell has variable height.
        (spec,) = [y for t, x, y in words if t == "SPECIALIST" and y > 430]

        def gray(rgb):
            return 105 < rgb[0] < 241 and max(rgb) - min(rgb) < 6

        edges = [
            y
            for y in range(round(spec) - 11, 780)
            if sum(gray(pixel(x, y)) for x in range(xs[0] - 22, xs[-1] + 23))
            > 0.7 * (xs[-1] - xs[0] + 45)
        ]
        edges = [
            {("CSR", 3): 427, ("CSR", 4): 445}.get(
                (kind, n),
                next((y for y in range(420, 455) if gray(pixel(xs[0] - 24, y))), 0),
            ),
            *edges[:19],
        ]
        assert all(b - a >= 10 for a, b in pairwise(edges)), edges
        assert edges[0] >= 420
        for xx, carrier in heads:
            values = sorted(
                [
                    (round(y), x, t)
                    for t, x, y in words
                    if abs(x - xx) <= 38 and min(xs, key=lambda z: abs(x - z)) == xx
                ]
            )

            def col(start, end, values=values):
                return " ".join(t for y, x, t in values if start <= y < end)

            cells = []
            for a, b in pairwise(edges):
                rgb = Counter(
                    pixel(x, y)
                    for x in range(xx - 20, xx + 21)
                    for y in range(a + 2, b - 1)
                ).most_common(1)[0][0]
                assert rgb == (255, 255, 255) or (
                    rgb[0] > 240 and 200 < rgb[1] < 235 and rgb[2] < 190
                ), rgb
                cells.append((col(a, b), rgb[2] < 190))
            yield (
                n,
                carrier,
                col(45, 105),
                col(86, 177),
                col(177, 255),
                col(330, edges[0]),
                cells,
            )


def prices(samples):
    # Find the midpoint of the base prices consistent with all three published
    # whole-dollar examples, using the federal age curve in thousandths.
    candidates = [
        b
        for b in range(samples[0] * 100 - 50, samples[0] * 100 + 50)
        if all(
            (b * CURVE[age - 14] + 50000) // 100000 == v
            for age, v in zip((21, 40, 60), samples, strict=True)
        )
    ]
    assert candidates
    base = candidates[len(candidates) // 2]
    return [(base * factor + 500) // 1000 for factor in CURVE]


def terms(cells):
    benefits = {}
    free = {}
    for label, (value, after) in zip(ROWS, cells, strict=True):
        if label == "Abortion coverage":
            continue
        for prefix, count in [
            ("First sick visit free", 1),
            ("First two sick visits free", 2),
            ("First two visits free", 2),
        ]:
            if value.startswith(prefix):
                assert not after and label in (
                    "Primary care",
                    "Outpatient mental health",
                )
                free[label] = count
                value = value.split("visits: ")[1]
        if "Non-PCMH" in value:
            ordinary, special = value.split(" Non-PCMH ")
            assert label == "Primary care" and special.endswith(" PCMH")
            # Use the regular office amount for comparisons across markets.
            benefits["Primary care at a patient-centered medical home"] = (
                special.split()[0] + (" after deductible" if after else "")
            )
            if label in free:
                free["Primary care at a patient-centered medical home"] = free[label]
            value = ordinary
        if value == "Tier 5/6: 50%, up to $150 copayment":
            value = "50% up to $150"
            benefits["Tier 6 drugs"] = value + (" after deductible" if after else "")
        else:
            assert re.fullmatch(r"(?:\$\d+|\d+%)(?: per admission)?", value), value
        benefits[label] = ("No Charge" if value in ("$0", "0%") else value) + (
            " after deductible" if after else ""
        )
    return {"benefits": benefits, "freeVisits": free}


BC = "https://www.bcbsri.com/sitefiles/docs/en/direct/2027/"
NH = "https://www.nhpri.org/blobnhpri08e0944faa/wp-content/uploads/2026/10/"
SUMMARIES = {
    (
        303,
        "01",
    ): "2027_Neighborhood_SELECT_8000_16000_HSA_10006-01-Individual-Market-Bronze-SBC.pdf",
    (
        323,
        "01",
    ): "2027_Neighborhood_SELECT_7600_15200_HSA_10004-01-Individual-Market-Bronze-SBC.pdf",
    (
        442,
        "01",
    ): "2027_Neighborhood_PLUS_2750_5500_10005-01-Individual-Market-Gold-SBC.pdf",
    (
        451,
        "01",
    ): "2027_Neighborhood_PLUS_1600_3200_10010-01-Individual-Market-Gold-SBC.pdf",
    (
        459,
        "01",
    ): "2027_Neighborhood_PRIMARY_3950_7900_HSA_10002-01-Individual-Market-Silver-SBC-1.pdf",
    (
        459,
        "04",
    ): "2027_Neighborhood_PRIMARY_CSR73_3675_7350_10002-04-Individual-Market-Silver-CSR73-SBC.pdf",
    (
        459,
        "05",
    ): "2027_Neighborhood_PRIMARY_CSR87_900_1800_10002-05-Individual-Market-Silver-CSR87-SBC.pdf",
    (
        459,
        "06",
    ): "2027_Neighborhood_PRIMARY_CSR94_0_0_10002-06-Individual-Market-Silver-CSR94-SBC.pdf",
    (
        492,
        "01",
    ): "2027_Neighborhood_PRIMARY_5500_11000_10001-01-Individual-Market-Silver-SBC.pdf",
    (
        492,
        "04",
    ): "2027_Neighborhood_PRIMARY_CSR73_4950_9900_10001-04-Individual-Market-Silver-CSR73-SBC.pdf",
    (
        492,
        "05",
    ): "2027_Neighborhood_PRIMARY_CSR87_1400_2800_10001-05-Individual-Market-Silver-CSR87-SBC.pdf",
    (
        492,
        "06",
    ): "2027_Neighborhood_PRIMARY_CSR94_0_0_10001-06-Individual-Market-Silver-CSR94-SBC.pdf",
    (554, "01"): "bluechip-23004600/summary-of-benefits/acu-pedi",
    (583, "01"): "bluesolutionshsa-19003800/summary-of-benefits/acu-pedi",
    (603, "01"): "basicblue-25005000/summary-of-benefits/acu-pedi",
    (630, "01"): "vantageblue-16003200/summary-of-benefits/acu-pedi",
    (719, "01"): "vantageblue-9501900/summary-of-benefits/acu-pedi",
}


def fetch(path, url):
    if not path.exists():
        data = subprocess.check_output(
            [
                "curl",
                "-fsSL",
                "--proto",
                "=https",
                "--max-time",
                "60",
                "--max-filesize",
                "10000000",
                url,
            ]
        )
        if not data.startswith(b"%PDF"):
            raise ValueError(url)
        path.write_bytes(data)


def supplement(cache, plans):
    for (key, suffix), file in SUMMARIES.items():
        plan = plans[key]
        target = plan if suffix == "01" else plan["variants"][suffix]
        nh = file.endswith(".pdf")
        url = (NH if nh else BC) + file
        path = cache / f"{key}-{suffix}.pdf"
        fetch(path, url)
        text = " ".join(
            subprocess.check_output(
                ["pdftotext", "-layout", path, "-"], text=True
            ).split()
        )
        assert "01/01/2027" in text and "Plan Type: " + plan["type"] in text
        ded = target["ded"][0]
        cap = target["max"][0]
        if nh:
            assert f"{ded}/{2 * ded}" in text[:260]
            amounts = re.findall(r"\$([0-9,]+) (?:Individual|Family)", text)
            plan["links"]["Find providers"] = "https://www.nhpri.org/find-a-doctor/"
        else:
            assert plan["name"].split()[0] in text[:260]
            amounts = [v for v in re.findall(r"\$([0-9,]+) for a", text) if v != "0"]
        assert [int(v.replace(",", "")) for v in amounts[:4]] == [
            ded,
            2 * ded,
            cap,
            2 * cap,
        ], key
        assert "meet their own out-of-" in text
        shared = "overall family deductible must be met" in text
        assert shared or "family member must meet their own" in text
        target["family"]["ded"][0][0] = 2 * ded if shared else ded
        target["family"]["max"][0][0] = cap
        target["examples"] = examples(text)
        if suffix == "01":
            plan["links"]["Summary of benefits"] = url
        else:
            target["sbc"] = url


def build(cache, out=SITE / "data/RI27"):
    cache.mkdir(exist_ok=True, parents=True)
    plans = {}
    for kind in ["IF", "CSR"]:
        url = URL.format(kind)
        path = cache / (kind + "_English.pdf")
        fetch(path, url)
        for n, carrier, title, price, info, limits, cells in chart(path, kind):
            sample = [int(v.replace(",", "")) for v in re.findall(r"\$([\d,]+)", price)]
            rates = prices(sample)
            key = sample[0]
            name = NAMES[key]
            assert name.startswith("Neighborhood") == (carrier == "NHPRI")
            hsa, typ, referral, network = re.match(
                r"(Yes|No) (PPO|POS|HMO) (Yes|No) (National|RI Only|RI Narrow)", info
            ).groups()
            cap, cap_family, ded, ded_family = [
                int(v.replace(",", ""))
                for v in re.findall(r"\$([\d,]+) (?:Individual|Family)", limits)
            ]
            assert cap_family == 2 * cap and ded_family == 2 * ded
            # Individual figures are self-only. These tables don't specify
            # whether an individual embedded threshold applies on family plans.
            fields = dict(
                hsa=hsa == "Yes",
                ded=[ded],
                max=[cap],
                family={
                    "ded": [[None if ded else 0, ded_family]],
                    "max": [[None, cap_family]],
                },
                **terms(cells),
            )
            link = url + "#page=" + str(n)
            if kind == "IF":
                assert name in title and key not in plans
                assert f"{ded}/{ded_family}" in name
                metal = price.split()[0].title()
                plans[key] = dict(
                    id=f"RI27-{list(NAMES).index(key) + 1:02}",
                    localId=True,
                    issuer="Blue Cross & Blue Shield of Rhode Island"
                    if carrier == "BCBSRI"
                    else "Neighborhood Health Plan of Rhode Island",
                    name=name,
                    metal=metal,
                    type=typ,
                    referral=referral,
                    network={
                        "National": "National network",
                        "RI Only": "Rhode Island only",
                        "RI Narrow": "Narrow Rhode Island network",
                    }[network],
                    rates={"1": rates},
                    examples=[None] * 3,
                    links={"HealthSource RI comparison": link},
                    ehb=1,
                    **fields,
                )
            else:
                p = plans[key]
                assert (
                    p["metal"] == "Silver"
                    and p["rates"]["1"] == rates
                    and p["type"] == typ
                    and p["referral"] == referral
                )
                level = re.search(r"SILVER (94|87|73)", title)[1]
                suffix = {"94": "06", "87": "05", "73": "04"}[level]
                variants = p.setdefault("variants", {})
                assert suffix not in variants
                variants[suffix] = dict(
                    name=re.sub(r" [0-9]+/[0-9]+(?: HSA)?$", "", name)
                    + f" · Silver {level} (base plan ${key} at 21)",
                    summary=link,
                    **fields,
                )
    assert plans.keys() == NAMES.keys()
    assert sum(len(p.get("variants", {})) for p in plans.values()) == 18
    supplement(cache, plans)
    counties = json.loads((SITE / "data/RI.json").read_text())
    assert len(counties) == 5
    for fips, (_, area, _) in counties.items():
        assert area == "1"
        save(out / (fips + ".json"), {"year": 2027, "plans": list(plans.values())})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    build(parser.parse_args().cache / "ri")
