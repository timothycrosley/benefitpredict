"""Verified on-exchange Select Health summaries from the 2027 plan directory."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

if __package__:
    from .national_sbc import examples, fetch
else:
    from national_sbc import examples, fetch

DOCUMENTS = json.loads(Path(__file__).with_suffix(".json").read_text())
SERVICES = {
    "Primary care": "Primary Care Provider (PCP)",
    "Specialist": "Specialist/Secondary Care Provider",
    "Eligible preventive care": "Other Preventive Services",
    "Emergency room": "Emergency Room",
    "Urgent care": "Urgent Care Facilities",
    "Outpatient facility fee": "Outpatient Facility and Ambulatory Surgical",
    "Lab tests": "Diagnostic Tests: Laboratory",
    "X-rays": "Diagnostic Tests: Xrays",
    "Imaging": "Diagnostic Tests: Major",
    "Outpatient mental health": "Office Visits",
    "Medical equipment": "Durable Medical Equipment",
    "Rehabilitative PT and OT": "Outpatient Rehab Therapy:",
}


def cost(raw):
    m = re.fullmatch(
        r"(Covered 100%|\$[0-9,]+|[0-9]+%)( after (?:pharmacy )?Deductible)?", raw
    )
    if not m:
        raise ValueError(raw)
    amount = "No Charge" if m[1] in ("Covered 100%", "$0") else m[1].replace(",", "")
    return amount + (" after deductible" if m[2] else "")


def dollars(s):
    if not re.fullmatch(r"\$[0-9,]+(?:/\$[0-9,]+)?", s):
        raise ValueError(s)
    return [int(v[1:].replace(",", "")) for v in s.split("/")]


def parse(key, mps, sbc):
    state = key[5:7]
    for text in [sbc, mps]:
        if (
            set(re.findall(r"\d{5}[A-Z]{2}\d{7}-\d\d", text)) != {key}
            or "01/01/2027" not in text
        ):
            raise ValueError(key)
    # Layout columns are service, in-network charge, then out-of-network.
    rows = [re.split(r" {2,}", line.strip()) for line in mps.splitlines()]

    def lookup(prefix, exact=False):
        return next(
            row[1]
            for row in rows
            if len(row) > 1
            and (row[0] == prefix if exact else row[0].startswith(prefix))
        )

    ded = dollars(lookup("Deductible", True))
    limit = dollars(lookup("Out-of-Pocket Maximum", True))
    group = [dollars(lookup("Out-of-Pocket Maximum - per person/family"))]
    if state == "CO" and not any(
        r[0].startswith("Deductible - per person") for r in rows
    ):
        single, family = [dollars(r[1])[0] for r in rows[:16] if r[0] == "Deductible"]
        if single != ded[0] or "overall family deductible must be met" not in sbc:
            raise ValueError(key)
        gd = [[family, family]]
    else:
        gd = [dollars(lookup("Deductible - per person/family"))]
    rx = (
        "Combined with medical"
        if (
            (state == "ID" and ded == [8700] and "HDHP POS" in sbc)
            or (
                state == "CO"
                and ded == [2200]
                and "overall family deductible must be met" in sbc
            )
        )
        else lookup("Prescription Drug Deductible")
    )
    if rx != "Combined with medical":
        amounts = dollars(rx)
        if amounts[0]:
            ded.append(amounts[0])
            gd.append(amounts if len(amounts) == 2 else [amounts[0], None])
    extra = {}
    if (
        "$50 Copay for first 3 PCP office visits, then covered Not Covered 100% after Deductible"
        in " ".join(mps.split())
    ):
        extra["initialCopays"] = {"Primary care": [3, 50]}
        for r in rows:
            if (
                len(r) > 1
                and r[1] == "$50 Copay for first 3 PCP office visits, then covered"
            ):
                r[1] = "Covered 100% after Deductible"
    services = {
        name: cost(lookup(prefix, name == "Outpatient mental health"))
        for name, prefix in SERVICES.items()
    }
    pcp = [
        r[1]
        for r in rows
        if r[0].startswith("Primary Care Provider (PCP)") and "Virtual" in r[0]
    ]
    services["Virtual care"] = cost(pcp[0])
    # The four introductory PCP schedules split a virtual mental health
    # qualifier across lines. Keep the office rule without implying savings.
    if "initialCopays" not in extra:
        services["Virtual mental health"] = cost(lookup("Virtual Office Visits"))
    if "30-day supply for covered medications" not in mps:
        raise ValueError(key)
    tiers = []
    for row in rows:
        if re.match(r"Tier [1-6]\b", row[0]):
            tier = int(row[0][5])
            if tier == 1 and tiers:
                break
            tiers.append(tier)
            services[f"Tier {tier} drugs"] = cost(row[1])
    if tiers not in [list(range(1, 6)), list(range(1, 7))]:
        raise ValueError(tiers)
    offers = {}
    if services["Virtual care"] == "No Charge":
        offers["Primary care"] = "an in-network primary care provider"
    if services.get("Virtual mental health") == "No Charge":
        offers["Outpatient mental health"] = (
            "an eligible in-network mental health provider"
        )
    if lookup("Intermountain Connect Care") == "Covered 100%":
        offers["Urgent care"] = "Intermountain Connect Care"
    extra["virtualCare"] = offers
    referral = re.search(r"Do you need a referral to[^\n]*\n\s*(Yes|No)\.", sbc)[1]
    return dict(
        **extra,
        ded=ded,
        max=limit,
        family={"ded": gd, "max": group},
        benefits=services,
        examples=examples(" ".join(sbc.split())),
        referral=referral,
        type=re.search(r"Plan Type: *([^\n]+)", sbc)[1].strip(),
        name=" ".join(mps.splitlines()[1].split()),
    )


def read(cache, key):
    product, *hashes = DOCUMENTS[key]
    texts = []
    links = []
    for kind, suffix, digest in zip(
        ("mps", "sbc"), ("GGGG", "SSSS"), hashes, strict=True
    ):
        url = f"https://selecthealth.org/files/{kind}/{product}_20270101_GGGGGGGG_GGGG_{suffix}.pdf"
        path = fetch(cache / (product + kind + ".pdf"), url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review Select Health document " + url)
        texts.append(
            subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
        )
        links.append(url)
    if product not in texts[0].splitlines()[0]:
        raise ValueError(product)
    data = parse(key, *texts)
    data.update(summary=links[1], payment=links[0])
    return data


def attach(cache, state, plans):
    """Join on-exchange schedules only after matching state, year and version."""
    remaining = {key for key in DOCUMENTS if key[5:7] == state}
    bases = {}
    for key in sorted(remaining):
        if not key.endswith("-01"):
            continue
        data = read(cache, key)
        match = data["name"] if state == "ID" else key[:14]
        if match in bases:
            raise ValueError(match)
        bases[match] = (key, data)
    for plan in plans:
        if plan["issuer"] not in ("SelectHealth", "Select Health"):
            continue
        key, base = bases[plan["name"] if state == "ID" else plan["id"]]
        remaining.remove(key)
        title = base.pop("name")
        # The Colorado directory omits this marketing suffix on two plans.
        if title not in (plan["name"], plan["name"] + " HSA Eligible"):
            raise ValueError(key)
        if state != "ID" and plan["ded"][0] != base["ded"][0]:
            raise ValueError(key)
        if state == "NV" and plan["ded"] != base["ded"]:
            raise ValueError(key)
        links = plan["links"]
        if state == "ID":
            plan["previousId"] = plan["id"]
            plan.update(id=key[:14], localId=False)
        if state == "NV":
            plan["network"] = title.split()[0]
        links.pop("Benefits summary", None)
        links["Summary of benefits"] = base.pop("summary")
        links["Member payment summary"] = base.pop("payment")
        if state != "CO":
            links["Drug list"] = (
                f"https://selecthealth.rxeob.com/mdb_sh/public/router?account=rxc_t6_{state.lower()}_ds_27"
            )
        n = 6 if "Tier 6 drugs" in base["benefits"] else 5
        if f"rxc_t{n}_{state.lower()}_ds_27" not in links["Drug list"]:
            raise ValueError(key)
        plan.update(base)
        if plan["metal"] == "Silver":
            plan.pop("unverifiedCSR", None)
            plan["variants"] = {}
            for suffix in ("04", "05", "06"):
                variant = key[:15] + suffix
                remaining.remove(variant)
                reduced = read(cache, variant)
                if not reduced.pop("name").startswith(title + " - "):
                    raise ValueError(variant)
                plan["variants"][suffix] = {**reduced, "hsa": False}
    if remaining:
        raise ValueError(remaining)
