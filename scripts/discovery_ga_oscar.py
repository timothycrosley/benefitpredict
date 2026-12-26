"""Offline Georgia Access + Oscar individual 2027 evidence. No provider or rate reads."""

import csv
import hashlib
import html
import io
import json
import re
from collections import defaultdict
from compression import zstd
from pathlib import Path

import pdfplumber

from scripts.discovery_rates import digest, require
from scripts.discovery_va import BROKERS, CDN, FORMS, INDEX, INDEX_SHA
from scripts.national_georgia import BASE, FILES
from scripts.wa_storage import ROOT

OUT = Path("build/discovery-ga-oscar")
RAW = ROOT / "raw/parity20/59798SC-69d8ea48cbf01dd7"
BROKER = Path("build/discovery-va/oscar.html")
BROKER_SHA = "0be5a0c369c090e82b94719f6e42e85bb7e3d8af42bed43c9862064d3b8d66a8"
STATE = {
    "plan-attributes": "660976bbcc293f523ad4c9accaf076c8edfe32bcd6a5bf41b0691342e9336751",
    "service-area": "f07312e1191dbd7b6d780690b1f61dd3ed25213835cf3a5277e149bfc2ce661e",
    "benefits-and-cost-sharing": "c5888113c30420afc99a8910032eb1d5c24dc0cc87278741eaffbc6c6920d266",
    "network": "48a366f3d6307058b6328b4c309dfd52f53a0967892b6cbf2fbaf243e3eae721",
}
RESOURCES = {
    "forms.html": "044556762c1fa45615a9b62ef90f23e8d964fead6afc3407b70ca6f53e20a0fa",
    "eoc.pdf": "80e234b713f68b4d4b3b47faddbecd7de1a8fb135e6507b618d0eaf756ffcff7",
    "0050.pdf": "0b89a8251072abb04c347f86abbe8cc184747388e7a228723a3974f7c961fe1f",
    "0056.pdf": "061049ee88b6b8de2e6da6b58470cfaf8143d9b3599f0c7230e09b784e071afe",
    "0139.pdf": "15a6e7c3c491af9ded3929d9a321d4cbf6fec61ea12a81db0aa0de3a6ea2c491",
    "0092.pdf": "ea7fdd738e7b40f84786b99388463f2770ad8c051b5bf278b8e5778046d1f820",
    "13f7cdddddec212034cdb8ad0a41c6866c64562c.pdf": "7adb0118562637fd08c0fb858554534b02f920eae12b67b3c40fff510d3689e1",
    "28bdc67f654bea06f0840e3c5320d30bc9f54b82.pdf": "a732c54f4fd48bf84cd60ef655cd24fd4bd5b000c5c79ac19fce166d68516e99",
    "a6f6c2dc0e5cebbbba9b1f664baf6cd9f9a7bab0.pdf": "4e796bf101a766d271e6dcb0c50efbc5a90e09300a4a7ad40d11a9fc7c67eeee",
    "f81da6fee5b1c44967a0f93917244bef8028484d.pdf": "5966b10f2774b17f3a67f1dca77c365a6fcf59e868fe215526f91e4228fb711d",
}
ROUTES = {
    "GAN001": ("065", "GAS001", "Individual Georgia HMO Open Access", 24, 92, 6),
    "GAN002": ("063", "GAS002", "Individual Georgia HMO Guided Care", 21, 3, 3),
    "GAN003": ("082", "GAS004", "Georgia Premier Access", 17, 16, 10),
}
PRODUCT = "58081GA001"


def state(k):
    sha = STATE[k]
    if k == "network":
        raw = (OUT / "networks.csv").read_bytes()
    else:
        with zstd.open(
            ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst"), "rb"
        ) as f:
            raw = f.read(20_000_000)
    require(hashlib.sha256(raw).hexdigest() == sha, "State revision")
    rows = [
        r
        for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        if r["IssuerId"] == "58081"
    ]
    require(
        all(
            r["BusinessYear"] == "2027"
            and r["StateCode"] == "GA"
            and r["SourceName"] == "SERFF"
            and r.get("MarketCoverage", "Individual") == "Individual"
            and r.get("DentalOnlyPlan", "No") == "No"
            for r in rows
        ),
        "Scope",
    )
    return rows


def locations(r):
    z = r["ZipCodes"].split(",") if r["ZipCodes"] else []
    require(
        (r["PartialCounty"], bool(z)) in [("Yes", True), ("No", False)]
        and len(set(z)) == len(z)
        and all(re.fullmatch("[0-9]{5}", v) for v in z),
        "ZIP scope",
    )
    return sorted(z)


def market(forms, url):
    require(url in forms, "SBC missing")
    i = forms.index(url)
    end = forms.rindex("</h3>", 0, i)
    require(
        "On Exchange Summary of Benefits and Coverage (SBC)" in forms[end:i],
        "Exchange conflict",
    )
    return html.unescape(forms[forms.rindex(">", 0, end) + 1 : end]).replace("á", "a")


def hospital_matrix(path):
    # Distinctive final stroke of each checkmark in the three columns.
    out = []
    with pdfplumber.open(path) as pdf:
        require(len(pdf.pages) == 10, "Overview revision")
        for p in pdf.pages[1:9]:
            words = p.extract_words()
            require(
                [w["text"] for w in words if w["x0"] > 280 and 153 < w["top"] < 156]
                == ["Gwinnett", "Clinic", "HMO", "Open", "Access", "Premier", "Access"],
                "Network headings",
            )
            checks = defaultdict(set)
            for x in p.curves:
                if (
                    x["x0"] > 270
                    and 6.8 < x["width"] < 7.5
                    and 7.5 < x["height"] < 8.5
                    and 190 < x["top"] < 740
                ):
                    checks[round(x["top"])].add(
                        {326: "063", 430: "065", 534: "082"}[round(x["x0"])]
                    )
            for y, tags in sorted(checks.items()):
                name = " ".join(
                    w["text"]
                    for w in words
                    if w["x0"] < 270 and abs(y - 3 - w["top"]) < 4
                )
                require(name and "065" in tags, "Unresolved row")
                out.append([p.page_number, y, name, sorted(tags)])
            p.close()
    return out


def run():
    require(
        digest(BROKER) == BROKER_SHA and digest(RAW) == INDEX_SHA, "Retained sources"
    )
    broker = BROKER.read_text()
    forms = (OUT / "forms.html").read_text()
    sources = {BASE + FILES[k]: v for k, v in STATE.items()}
    sources.update({INDEX: INDEX_SHA, BROKERS: BROKER_SHA})
    for name, sha in RESOURCES.items():
        require(digest(OUT / name) == sha, "Public file changed " + name)
        if name == "forms.html":
            url = "https://www.hioscar.com/forms/2027/ga"
        elif len(name) > 40:
            url = CDN + name
            require(url in broker, "Issuer grid")
        else:
            url = (
                FORMS
                + "GA/"
                + (
                    "eoc/GA_IVLStandard_OnEx_2027.pdf"
                    if name == "eoc.pdf"
                    else "sbc/2027_" + PRODUCT + name[:4] + "01.pdf"
                )
            )
            require(url in forms, "Issuer link")
        sources[url] = sha
    links = {}
    toc = json.loads(RAW.read_bytes())
    for g in toc["reporting_structure"]:
        for p in g["reporting_plans"]:
            if p["plan_id"] != PRODUCT or p["plan_market_type"] != "individual":
                continue
            for x in g.get("in_network_files", []):
                if x["description"] == "Oscar Health Insurance":
                    tag = re.search(
                        r"/20261201-oscar-(\d{3})-in-network.json$", x["location"]
                    )[1]
                    require(tag not in links, "Duplicate medical file")
                    links[tag] = [p["plan_name"], x["location"]]
    require(links.keys() == {"063", "065"}, "Unreviewed network")
    nets = {}
    for r in state("network"):
        tag, area, name, *_ = ROUTES[r["NetworkId"]]
        require(
            r["NetworkURL"]
            == f"https://www.hioscar.com/search/?networkId={tag}&year=2027"
            and name == r["NetworkName"],
            "Network URL",
        )
        nets[tag] = {
            "name": name,
            "network": r["NetworkId"],
            "area": area,
            "url": r["NetworkURL"],
            "medical": links.get(tag),
            "counties": {},
        }
    for r in state("service-area"):
        (record,) = [v for v in nets.values() if v["area"] == r["ServiceAreaId"]]
        require(r["County"] not in record["counties"], "Ambiguous county")
        record["counties"][r["County"]] = locations(r)
    plans = {}
    rows = state("plan-attributes")
    for r in rows:
        v = r["PlanId"]
        if not v.endswith("-01"):
            continue
        pid = v[:14]
        tag, area, *_ = ROUTES[r["NetworkId"]]
        url = r["URLForSummaryofBenefitsCoverage"]
        require(
            v == pid + "-01"
            and pid[:10] == r["HIOSProductId"] == PRODUCT
            and area == r["ServiceAreaId"]
            and r["PlanType"] == "HMO"
            and r["QHPNonQHPTypeId"] == "Both"
            and r["PlanEffectiveDate"] == "2027-01-01"
            and r["PlanExpirationDate"] == "2027-12-31"
            and r["MultipleInNetworkTiers"] == "Yes"
            and r["FirstTierUtilization"] == "44%"
            and r["SecondTierUtilization"] == "56%"
            and r["IsReferralRequiredForSpecialist"] == "No"
            and url.endswith(pid + "01.pdf")
            and market(forms, url) == r["PlanMarketingName"],
            "Identity",
        )
        plans[pid] = {"network_tag": tag, "name": r["PlanMarketingName"], "sbc": url}
    for tag, area, name, n, count, partial in ROUTES.values():
        places = nets[tag]["counties"]
        require(
            sum(p["network_tag"] == tag for p in plans.values()) == n
            and len(places) == count
            and sum(bool(z) for z in places.values()) == partial,
            "Roster",
        )
    for r in rows:
        tag, area, *_ = ROUTES[r["NetworkId"]]
        require(
            plans[r["PlanId"][:14]]["network_tag"] == tag
            and r["ServiceAreaId"] == area
            and r["MultipleInNetworkTiers"] == "Yes"
            and r["FirstTierUtilization"] == "44%"
            and r["SecondTierUtilization"] == "56%",
            "Variant divergence",
        )
    benefits = state("benefits-and-cost-sharing")
    byplan = defaultdict(list)
    for r in benefits:
        byplan[r["PlanId"]].append(r)
    require(
        len(byplan) == len(rows) == 258 and set(byplan) == {r["PlanId"] for r in rows},
        "Variants",
    )
    for key, items in byplan.items():
        second = [
            x["BenefitName"]
            for x in items
            if any(
                x[k] not in ("", "Not Applicable")
                for k in ["CopayInnTier2", "CoinsInnTier2"]
            )
        ]
        require(
            len(items) == 67 and second == ["Generic Drugs"],
            "Medical tier needs review",
        )
        if key.endswith("-01"):
            info = plans[key[:14]]
            exc = sorted(
                r["BenefitName"] for r in items if "Gwinnett" in r["Explanation"]
            )
            expected = (
                []
                if info["network_tag"] != "063"
                else ["Primary Care Visit to Treat an Injury or Illness"]
                + ([] if key.endswith("0139-01") else ["Specialist Visit"])
            )
            require(expected == exc, "Clinic benefits changed")
            info["state_gwinnett_exception"] = exc
    matrix = hospital_matrix(OUT / "f81da6fee5b1c44967a0f93917244bef8028484d.pdf")
    require(
        [sum(tag in r[3] for r in matrix) for tag in ("063", "065", "082")]
        == [10, 68, 20],
        "Matrix changed",
    )
    with pdfplumber.open(OUT / "0139.pdf") as pdf:
        wording = " ".join(pdf.pages[1].extract_text().split())
        require(
            "58081GA0010139-01" in wording
            and "In-person Specialist services provided by Gwinnett" in wording
            and "Clinic providers are covered in full." in wording,
            "Check 0139 exception",
        )
    return {
        "date": "2026-12-25",
        "state_sources": sources,
        "routes": nets,
        "plans": plans,
        "hospitals_page_y_name_tags": matrix,
        "tier_flags": "All -01 MultipleInNetworkTiers Yes, 44%/56%. Only Generic Drugs has substantive second-tier copay or coinsurance in all 258 variants. Do not infer provider tier from PREFERRED.",
        "scope": "Empty county list of ZIPs = whole county. Nonempty = only listed ZIPs in that county. Eligibility never assigns provider geography. All medical disclosure links inferred. 082 excluded. Hospital checks establish named networks only.",
        "exception": "0139-01 page 2 issuer adds full coverage for in-person Gwinnett Clinic specialist visits omitted in state BENCS. Hold individual liability.",
        "direct_added": 0,
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
