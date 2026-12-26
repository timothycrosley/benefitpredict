"""Maine HPHC issuer handbook enrollment terms. No county sales inference."""

import hashlib
import json
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from scripts.marketplace_illinois import digest, pdf
from scripts.marketplace_kentucky import unique
from scripts.marketplace_maine import COUNTIES
from scripts.marketplace_maine_hphc import audit
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

CACHE = ROOT / "raw/national-coverage/me2027-hphc-base"
MANIFEST = CACHE / "attempts.jsonl"
SHA = "117ba6abce2957bb6c168c3f6b9a5caebd10b276f3a0942b5f64d97e561d42c1"
HOST = "https://www.harvardpilgrim.org"


def enrollment(body, counties):
    """Limit the read to the formal Enrollment Area definition."""
    flat = " ".join(body.split())
    matches = re.findall(
        r"\d+ \. Enrollment Area[j]? (.*?) \d+ \. Evidence of Coverage", flat
    )
    require(len(matches) == 1, "Missing or ambiguous definition")
    definition = matches[0]
    found = re.search(
        r"The Enrollment Area includes the counties of ([A-Za-z, ]+)\.", definition
    )
    if found:
        names = found[1].replace(", and ", ", ").split(", ")
        require(
            len(set(names)) == len(names) and all(name in counties for name in names),
            "Unknown county",
        )
        return {
            "scope": "enumerated_counties",
            "named_fips": sorted(counties[name] for name in names),
        }
    if "The Enrollment Area includes the states of Maine," in definition:
        return {"scope": "state_named", "named_fips": []}
    if "The geographic area where Plan Providers are available" in definition:
        return {"scope": "provider_defined", "named_fips": []}
    raise ValueError("Unexpected enrollment definition")


def review():
    require(digest(MANIFEST) == SHA, "Review source inventory")
    records = unique(
        map(json.loads, MANIFEST.read_text().splitlines()), lambda r: r["file"]
    )
    pins = json.loads(Path("scripts/national_maine_sources.json").read_bytes())
    counties = {
        r[0].removesuffix(" County"): f
        for f, r in json.loads(COUNTIES.read_bytes()).items()
    }

    def verified(name, url):
        r = records[name]
        path = CACHE / name
        require(
            r["url"] == r["final"] == url
            and r["status"] == 200
            and digest(path) == r["sha256"],
            "Source drift: " + name,
        )
        return path

    require(
        len(records) == 36 and len(counties) == 16,
        "Incomplete archive or county inventory",
    )
    result = []
    for plan in audit()["plans"]:
        doc = plan["doc"]
        source = verified(doc + ".pdf", plan["sbc"])
        text = pdf(source)
        require(
            hashlib.sha256(" ".join(text.split()).encode()).hexdigest() == pins[doc],
            "SBC text drift",
        )
        links = set(
            re.findall(
                r"www\.harvardpilgrim\.org/public/eoc\?pdid=(PD\d+)&year=2027", text
            )
        )
        require(len(links) == 1, "Check SBC link")
        ref = links.pop()
        eoc = HOST + "/public/eoc?pdid=" + ref + "&year=2027"
        html = verified(doc + ".html", eoc).read_text()
        href = f"/api/eocDocument/handbook/year/2027/{ref}.pdf"
        require(f'href="{href}"' in html, "Check handbook link")
        path = verified("guide-" + doc + ".pdf", HOST + href)
        body = pdf(path)
        first = " ".join(body.split("\f")[0].split())
        require(
            "FOR INDIVIDUAL MEMBERS" in first
            and "MAINE" in first
            and "EFFECTIVE DATE: 01/01/2027" in first,
            "Review contract year",
        )
        scope = enrollment(body, counties)
        require(
            "be a resident of Maine" in " ".join(body.split()),
            "Review changed residency criteria",
        )
        result.append(
            {
                "filing_id": plan["filing_id"],
                "match": plan["match"],
                "name": plan["name"],
                "sbc": plan["sbc"],
                "eoc": eoc,
                "handbook": HOST + href,
                "source_sha": digest(path),
                "sbc_text_sha": pins[doc],
                "effective": "2027-01-01",
                "retrieved": records[path.name]["at"],
                **scope,
            }
        )
    return {
        "private": True,
        "verified_offers_added": 0,
        "reason": "Issuer enrollment conditions do not confirm county sales or ZIP restrictions",
        "checked": datetime.now(UTC).isoformat(),
        "manifest": str(MANIFEST),
        "sha": SHA,
        "contracts": result,
    }


def main():
    result = review()
    with reservation(10_000_000) as root:
        out = data_directory(root / "staging/national-coverage")
        path = Path(tempfile.mkdtemp(prefix="me-hphc-enrollment-", dir=out))
        (path / "review.json").write_text(json.dumps(result, indent=2) + "\n")
        print(path, len(result["contracts"]))


if __name__ == "__main__":
    main()
