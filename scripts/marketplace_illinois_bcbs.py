"""BCBSIL 2027 plan-design benefits. Never infer service area or variant eligibility."""

import argparse
import json
import re
import subprocess
import tempfile
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import duckdb

from scripts.marketplace_discovery import category
from scripts.marketplace_illinois import digest, pdf
from scripts.national_illinois import DIGEST as IL_REPORT
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

CACHE = ROOT / "raw/national-coverage/il2027-bcbs"
BASE = "https://www.bcbsil.com/il/documents/individual/"
INDEX = "summary-plan-il-2027.pdf"
CHART = "comparison-chart-combined-plan-il-2027.pdf"
PINS = {
    INDEX: "37ee19d3561e50a47396b50d814ee4a652f2393e058cf8e293f650b00ce53204",
    CHART: "8b877527629336d5b469efd9deffab324500a06d1f6419c7f46d79e0d6ec9c12",
    "brochure-il-2027.pdf": "e8f5eb507e5711d24fd38b8a613957515d42424acac6bf4447402393de152bff",
}
BASE_PLAN = "On-exchange “Base” Plan"


def parse_index(page, urls):
    names = [
        re.split(r"  +", r.strip())
        for r in page.splitlines()
        if "Summary of Benefits" in r
    ]
    for (name, variant, label), url in zip(names, urls, strict=True):
        require(
            label == "Summary of Benefits"
            and url.startswith(BASE + "sbc/2027/")
            and re.fullmatch("sbc-[a-z0-9]+-il-2027.pdf", url.split("/")[-1]),
            "SBC link",
        )
        # The October index misprints Support HSA, also check the SBC title.
        name = (
            name.replace("SM", "")
            .replace("Support HAS", "Support HSA")
            .replace("Bronze- Support", "Bronze - Support")
        )
        if variant.startswith("On-exchange"):
            yield name, variant, url


def index():
    path = CACHE / INDEX
    require(digest(path) == PINS[INDEX], "Review changed index")
    links = defaultdict(list)
    for line in subprocess.check_output(
        ["pdfinfo", "-url", path], text=True
    ).splitlines():
        if "/sbc/2027/" in line:
            number, _, url = line.split()
            links[int(number)].append(url)
    by_name = defaultdict(dict)
    for page, body in enumerate(pdf(path).split("\f"), 1):
        for name, variant, url in parse_index(body, links[page]):
            require(variant not in by_name[name], "Duplicate variant")
            by_name[name][variant] = url
    require(
        len(by_name) == 30 and sum(map(len, by_name.values())) == 110, "Design count"
    )
    return by_name


def fetch(url):
    path = CACHE / url.split("/")[-1]
    side = path.with_suffix(".json")
    if path.is_file():
        rec = json.loads(side.read_bytes())
        require(
            rec["url"] == url and digest(path) == rec["sha256"], "Cached PDF changed"
        )
        return
    time.sleep(1.2)
    rec = {"url": url, "at": datetime.now(UTC).isoformat()}
    status = None
    try:
        with urlopen(url, timeout=25) as response:
            status = response.status
            require(response.url == url and status == 200, "Unexpected response")
            data = response.read(6500001)
            require(
                len(data) <= 6500000 and data.startswith(b"%PDF"), "Unsupported format"
            )
        with reservation(8000000):
            data_directory(CACHE)
            with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
                tmp.write(data)
            path0 = Path(tmp.name)
            rec.update(status=status, sha256=digest(path0), bytes=len(data))
            side.write_text(json.dumps(rec, indent=2))
            path0.rename(path)
    except (OSError, ValueError) as exc:
        if isinstance(exc, HTTPError):
            status = exc.code
        rec.update(status=status, reason=category(status, str(exc)), detail=str(exc))
        with reservation(1000000), (CACHE / "failures.jsonl").open("a") as f:
            print(json.dumps(rec), file=f)
        print(rec, flush=True)
        if rec["reason"] == "access restriction":
            raise


# Column order in the digest-pinned participating-provider comparison PDF.
# None denotes a Signature product sold off exchange.
COLUMNS = [
    ("BlueCare Direct Bronze", ("Secure", "Support", "Classic")),
    ("Blue Choice Preferred Bronze", ("Support", None, "Classic")),
    ("Blue Precision Bronze", ("Support", "Secure", "Classic")),
    ("Blue Choice Preferred Silver", (None, "Champion", "Classic")),
    ("BlueCare Direct Silver", ("Champion", "Classic")),
    ("Blue Precision Silver", ("Champion", None, "Classic")),
    ("MyBlue Plus Silver", ("Champion", None, "Classic")),
    ("Blue Choice Preferred Gold", ("Secure", "Balance", "Classic")),
    ("BlueCare Direct Gold", ("Secure", "Champion", "Classic")),
    ("Blue Precision Gold", ("Champion", "Secure", "Classic")),
    ("MyBlue Plus Gold", ("Secure", "Champion", "Classic")),
]
SERVICES = {
    "primary": "Primary Care Office Visit",
    "specialist": "Specialist Office Visit",
    "urgent": "Urgent Care",
    "emergency": "Emergency Room",
    "inpatient": "Inpatient Hospital Services",
    "diagnostic": "X-Rays and Diagnostic Imaging",
    "advanced_imaging": "Imaging (CT/PET Scans/MRIs)",
}
LIMITS = ("deductible_individual", "deductible_family", "oop_individual", "oop_family")


def money(amount):
    return int(amount.replace(",", "")) * 100


def share(value):
    if value == "No Charge":
        return {"copay_cents": 0}
    if value.startswith("$"):
        return {"copay_cents": money(value[1:].split()[0])}
    require(
        re.fullmatch("[0-9]+%", value) and int(value[:-1]) <= 100, "Invalid percentage"
    )
    return {"coinsurance_percent": int(value[:-1])}


def chart_rows(pages, names):
    mapped = {}
    for page, (prefix, designs) in enumerate(COLUMNS, 1):
        body = pages[page - 1]
        header = body.split("Deductible")[0]
        require(
            prefix in header and all((d or "Signature") in header for d in designs),
            "Chart headers",
        )
        limits = re.findall(r"Individual \$([\d,]+) / Family \$([\d,]+)", body)
        require(len(limits) == 2 * len(designs), "Chart limits")
        rows = {}
        for key, title in SERVICES.items():
            (line,) = [l for l in body.splitlines() if title in l]
            values = re.split(r"  +", line.split(title)[1].strip())
            require(len(values) == len(designs), "Chart shares")
            rows[key] = values
        for i, design in enumerate(designs):
            if design is None:
                continue
            (name,) = [n for n in names if n.startswith(prefix) and design in n]
            require(name not in mapped, "Duplicate chart design")
            mapped[name] = {
                "page": page,
                "limits": list(map(money, limits[i] + limits[i + len(designs)])),
                "services": {k: share(v[i]) for k, v in rows.items()},
            }
    return mapped


def parse_sbc(name, variant, url, text):
    pages = text.split("\f")
    header = pages[0]
    title = " ".join(
        header.split("Company:")[-1].split("The Summary")[0].replace("℠", "").split()
    )
    require(
        title == name and "Coverage Period: 01/01/2027 – 12/31/2027" in header,
        "Wrong title or term",
    )
    (plan_type,) = re.findall(r"Plan Type: (PPO|HMO|POS)", header)
    (policy,) = re.findall(
        r"https://www.bcbsil.com/il/documents/individual/bb/2027/\w+.pdf", header
    )
    code = url.split("/")[-1].split("-")[1]
    require(policy.endswith("/bb_" + code + "_il_2027.pdf"), "Booklet crosswalk")
    require(
        code[2]
        == {
            BASE_PLAN: "s",
            "On-exchange AI/AN Zero Plan": "2",
            "On-exchange AI/AN Limited Plan": "3",
            "On-exchange 73% AV CSR Plan": "4",
            "On-exchange 87% AV CSR Plan": "5",
            "On-exchange 94% AV CSR Plan": "6",
        }[variant],
        "Plan variance",
    )
    identity = {
        "name": name,
        "variant": variant,
        "sbc": url,
        "booklet": policy,
        "type": plan_type,
        "directory_links": sorted(
            set(re.findall(r"www.bcbsil.com/[a-z]+(?:hmo|ppo|plus|direct)", header))
        ),
        "formulary_links": sorted(
            set(re.findall(r"www.bcbsil.com/rx27h?/[46]T", text))
        ),
    }
    if "AI/AN" in variant:
        require("Indian Health Care" in text, "Missing special tier")
        return dict(identity, scope="document only")
    amounts = re.findall(r"(Individual|Family): Participating \$([\d,]+)", header)
    if len(amounts) == 2 and re.search(
        r"What is the overall\s+\$0\s+See the Common Medical Events", header
    ):
        amounts = [("Individual", "0"), ("Family", "0"), *amounts]
    require(
        [k for k, _ in amounts] == ["Individual", "Family"] * 2,
        "Review deductible layout",
    )
    limits = [money(n) for _, n in amounts]
    require(
        0 <= limits[0] <= limits[1] <= limits[3]
        and limits[0] <= limits[2] <= limits[3],
        "Limits",
    )
    visits = pages[1].split("least)")[1].split("Preventive")[0]
    require(
        "Primary care visit" in visits and "Specialist visit" in visits, "Visit rows"
    )
    charges = " ".join(line[60:89] for line in visits.splitlines()[1:])
    cost = re.findall(r"\$\d+|No Charge|\d+%", charges)
    if "Security" in name:
        require(
            cost == ["$20", "No Charge", "No Charge"] and "First 3 visits" in visits,
            "Security visit limits",
        )
        primary = {
            "first_three_combined_office_or_virtual_cents": 2000,
            "after_deductible_cents": 0,
        }
        specialist = {"after_deductible_cents": 0}
    else:
        primary, specialist = map(share, cost)
        if "No Charge after deductible" in charges:
            require(cost[0] == "No Charge" and cost[1] == "50%", "Deductible exception")
            primary = {"coinsurance_percent": 0}
    return {
        **identity,
        "scope": "participating design highlights",
        "limits_cents": dict(zip(LIMITS, limits, strict=True)),
        "services": {"primary": primary, "specialist": specialist},
    }


def build():
    for name, h in PINS.items():
        require(digest(CACHE / name) == h, "Issuer source drift")
    docs = index()
    chart = chart_rows(pdf(CACHE / CHART).split("\f"), docs)
    benefits = []
    links = []
    for name, variants in docs.items():
        for variant, url in variants.items():
            active = "AI/AN" not in variant
            links.append(
                {
                    "name": name,
                    "variant": variant,
                    "url": url,
                    "terms_extracted": active,
                }
            )
            path = CACHE / url.split("/")[-1]
            rec = json.loads(path.with_suffix(".json").read_bytes())
            require(
                rec["url"] == url and rec["sha256"] == digest(path), "Document drift"
            )
            row = parse_sbc(name, variant, url, pdf(path))
            row.update(sha256=rec["sha256"], retrieved_at=rec["at"])
            if variant == BASE_PLAN and "Security" not in name:
                ref = chart[name]
                require(
                    ref["limits"] == list(row["limits_cents"].values()),
                    "SBC and chart limits disagree",
                )
                require(
                    all(ref["services"][k] == v for k, v in row["services"].items()),
                    f"Visit shares disagree {name}",
                )
                row.update(chart_page=ref["page"], services=ref["services"])
            links[-1].update(row)
            if active:
                benefits.append(row)
    return benefits, links


INPUTS = {
    "catalog.json": "a19ab05ca005b379b81fc72f59fe11d4f51d83e6a269e2363a1a815fcffd1356",
    "initial_rates.parquet": "fa4a3450e06a09c59b5d71eaba351f16e43d4931e5fb4306920537c50943a264",
    "references.json": "f93941ecab9ef4c19683ea09182d192f02013cb5acc7e3c93cd565f600a69469",
}


def candidates(prior, benefits):
    for f, h in INPUTS.items():
        require(digest(prior / f) == h, "Earlier IL audit drift")
    state = ROOT / "raw/national-coverage/il2027/analysis.pdf"
    require(digest(state) == IL_REPORT, "Changed state analysis")
    coverage = pdf(state).split("\f")[8]
    by_type = [r for r in coverage.splitlines() if "Rating Area " in r]
    require(
        len(by_type) == 13 and all(r[54:64].strip() == "Full" for r in by_type),
        "PPO scope",
    )
    guide = pdf(CACHE / "brochure-il-2027.pdf")
    require(
        "Coverage in all 102 counties in" in guide
        and "counties: Cook, DuPage, Kane," in guide
        and "Kankakee and Will" in guide,
        "Review product geography",
    )
    catalog = json.loads((prior / "catalog.json").read_bytes())
    refs = json.loads((prior / "references.json").read_bytes())
    applicable = {
        (r["county"], r["exact_ids"][0]): r
        for r in refs
        if r["page"] in (14, 16, 20)
        and r["issuer"] == "HCSC"
        and len(r["exact_ids"]) == 1
    }
    counties = json.loads(Path("site/us/data/IL.json").read_bytes())
    designs = {x["name"]: x for x in benefits if x["variant"] == BASE_PLAN}
    matched = []
    leads = []
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db:
        schedules = db.execute(
            """select hios_id,area,count(distinct age_band),max(monthly_cents) filter(age_band='21')
          from read_parquet(?) where starts_with(hios_id,'36096IL') and basis='initial_filing' group by all order by 1""",
            [str(prior / "initial_rates.parquet")],
        ).fetchall()
    for pid, area, n, rate in schedules:
        plan = catalog[pid]
        name = plan["name"]
        base = designs[name]
        require(
            n == 51
            and plan["year"] == "2027"
            and plan["company"] == "Blue Cross Blue Shield of Illinois"
            and (
                plan["metal"] in name
                or plan["metal"] == "Catastrophic"
                and "Security" in name
            ),
            "Filing identity",
        )
        row = {
            "hios_id": pid,
            "name": name,
            "area": area,
            "metal": plan["metal"],
            "type": base["type"],
            "base_sbc": base["sbc"],
            "basis": "issuer design by exact filed name",
            "effective": "2027-01-01",
            "expires": "2027-12-31",
        }
        matched.append(row)
        for county, (title, region, *_) in counties.items():
            if area != region or base["type"] == "HMO":
                continue
            if base["type"] == "POS" and title not in {
                "Cook County",
                "DuPage County",
                "Kane County",
                "Kankakee County",
                "Will County",
            }:
                continue
            evidence = applicable.get((county, pid))
            if evidence:
                require(
                    evidence["area"] == region
                    and evidence["monthly_cents"] == rate
                    and evidence["metal"] == plan["metal"],
                    "Reference drift",
                )
            leads.append(
                dict(
                    row,
                    county=county,
                    age21_initial_cents=rate,
                    proof_page=evidence["page"] if evidence else None,
                    availability="issuer product and rating area only",
                    zip_verified=False,
                )
            )
    require(
        len(matched) == len({r["hios_id"] for r in matched}) == 194
        and set(designs) == {r["name"] for r in matched},
        "Plan universe",
    )
    require(
        Counter(r["type"] for r in leads) == {"PPO": 816, "POS": 30},
        "Geographic lead count",
    )
    return matched, leads


def run(prior, download=False):
    if download:
        for name, h in PINS.items():
            fetch(BASE + ("var/2027/" if name == CHART else "") + name)
            require(digest(CACHE / name) == h, "Review changed source")
        for variants in index().values():
            for url in variants.values():
                fetch(url)
    benefits, links = build()
    matched, leads = candidates(prior, benefits)
    sources = [
        json.loads((CACHE / name).with_suffix(".json").read_bytes()) for name in PINS
    ]
    summary = {
        "plans_by_name": len(matched),
        "variants_with_terms": len(benefits),
        "documents_checked": len(links),
        "chart_checks": sum("chart_page" in r for r in benefits),
        "provisional_county_leads": len(leads),
        "age21_minimum_agreements": sum(bool(r["proof_page"]) for r in leads),
        "verified_county_offerings_added": 0,
    }
    print(summary, flush=True)
    with reservation(20000000):
        stage = data_directory(ROOT / "staging/national-coverage")
        out = Path(tempfile.mkdtemp(prefix="il-bcbs-", dir=stage))
        for key, values in [
            ("benefits", benefits),
            ("documents", links),
            ("filings", matched),
            ("county_leads", leads),
        ]:
            (out / (key + ".json")).write_text(
                json.dumps(values, indent=2, sort_keys=True) + "\n"
            )
        report = {
            "summary": summary,
            "issuer_sources": sources,
            "prior": str(prior),
            "inputs": INPUTS,
            "state_analysis": IL_REPORT,
            "county_areas": digest(Path("site/us/data/IL.json")),
            "files": {f.name: digest(f) for f in out.glob("*.json")},
            "scope": "Participating design highlights only. Initial rates and county leads require final exchange and ZIP checks. No tax credit or patient cost calculation.",
        }
        (out / "audit.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n"
        )
        print(out, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("prior", type=Path)
    parser.add_argument("--download", action="store_true")
    run(**vars(parser.parse_args()))
