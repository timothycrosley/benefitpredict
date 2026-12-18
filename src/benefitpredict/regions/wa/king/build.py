"""Write the static data files the website reads."""

from __future__ import annotations

import datetime as dt
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from benefitpredict.regions.wa.king import benefits
from benefitpredict.regions.wa.king.druglists import LISTS, drug_coverage, list_dates, list_for
from benefitpredict.regions.wa.king.drugs import load_drugs
from benefitpredict.regions.wa.king.filings import marketplace_filings
from benefitpredict.regions.wa.king.networks import HOSPITAL_SYSTEMS, NOT_IN_NETWORK, bluecard_confirmed, hospital_system, needs_referral
from benefitpredict.regions.wa.king.prices import AMBETTER_SELECT, BLUECARD, CARRIERS, SOURCES, PriceBook, summarize, tidy_name
from benefitpredict.regions.wa.king.registry import in_king
from benefitpredict.regions.wa.king.services import GROUPS, SERVICES, Service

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
    "lifewise": ("LifeWise", "LifeWise Health Plan of Washington", "https://www.lifewise.com/"),
    AMBETTER_SELECT: ("Ambetter", "Ambetter Cascade Select", "https://www.ambetterhealth.com/en/wa/find-a-doctor/"),
}

# Below this many clinics an insurer's own "typical" price is too thin to trust.
MIN_CLINICS = 3


# Clinics and doctors carry one bit per insurer, then one for BlueCard and one for "Kaiser, by referral".
REFERRAL_BIT = len(SOURCES)


def network_bit(carrier: str, clinic: str) -> int:
    if carrier == BLUECARD and bluecard_confirmed(clinic):
        carrier = "regence"
    return 1 << (REFERRAL_BIT if needs_referral(carrier, clinic) else SOURCES.index(carrier))


def short_name(plan: dict) -> str:
    """Drop the insurer prefix the site already shows: 'Regence Cascade Bronze' -> 'Cascade Bronze'."""
    name = plan["name"]
    for prefix in ("UnitedHealthcare of Oregon, Inc. ", "Community Health Plan of Washington ", "Premera Blue Cross ", "Kaiser Permanente ", "Ambetter ", "BridgeSpan ", "Molina ", "Regence ", "Wellpoint ", "LifeWise ", "UHC "):
        name = name.removeprefix(prefix)
    return name


def plan_rows(filings: list[dict], year: int = 2027) -> tuple[list[dict], dict[str, dict]]:
    plans, designs = [], {}
    for f in filings:
        key, design = benefits.design_for(f["id"], f["name"], f["metal"], year)
        designs[key] = design
        row = {**f, "name": short_name(f), "design": key}
        row["drugs"] = f"{list_for(f)}@{year}"
        if f["carrier"] == "ambetter" and "Cascade Select" in f["name"]:
            row["net"] = AMBETTER_SELECT
        if f["metal"] in ("Bronze", "Catastrophic") or design.get("hsa"):
            row["hsa"] = True
        if f["metal"] == "Silver":
            row["csr"] = "standard" if f["standard"] else "unknown"
            if year == 2026 and f["id"] in benefits.SILVER_LIMITS_2026:
                row["csr"] = "limits"
        # State premium help needs a Cascade Silver/Gold plan from an insurer that also sells Cascade Bronze.
        if f["standard"] and f["metal"] in ("Silver", "Gold") and f["carrier"] != "wellpoint":
            row["state_aid"] = True
        if video := benefits.virtual_care(f, design, year):
            row["virtual"] = video
        if booklet := benefits.BY_YEAR[year]["booklets"].get(f["id"]):
            row["source"] = booklet
        plans.append(row)
    for level, design in benefits.BY_YEAR[year]["csr"].items():
        designs[f"silver{level}"] = design
    benefits.add_limits(designs, year)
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
    summary = dict(summary)
    summary.pop(BLUECARD, None)  # only some of these are in network in King County
    solid = [v["mid"] for c, v in summary.items() if c != AMBETTER_SELECT and v["n"] >= MIN_CLINICS] or [v["mid"] for v in summary.values() if v["n"] >= MIN_CLINICS]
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


# Census 2025 Gazetteer, Washington places (INTPTLAT, INTPTLONG rounded to 4 decimals).
# https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_gaz_place_53.txt
# Reviewed city points for large rural ZIPs where the ZIP point is far outside
# town, and cities with clinic groups reporting only a non-geographic ZIP.
CITY_POINTS = {
    "Bothell": [47.7735, -122.2044],
    "Carnation": [47.6442, -121.9007],
    "Enumclaw": [47.2022, -121.9890],
    "Kirkland": [47.6967, -122.2042],
    "Maple Valley": [47.3671, -122.0348],
    "North Bend": [47.4880, -121.7688],
    "Seattle": [47.6193, -122.3515],
    "Snoqualmie": [47.5432, -121.8686],
}
RURAL_ZIPS = {"98014", "98022", "98038", "98045", "98065"}


def clinic_locations(clinics: list[dict], zips: dict) -> dict:
    """Map-only overrides for area markers. Never infer individual offices or change distance estimates."""
    towns = defaultdict(set)
    candidates = RURAL_ZIPS.copy()
    for clinic in clinics:
        sites = clinic.get("z", {})
        if not any(code in zips for code in sites):
            candidates.update(sites)
        for code, town in sites.items():
            towns[code].add(town)
    points = {}
    for code in sorted(candidates):
        if len(towns[code]) == 1:
            town = next(iter(towns[code]))
            if town in CITY_POINTS:
                points[code] = CITY_POINTS[town]
    return points


def _hospital_file_fee(path: Path, codes: list[tuple[str, int]]) -> dict[str, float] | None:
    if len(codes) != 1 or not path.exists():
        return None
    code = codes[0][0]
    hp = json.loads(path.read_text(encoding="utf-8"))
    vals = []
    for hname, h in hp.get("hospitals", {}).items():
        seen = set()
        for r in h.get("rows", {}).get(code, []):
            if r.get("kind") == "rate" and r.get("setting") == "outpatient":
                for c in r.get("cents", []):
                    key = (hname, r.get("label", ""), c)
                    if key not in seen:
                        seen.add(key)
                        vals.append(c / 100)
    if len(vals) < 3:
        return None
    vals.sort()
    mid = vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2
    return {"low": float(round(vals[0])), "typical": float(round(mid)), "high": float(round(vals[-1]))}


def build(parquet_dir: Path, druglists: Path, nadac_csv: Path, cost_plus_json: Path, zcta_txt: Path, site: Path) -> dict:
    out = site / "data"
    (out / "prices").mkdir(parents=True, exist_ok=True)

    def write(name: str, payload) -> None:
        (out / name).write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    plans, designs = plan_rows(marketplace_filings())
    book = PriceBook(parquet_dir, parquet_dir / "registry.parquet")

    # One entry per clinic name: systems like Swedish bill under several tax ids.
    by_name: dict[str, list[str]] = defaultdict(list)
    for org, c in book.clinics.items():
        by_name[c["name"].lower()].append(org)
    size = lambda org: len(book.clinics[org]["people"]) + sum(book.clinics[org]["orgs"].values())  # noqa: E731
    lead = {org: max(orgs, key=size) for orgs in by_name.values() for org in orgs}

    index: dict[str, int] = {}
    clinic_prices = {}
    services_out, coverage = [], Counter()
    for s in SERVICES:
        raw = drop_outliers(book.service_prices(s))
        merged: dict[str, dict[str, float]] = defaultdict(dict)
        for org in sorted(raw, key=size):  # larger groups overwrite smaller ones
            if _sells_equipment(book, org, s):
                merged[lead[org]].update(raw[org])
        for org, row in merged.items():
            if BLUECARD in row and bluecard_confirmed(book.clinics[org]["name"]):
                row.setdefault("regence", row.pop(BLUECARD))
        summary = summarize(merged)
        if not summary:
            raise RuntimeError(f"No prices at all for {s.id}")
        row = {
            "id": s.id, "name": s.name, "group": s.group, "benefit": s.benefit, "per": s.per,
            "codes": [f"{c}×{q}" if q > 1 else c for c, q in s.codes], "price": estimates(summary),
        }
        for attr in ("words", "note", "preventive", "facility", "visit", "alt"):
            if getattr(s, attr):
                row[attr] = getattr(s, attr)
        # Hospitals bill their own fee on top for scans and procedures; visits with one built in are separate.
        if s.benefit in ("xray", "imaging", "surgery") and not s.facility:
            fee = book.hospital_price(s) or _hospital_file_fee(out / "hospital-prices.json", s.codes)
            if fee:
                row["hospital"] = fee
        if s.listed:
            row["clinics"] = len(merged)
            table = []
            for org in sorted(merged, key=size, reverse=True):  # ties in price show bigger clinics first
                prices = merged[org]
                i = index.setdefault(org, len(index))
                table.append([i, *(prices.get(c, 0) for c in SOURCES)])
                coverage.update(prices.keys())
            clinic_prices[s.id] = table
            write(f"prices/{s.id}.json", table)
        services_out.append(row)

    write("clinic-prices.json", clinic_prices)
    zips = {}
    for line in zcta_txt.read_text(encoding="utf-8").splitlines()[1:]:
        parts = [p.strip() for p in line.replace("|", "\t").split("\t")]
        if in_king(parts[0]):
            zips[parts[0]] = [round(float(parts[-2]), 4), round(float(parts[-1]), 4)]

    # Kaiser is left out: groups it doesn't price are seen by referral anyway.
    unpriced = {c: book.unpriced(c) for c in CARRIERS if c != "kaiser"}
    members = set(book.con.execute("SELECT DISTINCT org, carrier FROM g").fetchall())
    clinics = []
    for org in index:
        sites: Counter = Counter()
        phones = {}
        offices = set()
        for other in by_name[book.clinics[org]["name"].lower()]:
            sites.update(book.clinics[other]["sites"])
            phones |= book.clinics[other]["phones"]
            offices |= book.clinics[other]["offices"]
        c = book.clinics[org]
        # Bitmask of insurers with a contract for anything here: "does this plan include my clinic?"
        mask = 0
        for other in by_name[c["name"].lower()]:
            for (carrier,) in book.con.execute("SELECT DISTINCT carrier FROM g WHERE org = ?", [other]).fetchall():
                mask |= network_bit(carrier, c["name"])
        row = {"n": c["name"], "in": mask}
        if hospital_system(c["name"]):
            row["h"] = 1
        # Same bits again for insurers that list this clinic in their network but left its prices out.
        missing_price = 0
        for carrier, orgs in unpriced.items():
            listed = [o for o in by_name[c["name"].lower()] if (o, carrier) in members]
            if listed and all(o in orgs for o in listed):
                missing_price |= 1 << SOURCES.index(carrier)
        if missing_price:
            row["u"] = missing_price
        if sites:
            (zip5, addr, city), _ = sites.most_common(1)[0]
            # Doctors often register a home or past office; a real site has a clinic record or several doctors.
            floor = max(2, 0.1 * sites.most_common(1)[0][1])
            real = {z: town.title() for (z, a, town), n in reversed(sites.most_common())
                    if n >= floor or (z, a, town) in offices} or {zip5: city.title()}
            phone = phones.get((zip5, addr, city))
            towns = Counter(town for _, _, town in offices)
            if len(offices) > 1:
                # A multi-office group is shown in the city with most of its offices.
                city = max(towns, key=lambda t: (towns[t], t == city, t))
            row |= {"c": city.title(), "z": real}
            if phone:
                row["p"] = phone
        if c["national"] and not sites:
            row["ships"] = 1
        clinics.append(row)

    # Doctors by name, so people can check their own. [npi, name, clinic, insurers]; bits as in clinics.
    doctors, places = [], {}
    for npi, first, last, cred, org, carriers in book.con.execute(
        "SELECT r.npi, r.first, r.last, r.cred, arg_max(o.org, o.n), list(DISTINCT [g.carrier, g.org]) FROM reg r JOIN g USING (npi)"
        " JOIN (SELECT npi, org, count(DISTINCT carrier) n FROM g GROUP BY 1, 2) o USING (npi)"
        " WHERE r.kind = '1' AND r.king AND r.last <> '' GROUP BY ALL ORDER BY r.last, r.first"
    ).fetchall():
        title = re.sub(r"[^A-Za-z, -]", "", cred).strip(" ,")
        name = f"{tidy_name(first)} {tidy_name(last)}" + (f", {title}" if 0 < len(title) <= 12 else "")
        doctors.append([npi, name, places.setdefault(book.clinics[org]["name"], len(places)), sum({network_bit(c, book.clinics[o]["name"]) for c, o in carriers})])

    drugs, missing = load_drugs(nadac_csv, cost_plus_json)
    on_list = drug_coverage(druglists)
    for d in drugs:
        d["on"] = on_list[d["id"]]

    # Keep historical premiums for year-over-year comparisons.
    old_plans, old_designs = plan_rows(marketplace_filings(2026), 2026)
    # For people with "some generic" rather than a named drug: the middle of our everyday generics.
    everyday = [d["price"] for d in drugs if d["tier"] == 1 and not d.get("preventive")]
    drugs.insert(0, {
        "id": "rx_generic", "name": "Everyday generic prescription", "group": "rx", "benefit": "rx1", "per": "30-day fill", "tier": 1,
        "price": round(statistics.median(everyday), 2), "any_generic": True, "words": "medicine medication pill tier 1 any common",
        "note": "Uses your plan's generic copay if it has one. Otherwise it's a typical price for common generics. Pick your exact medicine for a closer estimate.",
    })

    write("plans.json", {"2026": {"plans": old_plans, "designs": old_designs}, "2027": {"plans": plans, "designs": designs}})
    write("services.json", {"groups": GROUPS, "services": services_out, "drugs": drugs, "facility": book.facility_fees(), "listDates": list_dates(druglists), "lists": {f"{name}@{y}": url for name, years in LISTS.items() for y, url in years.items()}})
    write("clinics.json", clinics)
    write("doctors.json", {"places": list(places), "doctors": doctors})
    write("zips.json", zips)
    write("clinic-locations.json", clinic_locations(clinics, zips))
    meta = {
        "built": dt.date.today().isoformat(), "year": 2027, "carriers": [{"id": c, "name": CARRIER_INFO[c][0], "full": CARRIER_INFO[c][1], "find": CARRIER_INFO[c][2]} for c in CARRIERS],
        "plans": len(plans), "clinics": len(clinics), "doctors": len(doctors), "services": len(services_out), "drugs": len(drugs), "prices": sum(n for c, n in coverage.items() if c != BLUECARD),
        "off_network": {c: {"source": src, "systems": list(systems), "match": [HOSPITAL_SYSTEMS[x] for x in systems]} for c, (src, systems) in NOT_IN_NETWORK.items()},
         "prices_by_carrier": dict(coverage),
    }
    write("meta.json", meta)
    return {**meta, "drugs_missing": missing}
