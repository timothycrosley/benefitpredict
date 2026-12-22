"""Check reviewed Medicaid references without changing reviewed claims or public data."""

import argparse
import hashlib
import json
import tempfile
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from . import wa_storage
else:
    import wa_storage

MAX_DOCUMENT = 32 * 1024 * 1024
ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site/us"
PLAN_DOCUMENTS = ("materials", "providerDirectory", "phoneSource")
SUPPLEMENTS = ("guide", "changes", "comparison", "providerDirectory")

# A related topic is a lead for review, not proof of an identical rule or scope.
# Keep the source's service boundaries intact in the comparison.
APPLE_HEALTH_TOPICS = {
    "office": ("In-network office visit", "Referral to an in-network specialist"),
    "emergency": ("Emergency care", "Emergency and urgent care"),
    "urgent": ("Urgent care", "Emergency and urgent care"),
    "inpatient": ("Planned hospital admission",),
    "imaging": ("Advanced imaging", "Diagnostic imaging", "MRI, MRA or PET",
                "Diagnostic CT, MRI or PET", "MRI, MRA, CT, CTA and PET"),
    "therapy": ("Therapy", "Physical therapy", "Physical, occupational and speech therapy"),
    "home-health": ("Home health care",),
    "dme": ("Medical equipment", "Medical equipment and supplies"),
    "sleep": ("Sleep studies",),
    "genetic": ("Genetic testing",),
    "bariatric": ("Weight-loss surgery",),
    "joint": ("Hip and knee replacement",),
    "spine": ("Spine surgery",),
    "transplant": ("Organ transplant",),
    "snf": ("Skilled nursing facility",),
    "hospice": ("Hospice",),
    "counseling": ("Outpatient counseling and therapy",),
    "behavioral-stay": ("Psychiatric or substance use residential care",),
    "aba": ("ABA therapy for autism",),
    "out-of-network": ("Out-of-network care",),
    "dental": ("Dental care", "Emergency dental care"),
    "rides": ("Non-emergency medical transportation",),
    "med-drugs": ("Medical benefit drugs",),
    "chemo": ("Chemotherapy",),
    "enteral": ("Enteral nutrition",),
    "insulin-pump": ("Insulin pumps",),
    "wound-care": ("Wound care",),
}


def catalog():
    documents = {}
    for path in sorted((SITE / "medicaid").glob("*.mjs")):
        module = path.read_text().strip()
        documents[path.stem] = json.loads(module.removeprefix("export default ").removesuffix(";"))
    return documents


def authorization_sources(entry):
    if "authorization" in entry:
        yield entry["authorization"]
    yield from entry.get("additionalAuthorization", [])


def service_rules(entry):
    return {key: value for src in authorization_sources(entry) for key, value in src["services"].items()}


def check_document(state, doc):
    url = urlsplit(doc["url"])
    if url.scheme != "https" or not url.hostname or not doc["title"].strip():
        raise ValueError(f"Invalid document for {state}")


def check_regions(state, regions, plans, counties):
    names = {p["name"] for p in plans}
    if any("counties" in p or "except" in p for p in plans):
        raise ValueError(f"Conflicting county filters for {state}")
    if len({r["name"] for r in regions}) != len(regions):
        raise ValueError(f"Duplicate region for {state}")
    assigned = set()
    listed = set()
    for region in regions:
        ids = region["counties"]
        choices = region["plans"]
        if (not ids or len(ids) != len(set(ids)) or assigned.intersection(ids)
                or not set(ids) <= counties.keys()):
            raise ValueError(f"Invalid or overlapping regions for {state}")
        assigned.update(ids)
        if (not region["name"].strip() or (not choices and not region.get("note", "").strip())
                or len(choices) != len(set(choices)) or not set(choices) <= names):
            raise ValueError(f"Check regional plans for {state}")
        listed.update(choices)
        for name, phone in region.get("phones", {}).items():
            if name not in choices or not re.fullmatch(r"\d{3}-\d{3}-\d{4}", phone):
                raise ValueError(f"Invalid regional contact for {state}")
        if "chart" in region:
            check_document(state, region["chart"])
    if assigned != counties.keys() or listed != names:
        raise ValueError(f"Incomplete regions for {state}")


def validate(data):
    states = set(json.loads((SITE / "data/states.json").read_text())) - {"WA"}
    if set(data) != states:
        raise ValueError(f"Check Medicaid states: {states ^ set(data)}")
    for state, doc in data.items():
        check_document(state, doc)
        for key in SUPPLEMENTS:
            if key in doc:
                check_document(state, doc[key])
        date.fromisoformat(doc["reviewed"])
        plans = doc.get("plans", [])
        for entry in plans or [doc]:
            if not service_rules(entry):
                raise ValueError(f"Missing authorization guidance for {state}")
        counties = json.loads((SITE / f"data/{state}.json").read_text())
        if "regions" in doc:
            check_regions(state, doc["regions"], plans, counties)
        if "towns" in doc:
            towns = doc["towns"]
            if not towns or not all(place.strip() and area.strip() for place, area in towns.items()):
                raise ValueError(f"Check town directory for {state}")
            if any(not any(area in p.get("serviceAreas", [area]) for p in plans)
                   for area in set(towns.values())):
                raise ValueError(f"No plans for a service area in {state}")
        if plans and (not doc["scope"].strip() or len({p["name"] for p in plans}) != len(plans)):
            raise ValueError(f"Check plan names and program for {state}")
        covered = set()
        for plan in plans:
            if "serviceAreas" in plan:
                names = plan["serviceAreas"]
                if not names or not set(names) <= set(doc.get("towns", {}).values()):
                    raise ValueError(f"Unknown town service area for {state}")
            for key in ("counties", "except"):
                if key in plan and (not plan[key] or not set(plan[key]) <= counties.keys()):
                    raise ValueError(f"Unknown county for {state}")
            areas = set(plan.get("counties", counties)) - set(plan.get("except", []))
            if not areas:
                raise ValueError(f"No counties for {state} {plan['name']}")
            covered.update(areas)
            if not plan["name"].strip():
                raise ValueError(f"Invalid plan name for {state}")
            if "phone" in plan:
                if not re.fullmatch(r"\d{3}-\d{3}-\d{4}", plan["phone"]):
                    raise ValueError(f"Invalid contact for {state}")
            else:
                regions = [r for r in doc.get("regions", []) if plan["name"] in r["plans"]]
                if not regions or "phoneSource" in plan or any(
                        plan["name"] not in r.get("phones", {}) for r in regions):
                    raise ValueError(f"Missing contact for {state} {plan['name']}")
            materials = plan.get("materials")
            if not materials:
                raise ValueError(f"Missing plan documents for {state} {plan['name']}")
            for key in PLAN_DOCUMENTS:
                if key in plan:
                    check_document(state, plan[key])
                    if date.fromisoformat(plan[key]["checked"]) > date.fromisoformat(doc["reviewed"]):
                        raise ValueError(f"Plan materials postdate {state} review")
            details = plan.get("details", {})
            local = {}
            for row in plan.get("countyDetails", []):
                ids = row["counties"]
                assigned = local.setdefault(row["topic"], set())
                if (row["topic"] not in details or not row["text"].strip() or not ids
                        or len(ids) != len(set(ids)) or assigned.intersection(ids)
                        or not set(ids) <= areas or "regions" in doc or "towns" in doc):
                    raise ValueError(f"Invalid county comparison for {state}")
                assigned.update(ids)
            if any(ids != areas for ids in local.values()):
                raise ValueError(f"Incomplete county comparison for {state}")
            topics = set(details)
            for source in plan.get("extraBenefits", []):
                check_document(state, source)
                if "also" in source:
                    check_document(state, source["also"])
                if date.fromisoformat(source["checked"]) > date.fromisoformat(doc["reviewed"]):
                    raise ValueError(f"Benefits postdate {state} review")
                if not source["topics"] or not all(
                    k.strip() and v.strip() for k, v in source["topics"].items()
                ):
                    raise ValueError(f"Missing extra benefit evidence for {state}")
                if topics.intersection(source["topics"]):
                    raise ValueError(f"Duplicate benefit for {state}")
                topics.update(source["topics"])
            if details.keys() != plans[0].get("details", {}).keys() or not all(v.strip() for v in details.values()):
                raise ValueError(f"Incomplete comparison for {state}")
        if plans and covered != counties.keys():
            raise ValueError(f"Missing counties for {state}: {counties.keys() - covered}")
        for entry in [doc, *plans]:
            seen = set()
            for auth in authorization_sources(entry):
                if seen.intersection(auth["services"]):
                    raise ValueError(f"Duplicate authorization topic for {state}")
                seen.update(auth["services"])
                check_document(state, auth)
                if "current" in auth:
                    check_document(state, auth["current"])
                if date.fromisoformat(auth.get("checked", doc["reviewed"])) > date.fromisoformat(doc["reviewed"]):
                    raise ValueError(f"Approval rules postdate {state} review")
                if not auth["services"] or not all(
                    key.strip() and value.strip() for key, value in auth["services"].items()
                ):
                    raise ValueError(f"Missing authorization evidence for {state}")


def download(url):
    with urllib.request.urlopen(url, timeout=20) as response:
        if response.status != 200 or not response.url.startswith("https://"):
            raise ValueError("Unexpected response")
        body = bytearray()
        path = urlsplit(url).path.lower()
        expect_pdf = (path.endswith(".pdf") or ("/pdf/" in path and path.endswith(".ashx"))
                      or response.headers.get_content_type() == "application/pdf")
        while chunk := response.read(65536):
            if not body and expect_pdf and not chunk.startswith(b"%PDF"):
                raise ValueError("Expected PDF")
            if len(body) + len(chunk) > MAX_DOCUMENT:
                raise ValueError("Document exceeds 32 MiB")
            body.extend(chunk)
        if not body:
            raise ValueError("Empty response")
        return body


def archive_document(archive, body, digest):
    # Host workers may see identical files. Only expose complete objects.
    path = archive / digest
    if not path.is_symlink() and path.is_file() and path.stat().st_size == len(body) and path.read_bytes() == body:
        return
    with tempfile.NamedTemporaryFile(dir=archive, delete=False) as output:
        temp = Path(output.name)
        try:
            output.write(body)
            output.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def check_host(urls, archive):
    """Keep requests to each host sequential, even when checking several states."""
    results = {}
    for url in urls:
        try:
            body = download(url)
        except (HTTPException, OSError, ValueError) as error:
            results[url] = {"status": "unavailable", "error": str(error)}
            continue
        digest = hashlib.sha256(body).hexdigest()
        if archive is not None:
            # Local write errors must fail the run, never masquerade as a retrieval error.
            archive_document(archive, body, digest)
        results[url] = {"sha256": digest}
    return results


def review(data, previous, archive=None):
    hosts = {}
    for doc in data.values():
        url = doc["url"]
        hosts.setdefault(urlsplit(url).hostname, {})[url] = None
    results = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for batch in pool.map(lambda urls: check_host(urls, archive), hosts.values()):
            results.update(batch)
    report = {}
    for state, doc in data.items():
        url = doc["url"]
        row = report[state] = {"url": url, **results[url]}
        before = previous.get(state, {})
        baseline = before.get("sha256") or before.get("last_successful_sha256")
        if "error" in row:
            if before.get("url") == url and baseline:
                row["last_successful_sha256"] = baseline
            continue
        if not baseline:
            row["status"] = "new"
        elif before["url"] != url or baseline != row["sha256"]:
            row["status"] = "changed"
        else:
            row["status"] = "unchanged"
    for key in sorted(previous.keys() - report.keys()):
        if previous[key]["status"] != "removed":
            report[key] = {"status": "removed", "url": previous[key]["url"]}
    return report


def documents(data):
    sources = dict(data)
    wa = json.loads((ROOT / "scripts/apple_health.json").read_text())
    for state, doc in data.items():
        for i, src in enumerate(authorization_sources(doc)):
            if src["url"] != doc["url"]:
                suffix = f"-{i}" if i else ""
                sources[f"{state}-authorization{suffix}"] = src
            if "current" in src:
                sources[f"{state}-authorization-current-{i}"] = src["current"]
        for key in SUPPLEMENTS:
            if key in doc:
                sources[f"{state}-{key}"] = doc[key]
        for region in doc.get("regions", []):
            if "chart" in region:
                sources[f"{state}-chart-{region['name']}"] = region["chart"]
        for plan in doc.get("plans", []):
            for i, src in enumerate(plan.get("extraBenefits", [])):
                key = f"{state}-benefits-{plan['name']}-{i}"
                sources[key] = src
                if "also" in src:
                    sources[f"{key}-also"] = src["also"]
            for key in PLAN_DOCUMENTS:
                if key in plan:
                    sources[f"{state}-{key}-{plan['name']}"] = plan[key]
            for i, src in enumerate(authorization_sources(plan)):
                suffix = f"-{i}" if i else ""
                sources[f"{state}-{plan['name']}{suffix}"] = src
                if "current" in src:
                    sources[f"{state}-{plan['name']}{suffix}-current"] = src["current"]
    sources.update({f"WA-{key}": src for key, src in wa["sources"].items()})
    return sources


def coverage(data):
    """List review gaps explicitly. A missing rule is never a negative finding."""
    wa = json.loads((ROOT / "scripts/apple_health.json").read_text())
    service_names = {item["id"]: item["name"] for item in wa["services"]}
    if service_names.keys() != APPLE_HEALTH_TOPICS.keys():
        raise ValueError("Review changes to Apple Health comparison topics")
    for state, doc in data.items():
        plans = doc.get("plans", [])
        services = {p["name"]: service_rules(p) for p in plans}
        extras = {p["name"]: {topic for src in p.get("extraBenefits", []) for topic in src["topics"]}
                  for p in plans}
        topics = sorted({key for rules in services.values() for key in rules})
        program_rules = service_rules(doc)
        entries = services or {"Program guidance": program_rules}
        yield {
            "state": state,
            "plan_count": len(plans),
            "county_filter": bool(doc.get("regions")) or any("counties" in p or "except" in p for p in plans),
            "provider_search": doc.get("providerDirectory", {}).get("url"),
            "plan_directories": [p["name"] for p in plans if "providerDirectory" in p],
            "town_count": len(doc.get("towns", {})),
            "regions": {r["name"]: {"counties": len(r["counties"]), "plans": r["plans"]}
                        for r in doc.get("regions", [])},
            "comparison_topics": list(plans[0].get("details", {})) if plans else [],
            "plans_without_benefit_comparison": [
                p["name"] for p in plans if not p.get("details") and not extras[p["name"]]
            ],
            "missing_by_extra_benefit": {
                topic: [name for name, reviewed in extras.items() if topic not in reviewed]
                for topic in sorted(set().union(*extras.values()))
            },
            "program_rules": list(program_rules),
            "apple_health_topic_review": {
                service_names[key]: {
                    "related_topics": sorted(set(labels).intersection(topics or program_rules)),
                    "without_related_guidance": [
                        name for name, rules in entries.items() if not rules.keys() & set(labels)
                    ],
                }
                for key, labels in APPLE_HEALTH_TOPICS.items()
            },
            "services_per_plan": {name: len(rules) for name, rules in services.items()},
            "plans_without_rules": [name for name, rules in services.items() if not rules],
            "missing_by_service": {
                topic: [name for name, rules in services.items() if topic not in rules]
                for topic in topics
            },
        }


def review_summary(report, rows):
    """Group action items by location and URL so shared sources need one check."""
    lines = ["# Medicaid document review", "",
             "Check each flagged source before updating the comparison. "
             "Retrieval status alone does not verify benefits.", "",
             "| Area | Plan entries | One topic | New | Changed | Unavailable | Removed |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    details = []
    coverage_by_state = {row["state"]: row for row in rows}
    groups = {}
    for key, item in sorted(report.items()):
        state = key.split("-", 1)[0]
        changes = groups.setdefault(state, {})
        if item["status"] != "unchanged":
            changes.setdefault((item["status"], item["url"]), []).append(key)
    for state, changes in groups.items():
        row = coverage_by_state.get(state)
        plans = row["plan_count"] if row else "—"
        single = sum(n == 1 for n in row["services_per_plan"].values()) if row else "—"
        counts = [sum(status == kind for status, _ in changes)
                  for kind in ("new", "changed", "unavailable", "removed")]
        lines.append(f"| {state} | {plans} | {single} | " + " | ".join(map(str, counts)) + " |")
        if changes:
            details.extend(["", f"## {state}", ""])
        for (status, url), keys in changes.items():
            error = report[keys[0]].get("error")
            reason = f" · {error}" if error else ""
            details.append(f"- **{status}** · {', '.join(keys)}{reason} · <{url}>")
    lines.extend(["", "Zero plan entries means program guidance only. Washington uses its own comparison.",
                  "Document counts use distinct URLs within each area and status."])
    return "\n".join(lines + details) + "\n"


def monthly(data, rows, previous=None):
    docs = documents(data)
    urls = {doc["url"] for doc in docs.values()}
    # Bound a run even if every source changes. Include reports and filesystem overhead.
    with wa_storage.reservation(len(urls) * MAX_DOCUMENT, 100_000_000) as root:
        archive = wa_storage.data_directory(root / "raw/medicaid")
        reports = wa_storage.data_directory(root / "reports/medicaid")
        latest = reports / "latest"
        if previous is None:
            if latest.is_symlink():
                previous = latest / "medicaid.json"
            else:
                legacy = root / "cache/medicaid/review-final.json"
                previous = legacy if legacy.exists() else None
        before = json.loads(previous.read_text()) if previous else {}
        report = review(docs, before, archive)
        if not any("sha256" in row for row in report.values()):
            raise RuntimeError("No Medicaid documents retrieved. Keeping the previous report.")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        run = reports / stamp
        run.mkdir(mode=0o700)
        (run / "medicaid.json").write_text(json.dumps(report, indent=2) + "\n")
        (run / "medicaid.coverage.json").write_text(json.dumps(rows, indent=2) + "\n")
        (run / "medicaid.review.md").write_text(review_summary(report, rows))
        link = reports / (stamp + ".next")
        link.symlink_to(run.name, target_is_directory=True)
        link.replace(latest)
        unavailable = {row["url"] for row in report.values() if row["status"] == "unavailable"}
        print(f"{len(unavailable)} of {len(urls)} distinct links need manual verification.")
        print(f"Local Medicaid review: {run / 'medicaid.review.md'}")
        return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--monthly", action="store_true", help="Archive and compare documents on the verified SSD")
    parser.add_argument("--previous", type=Path, help="Last reviewed report")
    args = parser.parse_args()
    if args.previous and not args.monthly:
        parser.error("--previous requires --monthly")
    data = catalog()
    validate(data)
    rows = list(coverage(data))
    total = sum(row["plan_count"] for row in rows)
    missing = sum(len(row["plans_without_rules"]) for row in rows)
    print(f"Outside WA, {total} plan entries have documents. "
          f"{total - missing} have reviewed authorization guidance.")
    with_details = sum(bool(row["comparison_topics"] or row["missing_by_extra_benefit"]) for row in rows)
    gaps = sum(len(row["plans_without_benefit_comparison"]) for row in rows)
    print(f"{with_details} jurisdictions have benefit or program comparisons. "
          f"{gaps} plan entries lack those details.")
    single = sum(count == 1 for row in rows for count in row["services_per_plan"].values())
    print(f"{single} have guidance for only one topic. "
          f"{sum(not row['plan_count'] for row in rows)} jurisdictions have program guidance only.")
    if not args.monthly:
        print(f"Validated {len(data)} national Medicaid entries and {len(documents(data))} references including WA.")
    else:
        monthly(data, rows, args.previous)


if __name__ == "__main__":
    main()
