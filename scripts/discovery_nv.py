"""Isolate Nevada's 2027 repeated Battle Born names without mutating releases."""

import argparse
import csv
import json
import re
from pathlib import Path

from .discovery_rates import AGES, SHA, URL, digest, require

BROCHURES = "https://www.ambetterhealth.com/en/nv/2027-brochures/"
DIRECTORY = "https://api.centene.com/ambetter/reference/plans.json"
BASE = Path("site/us/data")
DOI = "https://di.nv.gov/nv/r/doi/insurance-rates/health-insurance-rates"
# The insurer spells Storey as Storie in its 012 contract link.
LINKS = {
    "010": ("Clark and Nye counties", {"32003", "32023"}),
    "011": ("Washoe County", {"32031"}),
    "012": (
        "Carson City, Lyon, Douglas, and Storie counties",
        {"32005", "32019", "32029", "32510"},
    ),
}


def contracts(html, counties):
    labels = dict(
        re.findall(
            r'href="https://api.centene.com/EOC/2027/45142NV(01[0-3])\.pdf">Battle Born State Plan EOC(.*?) \(PDF\)</a>',
            html,
        )
    )
    require(labels.get("013") == "", "Review statewide-default label")
    mapped = {}
    for code, (label, subset) in LINKS.items():
        require(
            labels.get(code) == " - " + label
            and not mapped.keys() & subset
            and subset <= counties,
            "Review insurer county labels",
        )
        for c in subset:
            mapped[c] = code
    return mapped


def selected(path):
    with path.open() as f:
        return [r for r in csv.DictReader(f) if r["hios_id"].startswith("45142NV")]


def match(p, offer, existing, amounts, labels):
    county = offer["county"]
    area = offer["rating_area"]
    pid = p["hios_id"]
    target = existing["id"]
    require(
        p["name"] == existing["name"]
        and p["metal"].removeprefix("Expanded ") == existing["metal"],
        "Plan design conflict",
    )
    require(
        p["exchange"] == "Both"
        and p["published"] == "Yes"
        and all(
            offer[k] == p[k]
            for k in ("hios_id", "issuer", "year", "network", "service_area")
        )
        and offer["partial"] == "0"
        and not offer["zips"],
        "Review scope",
    )
    if p["network"] == "NVN002":
        require(
            pid[7:10] == labels.get(county, "013")
            and p["service_area"] == "NVS00" + str(int(area) + 1)
            and target == "45142NV013" + pid[-4:],
            "Review Battle Born identity",
        )
    else:
        require(pid == target and p["network"] == "NVN001", "Review Premier identity")
    require(
        existing["rates"][area] == [amounts[pid, area, b] for b in AGES],
        "Unexpected age schedule",
    )
    if target == pid:
        return None
    return {
        **offer,
        "name": p["name"],
        "release_id": target,
        "age_cells_equal": len(AGES),
        "issuer_label": LINKS[labels[county]][0],
        "eoc_link": f"https://api.centene.com/EOC/2027/{pid[:10]}.pdf",
        "status": "hold release ID and derived links for independent confirmation",
    }


def run(areas, rates, brochures, directory, out):
    manifests = json.loads((areas / "manifest.json").read_bytes())
    require(
        manifests["sha256"] == SHA
        and digest(rates)
        == "4790a0066fd8c7e21bf6c9f306153334efcf0a50d0b1d22621d094da008ea4df"
        and digest(brochures)
        == "52c94ff5b940e17321536ccf4d41fda2f4ddb9013d04ae81a85156fe902c7d25",
        "Review changed inputs",
    )
    source = {
        p.name: digest(p)
        for p in (
            areas / "plans.csv",
            areas / "offerings.csv",
            rates,
            brochures,
            directory,
            BASE / "NV.json",
        )
    }
    counties = json.loads((BASE / "NV.json").read_bytes())
    labels = contracts(brochures.read_text(), counties.keys())
    enrolled = {
        p["plan_id"]: p
        for p in json.loads(directory.read_bytes())
        if p["plan_id"].startswith("45142NV") and 2027 in p["years"]
    }
    plans = {p["hios_id"]: p for p in selected(areas / "plans.csv")}
    amounts = {
        (r["hios_id"], r["area"], r["age_band"]): int(r["monthly_cents"])
        for r in selected(rates)
    }
    by_name = {}
    for c in counties:
        path = BASE / "NV27" / (c + ".json")
        source[path.name] = digest(path)
        for p in json.loads(path.read_bytes())["plans"]:
            if p["id"].startswith("45142NV"):
                key = (c, p["name"])
                require(key not in by_name, "Ambiguous released listing")
                by_name[key] = p
    changed = []
    for r in selected(areas / "offerings.csv"):
        row = plans[r["hios_id"]]
        if row["network"] == "NVN002":
            entry = enrolled[r["hios_id"]]
            require(
                entry["marketing_name"] == row["name"]
                and entry["summary_url"] == BROCHURES,
                "Directory ID disagreement",
            )
        issue = match(row, r, by_name.pop((r["county"], row["name"])), amounts, labels)
        if issue:
            changed.append(issue)
    require(
        len(plans) == 27 and not by_name and len(changed) == 21 and len(counties) == 17,
        "Review footprint",
    )
    result = {
        "checked": "2026-12-25",
        "sources": [URL, DOI, BROCHURES, DIRECTORY],
        "hashes": source,
        "limits": "Issuer product links and preliminary federal HIOS areas agree. All 306 x 51 monthly gross cents match prior local state schedules. 013 has a generic issuer label. Verify regulator detail by county before replacing IDs, documents, network or rates. No net listings or prices.",
        "exceptions": changed,
    }
    out.mkdir(exist_ok=False)
    (out / "exceptions.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n"
    )
    print(len(changed), digest(out / "exceptions.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("areas", "rates", "brochures", "directory", "out"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
