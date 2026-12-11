"""Write the static data files the website reads."""

from __future__ import annotations

import datetime as dt
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from costcare.kingcounty import benefits
from costcare.kingcounty.drugs import DRUGS, load_prices
from costcare.kingcounty.filings import king_county_filings
from costcare.kingcounty.prices import CARRIERS, PriceBook, summarize
from costcare.kingcounty.registry import in_king
from costcare.kingcounty.services import GROUPS, SERVICES, Service

CARRIER_INFO = {
    "ambetter": ("Ambetter", "Ambetter from Coordinated Care", "https://www.ambetterhealth.com/en/wa/find-a-doctor/"),
    "bridgespan": ("BridgeSpan", "BridgeSpan Health", "https://bridgespanhealth.com/find-a-doctor"),
    "chpw": ("CHPW", "Community Health Plan of Washington", "https://individualandfamily.chpw.org/find-a-doctor/"),
    "kaiser": ("Kaiser", "Kaiser Permanente Washington", "https://healthy.kaiserpermanente.org/washington/doctors-locations"),
    "molina": ("Molina", "Molina Healthcare of Washington", "https://www.molinamarketplace.com"),
    "premera": ("Premera", "Premera Blue Cross", "https://www.premera.com/find-a-doctor"),
    "regence": ("Regence", "Regence BlueShield", "https://www.regence.com/find-a-doctor"),
    "uhc": ("UnitedHealthcare", "UnitedHealthcare of Oregon", "https://www.uhc.com/find-a-doctor"),
    "wellpoint": ("Wellpoint", "Wellpoint Washington", "https://www.wellpoint.com/find-care"),
}

# Below this many clinics an insurer's own "typical" price is too thin to trust.
MIN_CLINICS = 3


def short_name(plan: dict) -> str:
    """Drop the insurer prefix the site already shows: 'Regence Cascade Bronze' -> 'Cascade Bronze'."""
    name = plan["name"]
    for prefix in ("UnitedHealthcare of Oregon, Inc. ", "Community Health Plan of Washington ", "Premera Blue Cross ", "Kaiser Permanente ", "Ambetter ", "BridgeSpan ", "Molina ", "Regence ", "Wellpoint ", "UHC "):
        name = name.removeprefix(prefix)
    return name


def plan_rows(filings: list[dict]) -> tuple[list[dict], dict[str, dict]]:
    plans, designs = [], {}
    for f in filings:
        key, design = benefits.design_for(f["id"], f["name"], f["metal"])
        designs[key] = design
        row = {**f, "name": short_name(f), "design": key}
        if f["metal"] in ("Bronze", "Catastrophic") or design.get("hsa"):
            row["hsa"] = True
        if f["metal"] == "Silver":
            row["csr"] = "standard" if f["standard"] else "unknown"
        # State premium help needs a Cascade Silver/Gold plan from an insurer that also sells Cascade Bronze.
        if f["standard"] and f["metal"] in ("Silver", "Gold") and f["carrier"] != "wellpoint":
            row["state_aid"] = True
        if f["carrier"] in benefits.FREE_VIRTUAL and f["standard"]:
            row["free_virtual"] = True
        plans.append(row)
    for level, design in benefits.CASCADE_SILVER_CSR.items():
        designs[f"silver{level}"] = design
    return plans, designs


def drop_outliers(prices: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    """Remove prices so far from every other clinic's that they must describe something else."""
    everything = [r for row in prices.values() for r in row.values()]
    if not everything:
        return {}
    middle = statistics.median(everything)
    kept = {org: {c: r for c, r in row.items() if middle / 5 <= r <= middle * 3} for org, row in prices.items()}
    return {org: row for org, row in kept.items() if row}


def estimates(summary: dict[str, dict]) -> dict[str, dict]:
    """A price for every insurer. Thin data borrows the middle of the other insurers, marked ``est``."""
    solid = [v["mid"] for v in summary.values() if v["n"] >= MIN_CLINICS]
    fallback = round(statistics.median(solid or [v["mid"] for v in summary.values()]), 2)
    out = {}
    for c in CARRIERS:
        s = summary.get(c)
        out[c] = s if s and s["n"] >= MIN_CLINICS else {"mid": fallback, "low": fallback, "high": fallback, "n": s["n"] if s else 0, "est": True}
    return out


def _sells_equipment(book: PriceBook, org: str, s: Service) -> bool:
    """Big medical groups have rates for CPAP masks but don't sell them; keep suppliers and small clinics."""
    if s.group != "dme" or book.clinics[org]["national"]:
        return True
    supplier = book.con.execute(
        "SELECT count(*) FROM g JOIN reg USING (npi) WHERE g.org = ? AND reg.kind = '2'"
        " AND (reg.tax LIKE '%332B%' OR reg.tax LIKE '%335E%' OR reg.tax LIKE '%3336%' OR reg.tax LIKE '%261QS12%')", [org]
    ).fetchone()[0]
    return bool(supplier) or len(book.clinics[org]["people"]) <= 12


def build(parquet_dir: Path, nadac_csv: Path, cost_plus_json: Path, zcta_txt: Path, site: Path) -> dict:
    out = site / "data"
    (out / "prices").mkdir(parents=True, exist_ok=True)

    def write(name: str, payload) -> None:
        (out / name).write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    plans, designs = plan_rows(king_county_filings())
    book = PriceBook(parquet_dir, parquet_dir / "registry.parquet")

    # One entry per clinic name: systems like Swedish bill under several tax ids.
    by_name: dict[str, list[str]] = defaultdict(list)
    for org, c in book.clinics.items():
        by_name[c["name"].lower()].append(org)
    size = lambda org: len(book.clinics[org]["people"]) + sum(book.clinics[org]["orgs"].values())  # noqa: E731
    lead = {org: max(orgs, key=size) for orgs in by_name.values() for org in orgs}

    index: dict[str, int] = {}
    services_out, coverage = [], Counter()
    for s in SERVICES:
        raw = drop_outliers(book.service_prices(s))
        merged: dict[str, dict[str, float]] = defaultdict(dict)
        for org in sorted(raw, key=size):  # larger groups overwrite smaller ones
            if _sells_equipment(book, org, s):
                merged[lead[org]].update(raw[org])
        summary = summarize(merged)
        if not summary:
            raise RuntimeError(f"No prices at all for {s.id}")
        row = {
            "id": s.id, "name": s.name, "group": s.group, "benefit": s.benefit, "per": s.per,
            "codes": [f"{c}×{q}" if q > 1 else c for c, q in s.codes], "price": estimates(summary),
        }
        for attr in ("words", "note", "preventive", "facility"):
            if getattr(s, attr):
                row[attr] = getattr(s, attr)
        if s.listed:
            row["clinics"] = len(merged)
            table = []
            for org in sorted(merged, key=size, reverse=True):  # ties in price show bigger clinics first
                prices = merged[org]
                i = index.setdefault(org, len(index))
                table.append([i, *(prices.get(c, 0) for c in CARRIERS)])
                coverage.update(prices.keys())
            write(f"prices/{s.id}.json", table)
        services_out.append(row)

    zips = {}
    for line in zcta_txt.read_text(encoding="utf-8").splitlines()[1:]:
        parts = [p.strip() for p in line.replace("|", "\t").split("\t")]
        if in_king(parts[0]):
            zips[parts[0]] = [round(float(parts[-2]), 4), round(float(parts[-1]), 4)]

    clinics = []
    for org in index:
        sites: Counter = Counter()
        phones = {}
        for other in by_name[book.clinics[org]["name"].lower()]:
            sites.update(book.clinics[other]["sites"])
            phones |= book.clinics[other]["phones"]
        c = book.clinics[org]
        # Bitmask of insurers with a contract for anything here: "does this plan include my clinic?"
        mask = 0
        for other in by_name[c["name"].lower()]:
            for (carrier,) in book.con.execute("SELECT DISTINCT carrier FROM g WHERE org = ?", [other]).fetchall():
                mask |= 1 << CARRIERS.index(carrier)
        row = {"n": c["name"], "in": mask}
        if sites:
            (zip5, addr, city), _ = sites.most_common(1)[0]
            # Doctors often register a home or past office; a real site has a clinic record or several doctors.
            floor = max(2, 0.1 * sites.most_common(1)[0][1])
            real = {z: town.title() for (z, _, town), n in reversed(sites.most_common()) if n >= floor} or {zip5: city.title()}
            row |= {"c": city.title(), "z": real}
            if phone := phones.get((zip5, addr, city)):
                row["p"] = phone
        if c["national"] and not sites:
            row["ships"] = 1
        clinics.append(row)

    prices, missing = load_prices(nadac_csv, cost_plus_json)
    drugs = [
        {"id": d.id, "name": d.name, "group": "rx", "benefit": f"rx{d.tier}", "per": "30-day fill", "tier": d.tier, **prices[d.id],
         **({"words": d.words} if d.words else {}), **({"note": d.note} if d.note else {}),
         **({"preventive": True} if d.preventive else {}), **({"insulin": True} if d.insulin else {})}
        for d in DRUGS if d.id in prices
    ]

    write("plans.json", {"plans": plans, "designs": designs})
    write("services.json", {"groups": GROUPS, "services": services_out, "drugs": drugs, "facility": book.facility_fees()})
    write("clinics.json", clinics)
    write("zips.json", zips)
    meta = {
        "built": dt.date.today().isoformat(), "year": 2027, "carriers": [{"id": c, "name": CARRIER_INFO[c][0], "full": CARRIER_INFO[c][1], "find": CARRIER_INFO[c][2]} for c in CARRIERS],
        "plans": len(plans), "clinics": len(clinics), "services": len(services_out), "drugs": len(drugs), "prices": sum(coverage.values()), "prices_by_carrier": dict(coverage),
    }
    write("meta.json", meta)
    return {**meta, "drugs_missing": missing}
