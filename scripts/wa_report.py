"""Summarize the audited Washington release and remaining county gaps for reviewers."""
import hashlib
import json
from pathlib import Path

from scripts.wa_site_r2 import wa_data_root

DATA = wa_data_root() / "data"


def report(data=DATA):
    def read(name):
        return json.loads((data / f"{name}.json").read_text())

    filings = read("filings")
    checks = read("review")
    if checks["filingsSha256"] != hashlib.sha256((data / "filings.json").read_bytes()).hexdigest():
        raise ValueError("Review is stale. Repeat the Washington county audit.")
    places = read("places")["counties"]
    drugs = read("drugs")["plans"]
    benefits = read("benefits")["plans"]
    yield "## Washington marketplace checks"
    yield ""
    yield f"2027 individual exchange plans checked {checks['checked']}. All counts include catastrophic plans."
    yield "The audit compares the OIC carrier matrix, county availability and premiums by age."
    yield "Benefit counts include standard design references. Drug counts require a mapped drug list."
    yield "Facilities are CMS hospitals and active HRSA centers. Listings do not establish network participation."
    yield ""
    yield "| County | Issuers | Plans | Age rates | Benefits | Drug lists | Hospitals | Centers | Review |"
    yield "|---|---:|---:|---:|---:|---:|---:|---:|---|"
    for name, plans in sorted(filings["counties"].items()):
        result = checks["counties"][name]
        hospitals = sum("ccn" in row for row in places[name])
        age_rates = sum(len(plan["premiums"]) for plan in plans)
        covered = sum(bool(benefits[p["id"]].get("design")) for p in plans)
        lists = sum(p["id"] in drugs for p in plans)
        review = ", ".join(result["issues"]) or "Matched"
        yield (f"| {name} | {result['carriers']} | {len(plans)} | {age_rates:,} | {covered} | "
               f"{lists} | {hospitals} | {len(places[name]) - hospitals} | {review} |")
    yield ""
    yield "A missing record does not imply that care or coverage is unavailable."
    yield "Kaiser Northwest plans link to a drug reference for manual confirmation."
    yield ""
    yield "## Local pricing and directories"
    yield ""
    yield "Prices count clinic, service and network combinations, excluding tentative BlueCard rates. A provider may work at several locations. The rate files cannot confirm that every service is available at each office."
    yield ""
    yield "Local services count care items with at least one rate from a local network. Other items use statewide estimates outside King. An individual plan can have fewer matches. Pharmacy counts include finder leads that require confirmation. Initial JSON is the uncompressed data for a fresh comparison before loading doctors, clinic prices or maps."
    yield ""
    yield "| County | Prices | Clinic groups | Providers | Local services | Pharmacies | Hospital files | Initial JSON (KiB) |"
    yield "|---|---:|---:|---:|---:|---:|---:|---:|"
    startup = ("meta", "services", "plans", "zips", "clinics", "areas", "area-leads", "community",
               "pharmacies", "pharmacy-finders", "marketplace", "complaints", "hospital-prices", "meps", "rx-identity")
    for name in sorted(filings["counties"]):
        folder = data.parent / name.lower().replace(" ", "-") / "data"
        def local(key):
            return json.loads((folder / (key + ".json")).read_text())
        meta = local("meta")
        services = local("services")["services"]
        direct = sum(any(rate["n"] > 0 for rate in service["price"].values()) for service in services)
        stores = len(local("pharmacies")["rows"])
        files = len(local("hospital-prices")["hospitals"])
        kib = sum((folder / (key + ".json")).stat().st_size for key in startup) / 1024
        yield (f"| {name} | {meta['prices']:,} | {meta['clinics']:,} | {meta['doctors']:,} | "
               f"{direct}/{len(services)} | {stores} | {files} | {kib:,.0f} |")


if __name__ == "__main__":
    print("\n".join(report()))
