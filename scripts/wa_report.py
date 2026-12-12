"""Summarize the audited Washington release and remaining county gaps for reviewers."""
import hashlib
import json
from pathlib import Path

DATA = Path("site/wa/data")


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
    yield "The Kaiser Northwest and Regence Oregon plans link to drug references for manual confirmation."
    yield "Local negotiated price comparisons, pharmacy searches and network maps remain limited to King County."


if __name__ == "__main__":
    print("\n".join(report()))
