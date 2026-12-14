"""Colorado's 2027 marketplace directory and county reference prices."""

import csv
import hashlib
import json
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

if __package__:
    from .national_sbc import examples, fetch
    from .national_select import attach
else:
    from national_sbc import examples, fetch
    from national_select import attach

US = Path(__file__).resolve().parents[1] / "site/us/data"
HOST = "https://coloradohealthinsurance.com"
REPORT = HOST + "/reports/colorado-health-insurance-prices-2027"
SERVICES = {
    "primaryCare": "Primary care",
    "specialist": "Specialist",
    "genericDrugs": "Generic drugs",
    "urgentCare": "Urgent care",
    "emergencyRoom": "Emergency room",
}


def directory(html):
    # The public directory streams the table in multiple script chunks.
    chunks = re.findall(
        r"<script[^>]*>self\.__next_f\.push\((.*?)\)</script>", html, re.DOTALL
    )
    raw = "".join(json.loads(t)[1] for t in chunks if t.startswith("[1,"))
    rows = json.JSONDecoder().raw_decode(raw[raw.index('[{"hiosId":') :])[0]
    plans = {}
    for row in rows:
        if row["offExchange"] is not False:
            continue
        pid = row["hiosId"]
        if not re.fullmatch(r"\d{5}CO\d{7}", pid) or pid in plans:
            raise ValueError(pid)
        links = row["links"]

        def url(key, links=links, row=row, pid=pid):
            ref = links[key]
            if isinstance(ref, str):
                i = int(re.search(r":rows:(\d+):links:" + key + "$", ref)[1])
                if rows[i]["carrier"] != row["carrier"]:
                    raise ValueError(pid)
                ref = rows[i]["links"][key]
            value = ref["url"]
            if not value.startswith("https://") or (
                key == "drugs" and ref["year"] != 2027
            ):
                raise ValueError(value)
            return value

        costs = row["costs"]

        def dollars(key, costs=costs, pid=pid):
            value = costs[key]
            if type(value) != int or value < 0 or value % 100:
                raise ValueError((pid, key, value))
            return value // 100

        ded = [dollars("deductibleIndividual")]
        maximum = dollars("oopMaxIndividual")
        person = costs["deductibleFamilyPerPerson"]
        family = {
            "ded": [
                [
                    ded[0]
                    if person == "$undefined"
                    else dollars("deductibleFamilyPerPerson"),
                    dollars("deductibleFamily"),
                ]
            ],
            "max": [[maximum, dollars("oopMaxFamily")]],
        }
        if costs["drugDeductibleIndividual"] != "$undefined":
            ded.append(dollars("drugDeductibleIndividual"))
            family["ded"].append([ded[-1], None if ded[-1] else 0])
        benefits = {}
        early = {}
        for key, service in SERVICES.items():
            value = row["copays"][key].replace("$$", "$")
            match = re.fullmatch(
                r"First (?:(\d+) )?visits?: \$(\d+)(?: copay)?(?:, no deductible)?\. After that: (.+)",
                value,
            )
            if match:
                early[service] = [int(match[1] or 1), int(match[2])]
                value = match[3]
            benefits[service] = value.replace(" copay", "").replace(
                "No charge", "No Charge"
            )
        plans[pid] = (
            {
                "id": pid,
                "issuer": row["carrier"],
                "name": row["name"],
                "metal": row["metal"].replace("_", " ").title(),
                "type": row["networkType"],
                "network": links["network"],
                "hsa": row["hsaEligible"],
                "referral": "Check plan",
                "coloradoOption": row["coloradoOption"],
                "benefits": benefits,
                "ded": ded,
                "max": [maximum],
                "family": family,
                "examples": [None] * 3,
                "rates": {},
                "quoteRequired": True,
                "links": {
                    "Benefits summary"
                    if links["sbc"]["perPlan"]
                    else "Find benefits summary": url("sbc"),
                    "Plan contract": url("eoc"),
                    "Find doctors": url("doctors"),
                    "Drug list": url("drugs"),
                },
                **({"initialCopays": early} if early else {}),
            },
            row["counties"],
        )
    if len(plans) != 148:
        raise ValueError("Review Colorado marketplace plan count")
    return plans


def verify_kaiser(cache, plans):
    # Reviewed Plan Provider column on pages 2–3. Retail and mail-order
    # deductibles can differ even for the same tier on the same plan.
    source = Path(__file__).with_name("national_colorado_kaiser.csv")
    remaining = {pid for pid in plans if pid.startswith("21032CO")}
    for row in csv.DictReader(source.read_text().splitlines()):
        pid = row.pop("id")
        remaining.remove(pid)
        plan = plans[pid][0]
        url = plan["links"].pop("Benefits summary")
        path = fetch(cache / "sbc" / (pid + ".pdf"), url)
        if not url.endswith("/" + pid + "-01-en-2027.pdf") or hashlib.sha256(
            path.read_bytes()
        ).hexdigest() != row.pop("sha256"):
            raise ValueError("Review updated Kaiser summary " + url)
        if plan["benefits"]["Generic drugs"] != row["Generic drugs"]:
            raise ValueError("Check Kaiser generic copay " + pid)
        plan["links"]["Summary of benefits"] = url
        plan["benefits"].update(row)
        plan["benefits"]["Eligible preventive care"] = "No Charge"
        if pid[-4:] in {"0033", "0047", "0052", "0072", "0074", "0075"}:
            plan["benefits"]["Primary care"] = "No Charge after deductible"
    if remaining:
        raise ValueError("Missing Kaiser summaries")


# These plans link directly to an Anthem contract with a Schedule of Benefits.
# The separate SBC link opens a search page. Review pages 1–8 on digest change.
ANTHEM_CATASTROPHIC = {
    "76680CO0220030": (
        "031Y",
        "fa86f3cc6bd81fae94790fa200e3b2b96f7ccff355fef512b929cfeee26ecb0d",
    ),
    "76680CO0220062": (
        "035B",
        "45d842f92b88f8dde6e95ac6a54f4bf60ad6780551ee1dd93633e37f7c7900bf",
    ),
}


def anthem_contracts(cache, plans):
    for pid, (code, digest) in ANTHEM_CATASTROPHIC.items():
        p = plans[pid][0]
        url = f"https://eoc.anthem.com/eocdps/{code}IND01012027"
        if (
            p["links"].get("Plan contract") != url
            or p["ded"] != [12000]
            or p["max"] != [12000]
            or p.get("initialCopays") != {"Primary care": [3, 30]}
        ):
            raise ValueError("Review Anthem catastrophic plan " + pid)
        path = fetch(cache / "contracts" / (pid + ".pdf"), url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review Anthem contract " + url)
        p["benefits"]["Eligible preventive care"] = "No Charge"
        for service in (
            "Medical equipment",
            "Outpatient mental health",
            "Inpatient mental health",
            "Inpatient hospital stay",
            "Inpatient physician and surgery fees",
            "Outpatient facility fee",
            "Outpatient surgery professional fee",
            "Imaging",
            "X-rays",
            "Lab tests",
            "Rehabilitative PT and OT",
            "Chiropractic care",
        ):
            p["benefits"][service] = "No Charge after deductible"
        p["limits"] = {
            "Rehabilitative PT and OT": {
                "quantity": 20,
                "unit": "Visit(s) per Year",
                "note": "Separate physical and occupational therapy limits. The estimate counts them together. Exceptions may apply.",
            },
            "Chiropractic care": {
                "quantity": 20,
                "unit": "Visit(s) per Year",
                "note": "Manipulation therapy only",
            },
        }


def verify_retail(cache, plans):
    reviewed = json.loads(
        Path(__file__).with_name("national_colorado_retail.json").read_text()
    )
    expected = {
        pid for pid in plans if pid.startswith(("11555CO", "76680CO", "97879CO"))
    }
    # The two remaining Anthem links lead only to a search form.
    for pid in ANTHEM_CATASTROPHIC:
        if "Find benefits summary" not in plans[pid][0]["links"]:
            raise ValueError("Check new summary for " + pid)
        expected.remove(pid)
    if expected != reviewed.keys():
        raise ValueError("Review Colorado retail plan roster")
    folder = cache / "sbc"
    folder.mkdir(parents=True, exist_ok=True)
    if any(
        not (folder / (pid + "-01.pdf")).exists()
        for pid in reviewed
        if pid.startswith("97879CO")
    ):
        subprocess.run(
            [
                "node",
                Path(__file__).with_name("national_uhc.cjs"),
                "--colorado-summaries",
                folder,
            ],
            check=True,
        )
    for pid, row in reviewed.items():
        plan = plans[pid][0]
        url = plan["links"].pop("Benefits summary")
        united = pid.startswith("97879CO")
        target = (
            f"https://www.uhc.com/ifp/sbc.{pid}-01.en.2027.pdf"
            if united
            else f"{HOST}/plan-docs/2027/sbc/{pid}.pdf"
        )
        if url != target:
            raise ValueError("Check summary link " + pid)
        path = (
            folder / (pid + "-01.pdf")
            if united
            else fetch(folder / (pid + ".pdf"), url)
        )
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError("Review changed Colorado benefits " + url)
        tiers = row["tiers"]
        if len(tiers) != 5 or tiers[1] != plan["benefits"]["Generic drugs"]:
            raise ValueError("Check retail tier schedule " + pid)
        plan["links"]["Summary of benefits"] = url
        if row["level1"]:
            plan["level1Pharmacy"] = True
        for i, charge in enumerate(tiers, 1):
            plan["benefits"][f"Tier {i} drugs"] = charge


def verify_services(cache, plans):
    # Only read documents whose hashes and URLs were verified above. Keep
    # office, freestanding and hospital prices distinct. Empty cells add no rule.
    source = Path(__file__).with_name("national_colorado_services.csv")
    expected = {
        pid
        for pid, (plan, _) in plans.items()
        if pid.startswith(("21032CO", "76680CO", "97879CO", "11555CO"))
        and "Summary of benefits" in plan["links"]
    }
    for row in csv.DictReader(source.read_text().splitlines()):
        pid = row.pop("id")
        expected.remove(pid)
        plan = plans[pid][0]
        path = (
            cache / "sbc" / (pid + ("-01.pdf" if pid.startswith("97879CO") else ".pdf"))
        )
        text = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
        plan["examples"] = examples(" ".join(text.split()))
        for service, charge in row.items():
            if not charge:
                continue
            if service in plan["benefits"] or not re.fullmatch(
                r"(No Charge|\$\d+|\d+%)( after deductible)?", charge
            ):
                raise ValueError((pid, service, charge))
            plan["benefits"][service] = charge
        # The reviewed Kaiser summaries use the same virtual exception for
        # primary and individual outpatient behavioral visits. Exclude HSA
        # designs that say "No charge" only after the deductible.
        if pid.startswith("21032CO") and pid[-4:] not in {
            "0032",
            "0035",
            "0036",
            "0070",
            "0073",
            "0076",
            "0077",
            "0078",
        }:
            provider = "Kaiser Permanente Virtual Care Services"
            plan["virtualCare"] = {"Outpatient mental health": provider}
            if not plan.get("initialCopays"):
                plan["virtualCare"]["Primary care"] = provider
        # Only the urgent care row waives this cost. Other plans explicitly
        # charge copays or coinsurance even with the designated provider.
        if pid.startswith("97879CO") and pid[7:] not in {
            "0380021",
            "0380025",
            "0380029",
            "0420050",
            "0420056",
            "0420062",
            "0440018",
            "0440022",
            "0440027",
        }:
            plan["virtualCare"] = {
                "Urgent care": "a Designated Virtual Network Provider"
            }
        if pid.startswith("97879CO035"):
            plan["designatedNetwork"] = True
    if expected:
        raise ValueError(f"Missing Colorado service review {expected}")


def build(cache):
    plans = directory(fetch(cache / "plans", HOST + "/plans").read_text())
    verify_kaiser(cache, plans)
    verify_retail(cache, plans)
    verify_services(cache, plans)
    anthem_contracts(cache, plans)
    attach(cache / "selecthealth", "CO", (p for p, _ in plans.values()))
    report = fetch(cache / "report.csv", REPORT + ".csv")
    counties = json.loads((US / "CO.json").read_text())
    result = {}
    for row in csv.DictReader(report.read_text().splitlines()):
        county = row["county_fips"]
        local = [p for p, areas in plans.values() if county in areas]
        if (
            county in result
            or len({p["issuer"] for p in local}) != int(row["insurance_companies"])
            or sum(p["coloradoOption"] for p in local)
            != int(row["colorado_option_plans"])
        ):
            raise ValueError("Review Colorado availability in " + county)
        prices = [
            int(Decimal(row[key + "_age40"]) * 100)
            for key in ("cheapest_bronze", "cheapest_silver", "benchmark_silver")
        ]
        if min(prices) <= 0 or prices[1] > prices[2]:
            raise ValueError(county)
        result[county] = {"year": 2027, "reference40": prices, "plans": local}
    if result.keys() != counties.keys() or {
        c for _, areas in plans.values() for c in areas
    } != set(counties):
        raise ValueError("Review Colorado county mapping")
    output = US / "CO27"
    output.mkdir(exist_ok=True)
    for county, data in result.items():
        (output / (county + ".json")).write_text(
            json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n"
        )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
