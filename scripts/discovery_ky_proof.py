"""Attach an independently checked 2027 Kentucky exchange footprint to each plan."""

import argparse
import csv
import json
from pathlib import Path

from .discovery_ky import KY, SHA, SITE, SOURCE, digest, require, verify_kentucky

ANTHEM = "https://insurance.ky.gov/ppc/Ratefil/RFDocuments/2026-010892-R_3.pdf"
WELLCARE = "https://www.ambetterhealth.com/en/ky/2027-brochures/"
HELD = "hold_transition_subarea"
FULL = "issuer_area_corroborated"


def partitions(mapping, names):
    """Require two complete, nonoverlapping partitions of the same counties."""
    parts = {}
    for k, entries in mapping.items():
        parts[k] = {names[e] for e in entries}
        require(len(parts[k]) == len(entries), "Duplicate county")
    for a, b in (("both", "anthem_only"), ("pathway_only", "pathway_plus_transition")):
        require(
            not parts[a] & parts[b] and parts[a] | parts[b] == set(names.values()),
            "Missing or conflicting county",
        )
    return parts


def check_scope(issuer, network, area, counties, parts):
    if issuer == "72001":
        require(
            network == "KYN001" and area == "KYS001" and counties == parts["both"],
            "WellCare scope mismatch",
        )
    elif issuer == "36239" and network in {"KYN006", "KYN001"}:
        require(
            area == "KYS003"
            and counties == parts["pathway_only"] | parts["pathway_plus_transition"],
            "Pathway scope mismatch",
        )
    else:
        require(
            issuer == "36239"
            and network in {"KYN007", "KYN002"}
            and area in {"KYS004", "KYS005", "KYS006", "KYS007"}
            and counties
            and counties <= parts["pathway_plus_transition"],
            "Unexpected Transition footprint",
        )
        return HELD
    return FULL


def run(root, filings, guide, out):
    proof = json.loads(guide.read_bytes())
    require(proof["source"] == KY, "Review exchange source")
    local = json.loads((SITE / "data/KY.json").read_bytes())
    parts = partitions(
        proof["counties"],
        {v[0].removesuffix(" County").lower(): k for k, v in local.items()},
    )
    meta = json.loads((root / "manifest.json").read_bytes())
    require(meta["sha256"] == SHA, "Review source")

    def read(name, expected):
        path = root / name
        require(digest(path) == expected, "Review new Plan Finder extract")
        with path.open() as f:
            return [r for r in csv.DictReader(f) if r["state"] == "KY"]

    plans = {
        p["hios_id"]: p
        for p in read(
            "plans.csv",
            "571da8641c195d69f910c55c9d04ba8c1977c40a31cc4e080aa7dc355a5e5901",
        )
    }
    rows = read(
        "offerings.csv",
        "90b98fa6225bbe402bb98dbb3a9d3f55a5ce408c5e44e9546b95512a03385962",
    )
    for row in rows:
        require(row["partial"] == "0" and not row["zips"], "Review ZIP carve-out")
        row["partial"] = 0
    report = verify_kentucky(filings, plans, rows)
    approved = json.loads(filings.read_bytes())
    result = []
    for pid, p in sorted(plans.items()):
        require(
            p["exchange"] == "Both"
            and p["published"] == "Yes"
            and p["year"] == "2027"
            and p["product"] == pid[:10],
            "Plan scope",
        )
        offers = [r for r in rows if r["hios_id"] == pid]
        counties = {r["county"] for r in offers}
        require(
            len(counties) == len(offers)
            and all(
                all(p[k] == r[k] for k in ("issuer", "network", "service_area", "year"))
                and r["rating_area"] == local[r["county"]][1]
                for r in offers
            ),
            "Plan or rating area mismatch",
        )
        status = check_scope(
            p["issuer"], p["network"], p["service_area"], counties, parts
        )
        f = approved[pid]
        result.append(
            {
                **p,
                "issuer_or_network": f.get("network", "Ambetter by WellCare"),
                "source": f.get("base_sbc", ANTHEM),
                "status": status,
                "counties": " ".join(sorted(counties)),
            }
        )
    report.update(
        source=SOURCE,
        archive_sha256=SHA,
        exchange_transcription_sha256=digest(guide),
        issuer_sources=[ANTHEM, WELLCARE],
        retrieved=proof["retrieved"],
        limits="KHBE confirms issuer/network footprint. Plan-area assignment is from preliminary RBIS. Hold Transition assignments and all premiums.",
        pairs={
            key: sum(len(r["counties"].split()) for r in result if r["status"] == key)
            for key in (FULL, HELD)
        },
    )
    out.mkdir(exist_ok=False)
    with (out / "mapping.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=result[0])
        writer.writeheader()
        writer.writerows(result)
    report["mapping_sha256"] = digest(out / "mapping.csv")
    (out / "review.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report["pairs"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "filings", "guide", "out"):
        parser.add_argument(arg, type=Path)
    run(**vars(parser.parse_args()))
