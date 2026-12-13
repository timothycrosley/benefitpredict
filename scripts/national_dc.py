"""2027 DC Health Link. Keep metal-level rate ranges separate from quotes."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_kaiser_retail import apply_retail
    from .national_sbc import examples, fetch, numbers
else:
    from national import SITE, save
    from national_kaiser_retail import apply_retail
    from national_sbc import examples, fetch, numbers

CF = "https://individual.carefirst.com/carefirst-resources/pdf/"
RATES = CF + "consumer-health-insurance-plans-2027-dc-amd.pdf"
CHART = CF + "benefits-comparison-chart-dc-2027-cds1218.pdf"
DISB = "https://disb.dc.gov/sites/default/files/2026-09/2027ApprovedIndividualRates.pdf"
FILING = "https://disb.dc.gov/sites/default/files/dc/sites/disb/publication/attachments/Kaiser%20individual%20PY2027%20entire%20filing%20part%201.pdf"
KP = "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/summary-of-benefits/mas/dc/individual-family/2027/"
HASHES = json.loads(Path(__file__).with_name("national_dc_sources.json").read_bytes())


def source(cache, key, url):
    path = fetch(cache / (key + ".pdf"), url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[key]:
        raise ValueError("Review updated DC filing " + url)
    return subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)


# Columns: primary, specialist, urgent, ER, labs, x-ray, advanced imaging,
# retail generic, retail preferred brand. Suffix d means after deductible.
SERVICES = (
    "Primary care",
    "Specialist",
    "Urgent care",
    "Emergency room",
    "Lab tests",
    "X-rays",
    "Imaging",
    "Generic drugs",
    "Preferred brand drugs",
)


def fee(code):
    raw = str(code)
    amount = raw.removesuffix("d")
    value = (
        "No Charge"
        if amount == "0"
        else amount
        if amount.endswith("%")
        else "$" + amount
    )
    return value + (" after deductible" if raw.endswith("d") else "")


def schedule(ded, rx, limit, family_limit, fees, aggregate=False):
    svc = {label: fee(code) for label, code in zip(SERVICES, fees, strict=True)}
    svc["Eligible preventive care"] = "No Charge"
    svc["Outpatient mental health"] = svc["Primary care"]
    individual = [ded]
    family = [[2 * ded if aggregate else ded, 2 * ded]]
    if rx:
        individual.append(rx)
        # The drug threshold is published per person only.
        family.append([rx, None])
    return {
        "benefits": svc,
        "ded": individual,
        "max": [limit],
        "family": {"ded": family, "max": [[limit, family_limit]]},
    }


# Benefit chart order. The rate booklet reverses the first two pairs on
# BOTH pages. HMO precedes PPO within each pair. Keep the local IDs tied to
# the benefit designs, independent of rate column order.
CARE = [
    (
        "Essential Bronze 7500",
        7500,
        1000,
        11500,
        [45, 105, 105, "40%d", "55d", "80d", "500d", 25, "75d"],
    ),
    ("HSA Bronze 6500 Virtual Connect Plus", 6500, 0, 8700, ["20%d"] * 9),
    (
        "Essential Silver 4850",
        4850,
        350,
        10500,
        [40, 80, 90, "400d", 60, 80, 400, 20, "50d"],
    ),
    ("Essential Gold 500", 500, 0, 7950, [25, 50, 60, 300, 40, 60, 250, 15, 50]),
    (
        "HSA Gold 1750 Virtual Connect Plus",
        1750,
        0,
        3900,
        ["25d", "50d", "60d", "300d", "40d", "60d", "250d", "15d", "50d"],
    ),
    ("Essential Platinum 0", 0, 0, 3600, [20, 40, 40, 200, 30, 50, 200, 5, 15]),
    ("Young Adult 12000 Virtual Connect Plus", 12000, 0, 12000, ["0d"] * 9),
]


def carefirst(cache):
    pages = source(cache, "care", RATES).split("\f")
    chart = source(cache, "chart", CHART)
    assert "Consumer Health Benefits 2027" in chart
    bands = []
    for page, width in [(18, 6), (19, 7)]:
        raw = pages[page - 1]
        assert "2027 Washington, D.C. Rates" in raw
        rows = []
        for line in raw.splitlines():
            cells = line.split()
            if len(cells) != width + 1 or not cells[1].startswith("$"):
                continue
            age, *prices = cells
            assert (
                age
                == (
                    [
                        "0–20",
                        *map(str, range(21, 65)),
                        "65+*" if page == 18 else "65+**",
                    ][len(rows)]
                )
            )
            assert all(re.fullmatch(r"\$[0-9,]+\.\d\d", v) for v in prices)
            rows.append([int(v[1:].replace(",", "").replace(".", "")) for v in prices])
        assert len(rows) == 46 and rows[-1] == rows[-2]
        bands.extend(
            list(col) for col in zip(*([rows[0]] * 6 + rows[:-1]), strict=True)
        )
    for index, col in enumerate([2, 3, 0, 1, 4, 5, 8, 9, 6, 7, 10, 11, 12]):
        band = bands[col]
        title, ded, rx, limit, fees = CARE[index // 2]
        network = "BluePreferred PPO" if index % 2 else "BlueChoice HMO"
        metal = next(
            (m for m in ("Bronze", "Silver", "Gold", "Platinum") if m in title),
            "Catastrophic",
        )
        p = schedule(ded, rx, limit, limit * 2, fees, aggregate=ded == 1750)
        p.update(
            id=f"DC27-CF{index + 1:02}",
            localId=True,
            name=network + " " + title,
            network=network,
            type=network.split()[-1],
            issuer="CareFirst BlueCross BlueShield",
            metal=metal,
            hsa="HSA" in title or metal in ("Catastrophic", "Bronze"),
            referral="Check plan",
            examples=[None] * 3,
            rates={"1": band},
            ehb=1,
            links={
                "Carrier rates": RATES + ("#page=18" if index < 6 else "#page=19"),
                "Plan comparison": CHART + ("#page=1" if index < 6 else "#page=2"),
            },
        )
        if metal == "Silver":
            p["unverifiedCSR"] = True
        if metal == "Catastrophic":
            p["freeVisits"] = {"Primary care": 3}
            # Footnote 14 only confirms PCP visits.
            del p["benefits"]["Outpatient mental health"]
        if ded == 1750:
            p["benefits"]["Virtual care"] = "No Charge after deductible"
            p["includes"] = [
                "Selected Virtual Connect Plus providers at $0 after deductible"
            ]
        yield p


# HIOS plan suffix and plan variant. Thresholds come directly from the SBC.
KAISER = {
    "01-01": [20, 40, 40, 200, 30, 50, 200, 5, 15],
    "02-01": [20, 40, 40, 500, 30, 65, 500, 15, 55],
    "04-01": [30, 60, 60, "30%d", 40, 70, "30%d", 20, "60d"],
    "04-04": [30, 60, 60, "30%d", 40, 70, "30%d", 20, "60d"],
    "04-05": [10, 40, 40, "30%", 40, 60, "30%", 10, 60],
    "04-06": [5, 15, 15, "20%", 5, 20, "20%", 5, 10],
    "05-01": [40, 80, 90, "400d", 60, 80, 400, 20, "50d"],
    "05-04": [40, 75, 75, "400d", 60, 80, 400, 20, "50d"],
    "05-05": [25, 40, 40, "250d", "35d", "70d", 150, 15, 50],
    "05-06": [5, 10, 10, 250, 5, 5, 100, 5, 10],
    "07-01": [45, 105, 105, "40%d", "55d", "80d", "500d", 25, "75d"],
    "08-01": ["0d"] * 9,
    "10-01": ["20%d"] * 9,
    "11-01": [25, 50, 60, 300, 40, 60, 250, 15, 50],
    "13-01": ["25d", "50d", "50d", "500d", "30d", "65d", "25%d", "15d", "50d"],
    "16-01": ["55d", "75d", "75d", "30%d", "75d", "30%d", "30%d", 15, "50d"],
    "16-04": ["45d", "65d", "65d", "20%d", "65d", "20%d", "20%d", 10, "50d"],
    "16-05": ["35d", "55d", "55d", "10%d", "55d", "10%d", "10%d", 5, "30d"],
    "16-06": [15, 40, 40, "5%", 40, "5%", "5%", 3, 20],
    "17-01": [20, 40, 40, 500, 30, 65, 500, 15, 55],
}

# Whole-dollar examples from DISB, indexed by age, never used for ranking.
RANGES = {
    "Bronze": [[438, 439], [587, 589], [1044, 1047]],
    "Silver": [[468, 520], [627, 698], [1115, 1240]],
    "Gold": [[539, 671], [723, 900], [1286, 1600]],
    "Platinum": [[686, 686], [920, 920], [1635, 1635]],
    "Catastrophic": [[383, 383]],
}


def proposed_rates(cache):
    """Match the two appendices by HIOS ID. Never publish as final premiums."""
    pages = source(cache, "file1", FILING).split("\f")
    result = {}
    for page, count in [(12, 9), (13, 2)]:
        text = pages[page - 1]
        assert "Rates Effective January 1, 2027" in text
        ids = re.findall(r"94506DC03900[0-9]{2}", text)
        assert len(ids) == count
        rows = []
        for line in text.split("20 and under", 1)[1].splitlines():
            fields = line.split()
            if not fields:
                continue
            if rows:
                assert fields.pop(0) == str(20 + len(rows)) + (
                    "+" if len(rows) == 44 else ""
                )
            assert len(fields) == count and all(
                re.fullmatch(r"[0-9,]+\.\d{2}", v) for v in fields
            )
            rows.append([int(v.replace(",", "").replace(".", "")) for v in fields])
        assert len(rows) == 45
        for pid, band in zip(
            ids, zip(*([rows[0]] * 6 + rows), strict=True), strict=True
        ):
            assert list(band) == sorted(band) and pid not in result
            result[pid] = (band, page)
    assert set(result) == {"94506DC03900" + s[:2] for s in KAISER}
    return result


def kaiser(cache):
    source(cache, "dc0", DISB)
    proposed = proposed_rates(cache)
    plans = {}
    for key, fees in KAISER.items():
        code = "94506DC03900" + key
        pid, suffix = code.split("-")
        filename = code + "-en-2027"
        url = KP + filename + ".pdf"
        text = " ".join(source(cache, "kp/" + filename, url).split())
        assert (
            "01/01/2027" in text
            and ("Plan Type: HMO" in text or "Plan Type: HDHP" in text)
            and "Do you need a referral to Yes" in text
        )
        name = re.search(r"KP DC .+?(?= Coverage for:)", text)[0]
        values = numbers(
            text.split("What is the overall")[1].split("What is not included")[0]
        )
        ded = values.pop(0)
        if ded:
            assert values.pop(0) == 2 * ded
        rx = values.pop(0) if len(values) == 3 else 0
        limit, family = values
        p = schedule(
            ded,
            rx,
            limit,
            family,
            fees,
            aggregate="overall family deductible must be met before" in text,
        )
        apply_retail(cache, pid, suffix, p, url)
        p["examples"] = examples(text)
        if suffix != "01":
            p.update(summary=url, hsa=False)
            plans[pid].setdefault("variants", {})[suffix] = p
            continue
        metal = next(m for m in RANGES if m in name)
        p.update(
            id=pid,
            name=name,
            network="Signature",
            type="HMO",
            issuer="Kaiser Permanente",
            metal=metal,
            hsa="HSA" in name or metal == "Bronze",
            referral="Yes, with exceptions",
            rates={},
            ehb=1,
            rateExamples=dict(
                zip((27, 40, 55)[: len(RANGES[metal])], RANGES[metal], strict=True)
            ),
            links={"Summary of benefits": url, "DC rate examples": DISB},
        )
        # Exclude even one disagreement with the final regulator ranges.
        band, page = proposed[pid]
        matches = all(
            low <= (band[age - 14] + 50) // 100 <= high
            for age, (low, high) in p["rateExamples"].items()
        )
        assert matches == (key not in ("05-01", "07-01", "08-01"))
        if matches:
            p["proposedRates"] = band
            p["links"]["Proposed premiums"] = FILING + f"#page={page}"
        if key in ("08-01", "16-01"):
            count = 3 if key == "08-01" else 1
            p.update(
                sharedVisits=True,
                freeVisits={"Primary care": count, "Outpatient mental health": count},
            )
        plans[pid] = p
    return list(plans.values())


def build(cache):
    plans = [*carefirst(cache), *kaiser(cache)]
    assert len(plans) == 24 and len({p["name"] for p in plans}) == 24
    return {"year": 2027, "plans": plans}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    save(SITE / "data/DC27/11001.json", build(parser.parse_args().cache))
