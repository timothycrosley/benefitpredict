"""Enrich 2027 state catalogs from reviewed, plan-specific coverage summaries."""

import argparse
import json
import re
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "site/us/data"
KAISER = "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/summary-of-benefits"
MODA = "https://modahealth.com/shop/-/media/modahealth/shared/plans/OR/2027/individual/SBC/"
OREGON = "https://dfr.oregon.gov/laws-rules/Documents/OAR/div53-0013_ex"
SILVER = {"04": "73", "05": "87", "06": "94"}


def document(cache, filename, url):
    path = cache / filename
    if not path.exists():
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
        if not data.startswith(b"%PDF"):
            raise ValueError(url)
        path.write_bytes(data)
    raw = subprocess.check_output(["pdftotext", "-layout", str(path), "-"], text=True)
    return " ".join(raw.split())


def examples(text):
    # Read each published patient total, including any exclusions and rounding.
    totals = []
    for name in ("Peg", "Joe", "Mia"):
        (amount,) = re.findall(rf"The total {name} would pay is\** \$([\d,]+)", text)
        totals.append(int(amount.replace(",", "")))
    return totals


def fetch(path, url):
    if not path.exists():
        path.parent.mkdir(exist_ok=True, parents=True)
        raw = subprocess.check_output(
            [
                "curl",
                "-fsSL",
                "--proto",
                "=https",
                "--max-filesize",
                "90000000",
                "-b",
                "",
                "--retry",
                "2",
                "--max-time",
                "75",
                url,
            ]
        )
        if path.suffix.lower() == ".pdf" and not raw.startswith(b"%PDF"):
            raise ValueError(path.name)
        path.write_bytes(raw)
    return path


def numbers(text):
    return [int(n.replace(",", "")) for n in re.findall(r"\$([\d,]+)", text)]


def text_pdf(cache, url):
    path = fetch(cache / url.split("/")[-1], url)
    return subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)


def ambetter_benefits(path, ded):
    # 2027 NV and PA share a landscape grid. The cost column stays in the
    # same physical position even when a tier wraps onto the next page.
    def extract(x, width):
        return subprocess.check_output(
            [
                "pdftotext",
                "-layout",
                "-f",
                "2",
                "-l",
                "5",
                "-x",
                str(x),
                "-W",
                str(width),
                "-H",
                "600",
                path,
                "-",
            ],
            text=True,
        )

    services = " ".join(extract(151, 114).split()).replace("Services You May Need ", "")
    if (
        "Primary care visit to treat an injury or illness Specialist visit Preventive care/screening/ "
        "immunization Diagnostic test (x-ray, blood work) Imaging (CT/PET scans, MRIs) Generic drugs "
        "Preferred brand drugs Non-preferred brand drugs and Non- preferred generic drugs. Specialty drugs "
        "Facility fee (e.g., ambulatory surgery center) Physician/surgeon fees Emergency room care "
        "Emergency medical transportation Urgent care Facility fee (e.g., hospital room) "
        "Physician/surgeon fees Outpatient services Inpatient services"
    ) not in services:
        raise ValueError(f"Review Ambetter service order in {path}")

    raw = extract(269, 133)
    column = " ".join(
        " ".join(page.split("least)")[-1] for page in raw.split("\f")).split()
    )
    column = column.replace("x- ray", "x-ray").split("; Other Outpatient Services:")[0]
    values = []

    def charge(match):
        amount, waived = match.groups()
        value = amount.split()[0] if amount != "No charge" else "No Charge"
        values.append(value + (" after deductible" if ded and not waived else ""))
        return "@"

    layout = re.sub(
        r"(No charge|\$\d+ Copay / (?:visit|prescription)|\d+% Coinsurance)(; deductible does not apply)?",
        charge,
        column,
    )
    if (
        layout
        != (
            "@ @ @ @ for laboratory & professional services @ for x-ray & diagnostic imaging "
            "@ for laboratory & professional services and x-ray & diagnostic imaging at other places of service "
            "@ Tier 1a - Preferred Generic Retail: @ Tier 1b - Generic Retail: @ Tier 2 - Retail: @ "
            "Tier 3 - Retail: @ Tier 4 - Retail: @ @ @ @ @ @ @ @ Office Visit: @"
        )
        or values[2] != "No Charge"
    ):
        raise ValueError(f"Review Ambetter in-network schedule in {path}")
    labels = [
        "Primary care",
        "Specialist",
        "Eligible preventive care",
        "Lab tests",
        "X-rays",
        "Hospital outpatient diagnostics",
        "Imaging",
        "Preferred generic drugs",
        "Generic drugs",
        "Preferred brand drugs",
        "Non-preferred generic and brand drugs",
        "Specialty drugs",
        "Outpatient facility fee",
        "Outpatient surgery professional fee",
        "Emergency room",
        "Emergency ambulance",
        "Urgent care",
        "Inpatient hospital stay",
        "Inpatient physician and surgery fees",
        "Outpatient mental health",
    ]
    return dict(zip(labels, values, strict=True))


def ambetter(cache, p):
    state = p["id"][5:7]
    assert state in ("NV", "PA")
    p["type"] = "HMO"
    if state == "NV":
        p["issuer"] = "Ambetter from SilverSummit Healthplan"
    p["links"]["Plan documents"] = (
        f"https://www.ambetterhealth.com/en/{state.lower()}/2027-brochures/"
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
        # Pennsylvania's rate exhibit reports reduced deductibles on
        # Ambetter Silver rows. The -01 SBC supplies standard benefits.
        if state == "NV" or p["metal"] != "Silver":
            assert suffix != "01" or p["ded"] == [ded], code
        assert f"For network providers: ${cap:,}" in text
        target.update(
            ded=[ded],
            max=[cap],
            family={"ded": [[ded, family]], "max": [[cap, family_cap]]},
        )
        target["examples"] = examples(text)
        target["benefits"] = ambetter_benefits(cache / (code + ".pdf"), ded)
    p.pop("unverifiedCSR", None)


def dollars(value):
    return f"${value:,}"


def family(p, text, moda=False):
    pairs = []
    for key in ["ded", "max"]:
        value = p[key][0]
        if value:
            if moda:
                assert f"For network providers {dollars(value)} individual /" in text
                assert f"{dollars(2 * value)} family." in text
            else:
                assert (
                    f"{dollars(value)} Individual / {dollars(2 * value)} Family" in text
                )
        else:
            assert "What is the overall $0 " in text
        pairs.append([value, 2 * value])
    if p.get("family"):
        assert p["family"]["ded"][0] == pairs[0] and p["family"]["max"][0] == pairs[1]
    else:
        assert p["ded"][1:] in ([], [0])
        p["family"] = {
            "ded": [pairs[0]] + [[0, 0] for _ in p["ded"][1:]],
            "max": [pairs[1]],
        }


def kaiser(cache, p):
    pid = p["id"]
    ca = pid[5:7] == "CA"
    region = "ca" if ca else "nw"
    for suffix, target in [("01", p), *p.get("variants", {}).items()]:
        url = f"{KAISER}/{region}/individual-family/2027/{pid}-{suffix}-en-2027.pdf"
        name = p["name"] if suffix == "01" else p["name"].replace("70", SILVER[suffix])
        text = document(
            cache, pid + ("" if suffix == "01" else "-" + suffix) + ".pdf", url
        )
        kind = "HMO" if ca else "EPO"
        assert (
            "01/01/2027" in text
            and f"{name} Coverage for: Individual/Family | Plan Type: {kind}" in text
        ), pid
        assert "Yes, but you may self-refer to certain" in text
        family(target, text)
        target["examples"] = examples(text)
        if suffix == "01":
            p["links"]["Summary of benefits"] = url
            p["referral"] = "Yes, with some exceptions"
            p["type"] = kind
        else:
            target["sbc"] = url
        if ca:
            continue
        # The diagnostic row includes blood work. Silver 4000 waives the
        # deductible only for the lab portion. Gold 0 differs from the workbook.
        b = p["benefits"]
        if pid.endswith("0001"):
            assert "Diagnostic test (x- $40 / visit" in text
            b["X-rays"] = "$40"
        b["Lab tests"] = b["X-rays"]
        if pid.endswith("0012"):
            assert "Lab: $60 / visit; deductible does" in text
            b["Lab tests"] = "$60"
        urgent = re.search(
            r"Urgent care (\$\d+) / visit|(?:\$(\d+) / visit, deductible does not ){2}Non-plan providers are not covered inside the Urgent care",
            text,
        )
        if urgent:
            b["Urgent care"] = urgent[1] or "$" + urgent[2]
        elif "Urgent care 35% coinsurance" in text:
            b["Urgent care"] = "35% Coinsurance after deductible"
        else:
            assert "Urgent care No charge" in text, pid
            b["Urgent care"] = "No Charge after deductible"
        if "Standard" in name:
            assert text.count("First 3 visits: $5 / visit") == 2
            p["introVisits"] = ["Primary care", "Outpatient mental health"]


def moda(cache, p):
    name = p["name"]
    filename = name.replace(" ", "-") + "-SBC-IND-2027-OR.pdf"
    url = MODA + filename
    text = document(cache, filename, url)
    assert (
        "01/01/2027-12/31/2027" in text
        and f"{name} Coverage for: Individual + Family | Plan Type: EPO" in text
    )
    assert "You can see the specialist you choose without a referral." in text
    family(p, text, True)
    p["examples"] = examples(text)
    p["links"]["Summary of benefits"] = url
    p["type"] = "EPO"
    p["referral"] = "No"
    assert (
        "Diagnostic test (x-ray," in text
        and "20% coinsurance Not Covered blood work)" in text
    )
    p["benefits"]["Lab tests"] = "20% Coinsurance after deductible"
    (urgent,) = re.findall(
        r"(\$\d+) copay/office visit, \$10 copay/virtual care visit, Urgent care", text
    )
    p["benefits"]["Urgent care"] = urgent
    assert "No charge for CirrusMD virtual visit" in text
    p["benefits"]["CirrusMD virtual visit"] = "No Charge"


def standard(cache, p):
    bronze = p["metal"] == "Bronze"
    index = 1 if bronze else 2
    url = OREGON + str(index) + ".pdf"
    text = document(cache, f"ex{index}.pdf", url)
    assert f"2027 Standard {p['metal']} Plan FINAL" in text
    assert "First three primary care visits must be covered at $5 copayment" in text
    assert "2x Individual; Embedded Approach" in text
    assert p["ded"] == ([10200] if bronze else [6100, 0])
    assert p["max"] == ([10200] if bronze else [10700])
    assert all(dollars(n) in text for n in p["ded"] + p["max"])
    p["family"] = {k: [[v, v * 2] for v in p[k]] for k in ["ded", "max"]}
    p["introVisits"] = ["Primary care"]
    cost = "$50" if bronze else "$40"
    b = p["benefits"]
    assert b["Primary care"] == cost
    b["Urgent care"] = "$100" if bronze else "$70"
    b["Lab tests"] = (
        "No Charge after deductible" if bronze else "30% Coinsurance after deductible"
    )
    for service, row in {
        "Outpatient facility fee": "Outpatient Facility Fee",
        "Outpatient surgery professional fee": "Outpatient Surgery Physician/Surgical",
        "Inpatient hospital stay": "Inpatient Hospital Services",
        "Inpatient physician and surgery fees": "Inpatient Physician and Surgical",
    }.items():
        rate = "0%" if bronze else "30%"
        assert re.search(
            re.escape(row) + r".{0,75}? " + rate + " After Deductible", text
        )
        b[service] = b["Lab tests"]
    assert "Preventive Benefits * $0 $0" in text
    b["Eligible preventive care"] = "No Charge"
    for service, row in [
        ("Diabetes education", "Diabetes Education"),
        ("Nutrition counseling", "Nutritional Counseling"),
        ("Diabetic supplies", "Diabetic Supplies"),
    ]:
        assert row + (" 0% After Deductible" if bronze else " $0 $0") in text
        b[service] = b["Lab tests"] if bronze else "No Charge"
    assert "Cardiac Rehabilitation " + cost in text
    b["Cardiac rehabilitation"] = cost
    b["Rehabilitative PT and OT"] = cost
    for label, cap in (("Chiropractic care", 20), ("Acupuncture", 12)):
        assert f"{cost} - limit {cap} visits per year" in text
        b[label] = cost
        p.setdefault("limits", {})[label] = {
            "quantity": cap,
            "unit": "Visit(s) per Year",
        }
    p["links"]["Oregon standard benefits"] = url


def build(cache, root=ROOT):
    cache.mkdir(exist_ok=True, parents=True)
    seen = set()
    updates = {}
    for region in ("OR27", "CA27"):
        for path in sorted((root / region).glob("*.json")):
            data = json.loads(path.read_bytes())
            assert data["year"] == 2027
            for p in data["plans"]:
                pid = p["id"]
                if pid not in updates:
                    if (
                        region == "OR27"
                        and p["metal"] in ("Silver", "Bronze")
                        and "Standard" in p["name"]
                    ):
                        standard(cache, p)
                    if pid.startswith(("40513CA", "71287OR")):
                        kaiser(cache, p)
                        seen.add(pid)
                    if p["name"].startswith("Moda Pathways Oregon"):
                        moda(cache, p)
                        seen.add(pid)
                    if p["name"].startswith(
                        ("Moda Select Oregon", "Moda Pathways Oregon")
                    ):
                        network = p["name"].split()[1]
                        p["network"] = "Moda " + network
                        p["links"]["Find providers"] = (
                            "https://modahealth.com/shop/provider-search/2027/medical/or/moda-"
                            + network.lower()
                        )
                    # Keep location-dependent availability and premiums separate.
                    updates[pid] = {
                        k: v for k, v in p.items() if k not in ("zips", "rates")
                    }
                else:
                    p.update(updates[pid])
            path.write_text(
                json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
            )
    assert len(seen) == 19
    print(len(seen), "base plan summaries and 3 Silver variants")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    build(parser.parse_args().cache / "summaries")
