"""Ingest WA HCA ProviderOne (Apple Health) enrolled locations and NPIs for a WA county.

Uses WA HCA's public unauthenticated FHIR R4 Provider Directory API:
  https://wa.fhir.mhbapp.com/pd/api/v1/

Matches enrolled NPIs and location/organization names against the county's existing
doctors.json, clinics.json, and pharmacies.json, and writes a compact
`apple-providerone.json` alongside the county data files.

Resumable: per-ZIP raw extracts are cached under `build/apple-health/providerone/<county>/`.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
import json
from pathlib import Path
import re
import time
import urllib.error
import urllib.request

FHIR_BASE = "https://wa.fhir.mhbapp.com/pd/api/v1"
CACHE_ROOT = Path("build/apple-health/providerone")
DATA_ROOT = Path("build/wa-site-r2/WA")

STOP_WORDS = {
    "inc", "llc", "pllc", "ps", "pc", "md", "do", "dds", "dmd", "np", "pa",
    "clinic", "clinics", "medical", "center", "health", "healthcare", "group",
    "associates", "services", "hospital", "pharmacy", "the", "of", "and", "at",
    "wa", "washington", "seattle", "bellevue", "king", "county",
}


def norm_name(text: str) -> str:
    """Normalize a facility or organization name for conservative matching."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


def core_tokens(text: str) -> set[str]:
    return {t for t in norm_name(text).split() if len(t) > 2 and t not in STOP_WORDS}


def fetch_json(url: str, retries: int = 3, timeout: int = 25) -> dict:
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url,
                headers={"Accept": "application/fhir+json, application/json", "User-Agent": "BenefitPredict/1.0"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.load(resp)
        except Exception as exc:
            last_err = exc
            time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def fetch_zip(zip_code: str, cache_dir: Path, max_pages: int = 40) -> dict:
    cache_file = cache_dir / f"{zip_code}.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text())
    legacy_king = CACHE_ROOT / "king" / f"{zip_code}.json"
    if legacy_king.exists():
        data = json.loads(legacy_king.read_text())
        cache_file.write_text(json.dumps(data))
        return data

    url = (
        f"{FHIR_BASE}/Location?address-postalcode={zip_code}"
        "&_count=100&_include=Location:organization&_format=json"
    )
    npis: set[str] = set()
    names: set[str] = set()
    locations = 0
    pages = 0

    while url and pages < max_pages:
        bundle = fetch_json(url)
        pages += 1
        for entry in bundle.get("entry") or []:
            res = entry.get("resource") or {}
            rtype = res.get("resourceType")
            if rtype == "Location":
                locations += 1
                if res.get("name"):
                    names.add(str(res["name"]).strip())
            elif rtype == "Organization":
                if res.get("name"):
                    names.add(str(res["name"]).strip())
                for ident in res.get("identifier") or []:
                    val = str(ident.get("value") or "").strip()
                    if len(val) == 10 and val.isdigit():
                        npis.add(val)
        nxt = next((l.get("url") for l in (bundle.get("link") or []) if l.get("relation") == "next"), None)
        url = nxt

    result = {
        "zip": zip_code,
        "locations": locations,
        "pages": pages,
        "npis": sorted(npis),
        "names": sorted(names),
    }
    cache_file.write_text(json.dumps(result))
    return result


def match_county(county_dir: Path, zip_records: list[dict]) -> dict:
    all_npis: set[str] = set()
    names_by_zip: dict[str, set[str]] = {}
    all_norm_names: set[str] = set()
    total_locations = 0

    for rec in zip_records:
        total_locations += rec.get("locations", 0)
        all_npis.update(rec.get("npis", []))
        zset = names_by_zip.setdefault(rec["zip"], set())
        for name in rec.get("names", []):
            nn = norm_name(name)
            if nn:
                zset.add(nn)
                all_norm_names.add(nn)

    # Match doctors: separate direct 10-digit NPI matches from practice-name-only matches
    matched_doctor_npis: set[str] = set()
    matched_doctor_practice_npis: set[str] = set()
    doctors_file = county_dir / "doctors.json"
    if doctors_file.exists():
        doctors_data = json.loads(doctors_file.read_text())
        places = doctors_data.get("places", [])
        matched_place_idx: set[int] = set()
        for idx, pname in enumerate(places):
            pn = norm_name(pname)
            if pn and pn in all_norm_names:
                matched_place_idx.add(idx)
        for row in doctors_data.get("doctors", []):
            npi = str(row[0])
            if npi in all_npis:
                matched_doctor_npis.add(npi)
            elif len(row) > 2 and row[2] in matched_place_idx:
                matched_doctor_practice_npis.add(npi)

    # Match pharmacies by exact 10-digit NPI or normalized name in same ZIP
    matched_pharmacy_npis: set[str] = set()
    pharm_file = county_dir / "pharmacies.json"
    if pharm_file.exists():
        pharm_data = json.loads(pharm_file.read_text())
        for row in pharm_data.get("rows", []):
            npi = str(row.get("npi") or "")
            z = str(row.get("zip") or "")
            rn = norm_name(row.get("name") or "")
            if npi and npi in all_npis:
                matched_pharmacy_npis.add(npi)
            elif rn and rn in names_by_zip.get(z, set()):
                if npi:
                    matched_pharmacy_npis.add(npi)

    # Match clinics by exact normalized name or high-confidence token overlap in same ZIP
    matched_clinics: set[str] = set()
    clinics_file = county_dir / "clinics.json"
    if clinics_file.exists():
        clinics_data = json.loads(clinics_file.read_text())
        for clinic in clinics_data:
            cname = clinic.get("n") or ""
            cn = norm_name(cname)
            if not cn:
                continue
            if cn in all_norm_names:
                matched_clinics.add(cname)
                continue
            ctoks = core_tokens(cname)
            if len(ctoks) < 2:
                continue
            for z in (clinic.get("z") or {}).keys():
                for cand in names_by_zip.get(z, set()):
                    if cn in cand or cand in cn:
                        matched_clinics.add(cname)
                        break
                if cname in matched_clinics:
                    break

    matched_npis = sorted(matched_doctor_npis | matched_pharmacy_npis)
    return {
        "source": f"{FHIR_BASE}/",
        "sourceLabel": "WA HCA ProviderOne FHIR Provider Directory",
        "checked": date.today().isoformat(),
        "npis": matched_npis,
        "practiceNpis": sorted(matched_doctor_practice_npis),
        "clinics": sorted(matched_clinics),
        "stats": {
            "zips": len(zip_records),
            "locations": total_locations,
            "orgNpis": len(all_npis),
            "matchedDoctors": len(matched_doctor_npis),
            "matchedDoctorsByPractice": len(matched_doctor_practice_npis),
            "matchedPharmacies": len(matched_pharmacy_npis),
            "matchedClinics": len(matched_clinics),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--county", default="king", help="WA county slug (default: king)")
    parser.add_argument("--all-counties", action="store_true", help="Fetch and match all 39 WA counties")
    parser.add_argument("--workers", type=int, default=12, help="Concurrent FHIR ZIP workers")
    parser.add_argument("--max-pages", type=int, default=20, help="Max pages per ZIP")
    args = parser.parse_args()

    counties = (
        sorted(p.parent.parent.name for p in DATA_ROOT.glob("*/data/zips.json"))
        if args.all_counties
        else [args.county]
    )
    county_zips: dict[str, list[str]] = {
        c: sorted(json.loads((DATA_ROOT / c / "data/zips.json").read_text()).keys())
        for c in counties
    }
    unique_zips = sorted({z for zs in county_zips.values() for z in zs})
    cache_dir = CACHE_ROOT / "zips"
    cache_dir.mkdir(parents=True, exist_ok=True)

    print(
        f"Fetching WA HCA ProviderOne locations for {len(counties)} count{'y' if len(counties) == 1 else 'ies'} "
        f"({len(unique_zips)} unique ZIPs)...",
        flush=True,
    )
    by_zip: dict[str, dict] = {}
    errors: dict[str, str] = {}

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(fetch_zip, z, cache_dir, args.max_pages): z for z in unique_zips}
        done = 0
        for fut in as_completed(futures):
            z = futures[fut]
            done += 1
            try:
                rec = fut.result()
                by_zip[z] = rec
                if done % 40 == 0 or done == len(unique_zips):
                    print(f"  [{done}/{len(unique_zips)}] last={z} locs={rec['locations']} npis={len(rec['npis'])}", flush=True)
            except Exception as exc:
                errors[z] = str(exc)
                print(f"  [{done}/{len(unique_zips)}] ERROR {z}: {exc}", flush=True)

    totals = {"counties": 0, "doctors": 0, "pharmacies": 0, "clinics": 0}
    for c in counties:
        county_dir = DATA_ROOT / c / "data"
        recs = [by_zip[z] for z in county_zips[c] if z in by_zip]
        out = match_county(county_dir, recs)
        c_errs = [f"{z}: {errors[z]}" for z in county_zips[c] if z in errors]
        if c_errs:
            out["errors"] = c_errs
        out_path = county_dir / "apple-providerone.json"
        out_path.write_text(json.dumps(out, separators=(",", ":")))
        totals["counties"] += 1
        totals["doctors"] += out["stats"]["matchedDoctors"]
        totals["pharmacies"] += out["stats"]["matchedPharmacies"]
        totals["clinics"] += out["stats"]["matchedClinics"]
    print(f"Done! {json.dumps(totals)} (zip errors: {len(errors)})", flush=True)


if __name__ == "__main__":
    main()
