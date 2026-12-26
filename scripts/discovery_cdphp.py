"""Private NY CDPHP 2027 scope proof. No changes to listings, prices or production."""

import json
import re
import subprocess
from pathlib import Path
from zipfile import ZipFile

from scripts.discovery_continuity import unique
from scripts.discovery_ky import rows
from scripts.discovery_rates import digest, require

ROOT = Path("build/discovery-cdphp")
SITE = Path("site/us/data")
ARCHIVE = Path("/mnt/benefitpredict/raw/national-discovery/2026-10-20-synthesis.zip")
SOURCES = {
    "contracts": {
        "url": "https://www.cdphp.com/contracts/individual-contracts-2027",
        "sha256": "08fdc565e4a8aa9b5a1db187d0250b1cde991bafdc0b3510ce92364208c41811",
    },
    "shopping": {
        "url": "https://www.cdphp.com/members/health-plan/individual-insurance-plans/how-to-buy",
        "sha256": "f2010371a02f7b2cfc9b92ab7d7f462959ba5faedbcdcf90f62898d717368a04",
    },
    "office": {
        "url": "https://www.cdphp.com/members/use-your-benefits/find-a-doctor",
        "sha256": "3397f04b04d0fd3b5bac56b163f946b18f3db38e404af72cd3c927bea0f83023",
    },
    "pricing": {
        "url": "https://www.cdphp.com/interoperability/machine-readable-pricing-data-files",
        "sha256": "ad98742aece8c925938525b800e22cde5c314dbea0f16b8d0e0cd93a49db7818",
    },
    "f0": {
        "url": "https://www.cdphp.com/-/media/files/exchange/contracts/individual-2027/catastrophic/catastrophic-hdhmo-50.pdf",
        "sha256": "1e4df2ee4edbea231323e52c18d0ba9e1393abcaccff221ee328be81fd12ba39",
    },
    "f1": {
        "url": "https://www.cdphp.com/-/media/files/exchange/contracts/individual-2027/child-only/child-only-hdhmo-60.pdf",
        "sha256": "b74a4267ae6ed408eca3cfb703772c67249a385ea0644fd23b6a12dfbf9da3fc",
    },
    "f2": {
        "url": "https://www.cdphp.com/-/media/files/exchange/contracts/individual-2027/child-only/child-only-hmo-standard-10.pdf",
        "sha256": "497aa688270d2d1218a724e887bcb2a9a378b856c3cd9927b90e267618dc02bd",
    },
    "f3": {
        "url": "https://www.cdphp.com/-/media/files/exchange/contracts/individual-2027/child-only/child-only-hmo-standard-20-30.pdf",
        "sha256": "3617b88fffb9f8c4873a1dad9ecddfdb3396493e972c574996831c3352751dba",
    },
    "f4": {
        "url": "https://www.cdphp.com/-/media/files/exchange/contracts/individual-2027/hdhmo/hdhmo-hsa-qualified-33-35-44-45.pdf",
        "sha256": "0d84924d7ce2fff706e85b3ec0381a679db895283f411ab609ceda716cca5925",
    },
    "f5": {
        "url": "https://www.cdphp.com/-/media/files/exchange/contracts/individual-2027/hdhmo/hdhmo-standard-60.pdf",
        "sha256": "71cf7408b6938a80e4414e1bb501c5bb0f70eaccb99e3404c3855550a1d96d10",
    },
    "f6": {
        "url": "https://www.cdphp.com/-/media/files/exchange/contracts/individual-2027/hmo/hmo-copayment-20-30.pdf",
        "sha256": "150ae1bc23f43e29d4475a61d630c3ec8259eabfae69461d61dbe41d5622126d",
    },
    "f7": {
        "url": "https://www.cdphp.com/-/media/files/exchange/contracts/individual-2027/hmo/hmo-copayment-non-standard-13.pdf",
        "sha256": "6c6e42fc43d56b3b9b617da685f2e159be74cc2a927658f7485e47b30c625b98",
    },
    "f8": {
        "url": "https://www.cdphp.com/-/media/files/exchange/contracts/individual-2027/hmo/hmo-copayment-nonstandard-14-24.pdf",
        "sha256": "3cae02c2d558ca2d214561a2546839375d0dc0a32f2e26d28f0558cf5129d13d",
    },
    "f9": {
        "url": "https://www.cdphp.com/-/media/files/exchange/contracts/individual-2027/hmo/hmo-copayment-standard-10.pdf",
        "sha256": "88b9615505e6ebd9a5580ae3cedaeb7058f17ba2cabedd9c06d9c99d73931532",
    },
    "f10": {
        "url": "https://www.cdphp.com/-/media/files/members/individual-plans/2027/individual-commercial-rate-sheets-albany.pdf",
        "sha256": "24a1db90a0463011229850a98429c764f5ffcc91caf16202c1d5e18ed3ad767c",
    },
    "f11": {
        "url": "https://www.cdphp.com/-/media/files/members/individual-plans/2027/individual-commercial-rate-sheets-mid-hudson.pdf",
        "sha256": "bbcc6a1cbc21e931029b4f56b451b0ad8c09651142831374c6212ec671964320",
    },
}
MEMBERS = {
    "RBIS.INSURANCE_PLAN_20261020163407": "46a22f624421c2c6aac362873847489a9d4127775ef7a79030ebc410ac467d60",
    "RBIS.ISSUER_SERVICE_AREA_20261020163407": "9c2699129a32503ebff834449e93d700ab3ef87c87908706c7f26a07a67da7bf",
}
AREA = "NYS002"
CATA = "NYS003"
CHILD = "Allows Child-Only"


def read_cms():
    hashes = {}
    with (
        ZipFile(ARCHIVE) as root,
        root.open("2026-10-20-RBIS.zip") as f,
        ZipFile(f) as rb,
    ):
        plans = unique(
            (
                r
                for r in rows(rb, "INSURANCE_PLAN", hashes)
                if r["HIOS Plan ID"].startswith("94788NY")
                and r["Market Coverage"] == "Individual"
            ),
            lambda r: r["HIOS Plan ID"],
        )
        areas = [
            r
            for r in rows(rb, "ISSUER_SERVICE_AREA", hashes)
            if r["HIOS Issuer ID"] == "94788" and r["Market"] == "Individual"
        ]
    require(hashes == MEMBERS and len(plans) == 27, "RBIS membership")
    return plans, areas


def shape(rows, county_map):
    areas = {AREA: {}, CATA: {}}
    for r in rows:
        names = areas[r["Service Area ID"]]
        code = county_map[r["County Name"]]
        require(
            code not in names
            and r["Partial County"] == "No"
            and not r["Service Area Zip Code (s) "]
            and r["State"] == "No",
            "Duplicate or restricted county",
        )
        names[code] = r["County Name"].title()
    require(
        len(areas[AREA]) == 12
        and areas[CATA] == {"36095": "Schoharie"}
        and areas[CATA].keys() <= areas[AREA].keys(),
        "Area change",
    )
    return areas


def roster(plans):
    result = {}
    for pid, p in plans.items():
        require(
            p["HIOS Product ID"] == "94788NY028"
            and pid.startswith(p["HIOS Product ID"])
            and p["Network ID"] == "NYN002"
            and p["Plan Type"] == "HMO"
            and p["National Network"] == "No"
            and p["Dental Only Plan"] == "No"
            and p[r"QHP\Non QHP"] == "Both"
            and p["Plan Effective Date"] == "2027-01-01"
            and p["Plan Expiration Date"] == "2027-12-31"
            and p["Life Cycle Status Name"] == "Published"
            and p["Plan Published Indicator"] == "Yes",
            "Product or scope",
        )
        area = p["Service Area ID"]
        require(
            area == (CATA if pid == "94788NY0280047" else AREA),
            "Unexpected catastrophic area",
        )
        name = p["Plan Marketing Name"]
        number = re.search(
            r"\b(\d{2}) (Bronze|Silver|Gold|Platinum|Catastrophic)\b", name
        )
        require(number and "HMO Network" in name, "Design")
        result[pid] = {
            "name": name,
            "family": number.group(1),
            "area": area,
            "network": "NYN002",
            "eligibility": p["Child Only Offering"],
            "child_plan": p["Child Only Plan ID"],
            "metal": p["Level of Coverage"],
        }
    for p in result.values():
        if p["eligibility"] == "Allows Adult-Only":
            child = result[p["child_plan"]]
            require(
                child["eligibility"] == CHILD and child["family"] == p["family"],
                "Child link",
            )
    return result


def contract_counties(text):
    m = re.search(
        r"Our Service Area consists of the following counties: ([A-Za-z ,]+)\.",
        " ".join(text.split()),
    )
    require(m, "County text")
    names = m.group(1).replace(", and ", ", ").split(", ")
    require(len(names) == len(set(names)), "Repeated county")
    return sorted(names)


def contracts(areas, plans):
    root = (ROOT / "contracts").read_text()
    details = {}
    for i in range(10):
        key = "f" + str(i)
        src = SOURCES[key]
        path = ROOT / key
        require(
            src["url"] in root and "/individual-2027/" in src["url"], "Document link"
        )
        pages = subprocess.check_output(
            ["pdftotext", "-q", "-layout", "-l", "9", str(path), "-"], text=True
        ).split("\f")
        title = re.search(
            r"Title:\s+Contracts-(94788NY028\d{4})-01-Plan (\d+)-IND.pdf",
            subprocess.check_output(["pdfinfo", str(path)], text=True),
        )
        require(
            title
            and "CDPHP HMO Network" in pages[0]
            and "CAPITAL DISTRICT PHYSICIANS" in pages[0],
            "Contract identity",
        )
        names = contract_counties(pages[8])
        area = CATA if i == 0 else AREA
        require(names == sorted(areas[area].values()), "Conflicting contract geography")
        details[key] = {
            "county_page": 9,
            "network_page": 1,
            "pdf_title_id": title.group(1) + "-01",
            "pdf_title_family": title.group(2),
            "counties": names,
            "area": area,
        }
    for pid, p in plans.items():
        keys = [
            k
            for k in details
            if ("/child-only/" in SOURCES[k]["url"]) == (p["eligibility"] == CHILD)
            and p["family"] in SOURCES[k]["url"].split("/")[-1].split(".")[0].split("-")
        ]
        (key,) = keys
        require(details[key]["area"] == p["area"], "Assigned contract mismatch")
        p.update(
            contract=key, title_matches=details[key]["pdf_title_id"] == pid + "-01"
        )
    return details


def baseline():
    previous = {}
    hashes = {}
    for path in sorted((SITE / "NY27").glob("36*.json")):
        hashes[path.name] = digest(path)
        obj = json.loads(path.read_bytes())
        require(obj["year"] == 2027, "Prior year")
        for plan in obj["plans"]:
            if not plan["id"].startswith("94788NY"):
                continue
            key = (plan["id"], path.stem)
            require(key not in previous and plan["issuer"] == "CDPHP", "Old plan")
            previous[key] = plan
    require(len(previous) == 643, "Prior catalog changed")
    return previous, hashes


def compare(plans, areas, previous):
    supported = {(pid, c) for pid, p in plans.items() for c in areas[p["area"]]}
    child = {(pid, c) for pid, c in supported if plans[pid]["eligibility"] == CHILD}
    retained = previous.keys() & supported
    held = previous.keys() - supported
    require(
        not child & retained and supported - retained == child,
        "Current adult keys differ",
    )
    return {
        label: [{"plan_id": pid, "county": c} for pid, c in sorted(pairs)]
        for label, pairs in [
            ("retained", retained),
            ("held", held),
            ("child_only", child),
        ]
    }


def main():
    for k, s in SOURCES.items():
        require(digest(ROOT / k) == s["sha256"], f"Source changed {k}")
    source = SITE / "NY.json"
    require(
        digest(source)
        == "c589219cdde1813599beaec9d77b4d57326172267392e7d6196f0206360e7d84",
        "NY mapping",
    )
    counties = json.loads(source.read_bytes())
    raw, geo = read_cms()
    areas = shape(
        geo, {r[0].removesuffix(" County").upper(): k for k, r in counties.items()}
    )
    plans = roster(raw)
    docs = contracts(areas, plans)
    previous, hashes = baseline()
    findings = compare(plans, areas, previous)
    print(
        json.dumps(
            {
                "issuer": "94788",
                "state": "NY",
                "period": ["2027-01-01", "2027-12-31"],
                "retrieved": "2026-12-25",
                "preliminary": {
                    "url": "https://downloads.cms.gov/files/2026-10-20-synthesis.zip",
                    "sha256": "6852b4888639f26b078af712da05c22c9527eddc25dfe416fa5fbb13d1925887",
                    "members": MEMBERS,
                },
                "sources": SOURCES,
                "contracts": docs,
                "plans": plans,
                "areas": areas,
                "county_map": digest(source),
                "prior_hashes": hashes,
                "prior_root": str(SITE / "NY27"),
                **findings,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
