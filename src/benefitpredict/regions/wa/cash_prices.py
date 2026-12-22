"""Collect verified WA hospital CMS v3.0.0 discounted cash prices and Cost Plus Drugs cash prices.

Streams hospital machine-readable files directly over HTTP (no giant uncompressed files on disk),
caches compact per-hospital cash summaries in `build/wa-cash/extracted/`, and emits:
  1. `site/wa/data/cash-prices.json` — compact shared WA file for curated services & drugs
     (fits inside GitHub Pages budget).
  2. `build/wa-cash/r2/WA/cash/` — full per-code gzipped JSONs across all CPT/HCPCS/MS-DRG codes
     (excluding CDT D-codes), ready for Cloudflare R2 upload.

Run:
  PYTHONPATH=.:src python3 -m benefitpredict.regions.wa.cash_prices --fetch
  PYTHONPATH=.:src python3 -m benefitpredict.regions.wa.cash_prices   # rebuild from local cache
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import httpx
import ijson

from .king.drugs import COST_PLUS_LABOR, COST_PLUS_SHIPPING
from .king.medicines import MEDICINES

from . import wa_data_root

SITE_OUT = wa_data_root() / "data/cash-prices.json"
CACHE_DIR = Path("build/wa-cash")
EXTRACTED_DIR = CACHE_DIR / "extracted"
R2_OUT = CACHE_DIR / "r2/WA/cash"

# Curated WA hospital CMS v3.0.0 MRFs (excluding the 17 Providence/Swedish/Overlake/PeaceHealth
# hospitals already shipped in site/wa/*/data/hospital-prices.json).
HOSPITALS: list[dict[str, str]] = [
    # King County
    {"id": "valleymed", "county": "king", "name": "UW Medicine Valley Medical Center", "kind": "csv", "hpt": "hpt-valleymed.txt", "match": "valleymed"},
    {"id": "virginia-mason", "county": "king", "name": "Virginia Mason Medical Center", "kind": "csv", "hpt": "hpt-vmfh.txt", "match": "910565539"},
    {"id": "st-anne", "county": "king", "name": "St. Anne Hospital (Burien)", "kind": "json", "hpt": "hpt-vmfh.txt", "match": "910712166"},
    {"id": "st-francis", "county": "king", "name": "St. Francis Hospital (Federal Way)", "kind": "json", "hpt": "hpt-vmfh.txt", "match": "91126"},
    {"id": "st-elizabeth", "county": "king", "name": "St. Elizabeth Hospital (Enumclaw)", "kind": "json", "hpt": "hpt-vmfh.txt", "match": "910715"},
    {"id": "seattle-childrens", "county": "king", "name": "Seattle Children’s Hospital", "kind": "csv", "hpt": "hpt-seattlechildrens.txt", "match": "seattlechildrens"},
    # Pierce County
    {"id": "st-joseph-tacoma", "county": "pierce", "name": "St. Joseph Medical Center (Tacoma)", "kind": "json", "hpt": "hpt-vmfh.txt", "match": "910564491"},
    {"id": "st-anthony", "county": "pierce", "name": "St. Anthony Hospital (Gig Harbor)", "kind": "json", "hpt": "hpt-vmfh.txt", "match": "383769889"},
    {"id": "st-clare", "county": "pierce", "name": "St. Clare Hospital (Lakewood)", "kind": "json", "hpt": "hpt-vmfh.txt", "match": "91148"},
    # Clark County
    {"id": "legacy-salmon-creek", "county": "clark", "name": "Legacy Salmon Creek Medical Center", "kind": "json", "hpt": "hpt-legacyhealth.txt", "match": "salmon"},
    # Skagit & Snohomish Counties
    {"id": "skagit-valley", "county": "skagit", "name": "Skagit Valley Hospital", "kind": "csv", "hpt": "hpt-skagitregionalhealth.txt", "match": "skagit-valley"},
    {"id": "cascade-valley", "county": "snohomish", "name": "Cascade Valley Hospital", "kind": "csv", "hpt": "hpt-skagitregionalhealth.txt", "match": "cascade-valley"},
    # Chelan County
    {"id": "confluence", "county": "chelan", "name": "Confluence Health Hospital", "kind": "csv", "hpt": "hpt-confluencehealth.txt", "match": "confluencehealth"},
    # MultiCare (King, Pierce, Thurston, Spokane, Yakima)
    {"id": "multicare-auburn", "county": "king", "name": "MultiCare Auburn Medical Center", "kind": "csv", "hpt": "hpt-multicare.txt", "match": "multicare-auburn"},
    {"id": "multicare-covington", "county": "king", "name": "MultiCare Covington Medical Center", "kind": "csv", "hpt": "hpt-multicare.txt", "match": "multicare-covington"},
    {"id": "multicare-tacoma-general", "county": "pierce", "name": "MultiCare Tacoma General / Allenmore Hospital", "kind": "csv", "hpt": "hpt-multicare.txt", "match": "tacoma-general-allenmore"},
    {"id": "multicare-good-samaritan", "county": "pierce", "name": "MultiCare Good Samaritan Hospital (Puyallup)", "kind": "csv", "hpt": "hpt-multicare.txt", "match": "good-samaritan-hospital"},
    {"id": "multicare-mary-bridge", "county": "pierce", "name": "MultiCare Mary Bridge Children’s Hospital", "kind": "csv", "hpt": "hpt-multicare.txt", "match": "mary-bridge-childrens"},
    {"id": "multicare-capital", "county": "thurston", "name": "MultiCare Capital Medical Center (Olympia)", "kind": "csv", "hpt": "hpt-multicare.txt", "match": "capital-medical-center"},
    {"id": "multicare-deaconess", "county": "spokane", "name": "MultiCare Deaconess Hospital (Spokane)", "kind": "csv", "hpt": "hpt-multicare.txt", "match": "deaconess-hospital"},
    {"id": "multicare-valley", "county": "spokane", "name": "MultiCare Valley Hospital (Spokane Valley)", "kind": "csv", "hpt": "hpt-multicare.txt", "match": "multicare-valley-hospital"},
    {"id": "multicare-yakima", "county": "yakima", "name": "MultiCare Yakima Memorial Hospital", "kind": "csv", "hpt": "hpt-multicare.txt", "match": "yakima-valley-memorial"},
    # Astria (Yakima)
    {"id": "astria-sunnyside", "county": "yakima", "name": "Astria Sunnyside Hospital", "kind": "csv", "hpt": "hpt-astria.txt", "match": "astria-sunnyside"},
    {"id": "astria-toppenish", "county": "yakima", "name": "Astria Toppenish Hospital", "kind": "csv", "hpt": "hpt-astria.txt", "match": "astria-toppenish"},
]

# CDC Adult Vaccine Price List (private-sector cost per dose; pharmacy or clinic administration fee may be extra).
# Source: https://www.cdc.gov/vaccines-for-children/php/awardees-grantees-clients/vaccine-price-list.html
CDC_VACCINE_URL = "https://www.cdc.gov/vaccines-for-children/php/awardees-grantees-clients/vaccine-price-list.html"
CDC_VACCINES: dict[str, dict] = {
    "flu_shot": {
        "code": "90686",
        "low": 20.49,
        "high": 21.08,
        "source": "CDC Adult Vaccine Price List (private-sector dose cost; pharmacy/clinic administration fee may be extra)",
        "url": CDC_VACCINE_URL,
    },
    "covid_shot": {
        "code": "91320",
        "low": 141.80,
        "high": 202.11,
        "source": "CDC Adult Vaccine Price List (private-sector dose cost; pharmacy/clinic administration fee may be extra)",
        "url": CDC_VACCINE_URL,
    },
}

# Additional Cost Plus Drugs matches for curated WA generic medicines not yet in medicines.py cost_plus.
# Tuple: (name_prefix, exact_strength, exact_form, units, url_substr)
# Non-pill items (Bottle/Pack/Tube/Box) are priced per package, so units MUST be 1.
EXTRA_COST_PLUS: dict[str, tuple[str, str, str, float, str]] = {
    "rx_clonidine": ("Clonidine", "0.1mg", "Tablet", 60, ""),
    "rx_ticagrelor": ("Ticagrelor", "90mg", "Bottle of 60 Tablets", 1, ""),
    "rx_warfarin": ("Warfarin", "5mg", "Tablet", 30, ""),
    "rx_sitagliptin": ("Sitagliptin", "100mg", "Tablet", 30, ""),
    "rx_alendronate": ("Alendronate", "70mg", "Pack of 4 Tablets", 1, ""),
    "rx_lurasidone": ("Lurasidone", "40mg", "Tablet", 30, ""),
    "rx_lithium": ("Lithium", "300mg", "Capsule", 90, ""),
    "rx_hydroxyzine": ("Hydroxyzine", "25mg", "Tablet", 30, ""),
    "rx_atomoxetine": ("Atomoxetine", "40mg", "Capsule", 30, ""),
    "rx_guanfacine": ("Guanfacine", "2mg", "Extended Release Tablet", 30, ""),
    "rx_esomeprazole": ("Esomeprazole", "40mg", "Capsule", 30, ""),
    "rx_naltrexone": ("Naltrexone", "50mg", "Tablet", 30, ""),
    "rx_colchicine": ("Colchicine", "0.6mg", "Tablet", 30, ""),
    "rx_amoxicillin": ("Amoxicillin", "500mg", "Capsule", 30, ""),
    "rx_azithromycin": ("Azithromycin", "250mg", "Pack of 6 Tablets", 1, ""),
    "rx_doxycycline": ("Doxycycline", "100mg", "Capsule", 20, ""),
    "rx_cephalexin": ("Cephalexin", "500mg", "Capsule", 28, ""),
    "rx_oseltamivir": ("Oseltamivir", "75mg", "Capsule", 10, ""),
    "rx_tretinoin": ("Tretinoin", "0.025%", "Tube of Cream", 1, "45g"),
    "rx_estradiol_patch": ("Estradiol (Twice Weekly)", "0.05mg", "Box of 8 Patches", 1, ""),
}


def cash_part(code: str) -> str:
    """Map a billing code into one of 16 privacy-preserving shards (part-a .. part-p)."""
    h = 0
    for ch in code:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return "part-" + "abcdefghijklmnop"[h % 16]


def _valid_code(code: str, code_type: str) -> str | None:
    c = code.strip().upper()
    t = code_type.strip().upper()
    if not c or re.fullmatch(r"D\d{4}", c):  # Exclude CDT dental codes
        return None
    if t in ("CPT", "HCPCS") and (re.fullmatch(r"\d{5}", c) or re.fullmatch(r"[A-CE-Z]\d{4}", c)):
        return c
    if t in ("MS-DRG", "DRG") and re.fullmatch(r"\d{3}", c):
        return f"MS-DRG-{c}"
    return None


def _to_cents(val) -> int | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val).replace("$", "").replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None
    if d <= 0 or d > 1_000_000:
        return None
    return int((d * 100).quantize(Decimal("1")))


def _resolve_mrf_url(hpt_file: str, match: str) -> str:
    p = CACHE_DIR / hpt_file
    for line in p.read_text().splitlines():
        if line.lower().startswith("mrf-url:"):
            u = line.split(":", 1)[1].strip()
            if match.lower() in u.lower():
                return u
    raise ValueError(f"Could not find MRF URL matching {match!r} in {hpt_file}")


class _IterStream(io.RawIOBase):
    """Wrap an httpx byte iterator as a readable binary stream for ijson / csv."""

    def __init__(self, iterator):
        self._iter = iterator
        self._buf = bytearray()

    def readable(self) -> bool:
        return True

    def readinto(self, b):
        while not self._buf:
            try:
                chunk = next(self._iter)
                if chunk:
                    self._buf.extend(chunk)
            except StopIteration:
                return 0
        n = min(len(b), len(self._buf))
        b[:n] = self._buf[:n]
        del self._buf[:n]
        return n


def _bounds(values: set[int]) -> list[int]:
    lo, hi = min(values), max(values)
    return [lo] if lo == hi else [lo, hi]


def _extract_csv(client: httpx.Client, url: str) -> tuple[str, dict[str, list[int]]]:
    cash_by_code: dict[str, set[int]] = defaultdict(set)
    updated = ""
    with client.stream("GET", url) as r:
        r.raise_for_status()
        text_stream = io.TextIOWrapper(io.BufferedReader(_IterStream(r.iter_bytes(65536))), encoding="utf-8-sig", errors="replace", newline="")
        reader = csv.reader(text_stream)
        meta_keys = next(reader, [])
        meta_vals = next(reader, [])
        meta = dict(zip([k.strip().lower() for k in meta_keys], meta_vals))
        updated = meta.get("last_updated_on", "")
        cols = [c.strip().lower() for c in next(reader, [])]
        col_idx = {c: i for i, c in enumerate(cols)}

        cash_col = col_idx.get("standard_charge|discounted_cash")
        if cash_col is None:
            raise ValueError(f"No standard_charge|discounted_cash column in {url}")
        mod_col = col_idx.get("modifiers")
        setting_col = col_idx.get("setting")
        bclass_col = col_idx.get("billing_class")
        code_pairs = [(col_idx[f"code|{i}"], col_idx[f"code|{i}|type"]) for i in range(1, 6) if f"code|{i}" in col_idx and f"code|{i}|type" in col_idx]

        for row in reader:
            if len(row) <= cash_col:
                continue
            if mod_col is not None and mod_col < len(row) and row[mod_col].strip():
                continue
            if bclass_col is not None and bclass_col < len(row) and row[bclass_col].strip().lower() not in ("", "facility", "both"):
                continue
            if setting_col is not None and setting_col < len(row) and row[setting_col].strip().lower() not in ("", "outpatient", "both", "inpatient"):
                continue
            cents = _to_cents(row[cash_col])
            if not cents:
                continue
            codes = []
            for ci, ti in code_pairs:
                if ci < len(row) and ti < len(row):
                    vc = _valid_code(row[ci], row[ti])
                    if vc:
                        codes.append(vc)
            if len(codes) == 1:
                cash_by_code[codes[0]].add(cents)
    return updated, {k: _bounds(v) for k, v in cash_by_code.items()}


def _extract_json(client: httpx.Client, url: str) -> tuple[str, dict[str, list[int]]]:
    cash_by_code: dict[str, set[int]] = defaultdict(set)
    updated = ""
    tail = ""

    def tee(chunks):
        nonlocal updated, tail
        for chunk in chunks:
            if not updated:
                text = tail + chunk.decode("utf-8", errors="ignore")
                m = re.search(r'"last_updated_on"\s*:\s*"([^"]+)"', text)
                if m:
                    updated = m[1]
                    tail = ""
                else:
                    tail = text[-128:]
            yield chunk

    with client.stream("GET", url) as r:
        r.raise_for_status()
        buf = io.BufferedReader(_IterStream(tee(r.iter_bytes(65536))))
        # Stream standard_charge_information items via ijson
        for item in ijson.items(buf, "standard_charge_information.item"):
            codes = []
            for ci in item.get("code_information", []):
                vc = _valid_code(str(ci.get("code", "")), str(ci.get("type", "")))
                if vc:
                    codes.append(vc)
            if len(codes) != 1:
                continue
            code = codes[0]
            for sc in item.get("standard_charges", []):
                if sc.get("modifiers"):
                    continue
                bclass = str(sc.get("billing_class", "")).lower()
                if bclass and bclass not in ("facility", "both"):
                    continue
                cents = _to_cents(sc.get("discounted_cash"))
                if cents:
                    cash_by_code[code].add(cents)
    return updated, {k: _bounds(v) for k, v in cash_by_code.items()}


def fetch_all(limit: int | None = None) -> None:
    EXTRACTED_DIR.mkdir(parents=True, exist_ok=True)
    targets = HOSPITALS[:limit] if limit else HOSPITALS
    todo = []
    for h in targets:
        dest = EXTRACTED_DIR / f"{h['id']}.json"
        if dest.exists():
            d = json.loads(dest.read_text())
            print(f"Cached {h['id']:22s} ({h['county']:10s}): {len(d['cash']):5d} codes")
        else:
            todo.append(h)

    def fetch_one(h: dict[str, str]) -> str | None:
        dest = EXTRACTED_DIR / f"{h['id']}.json"
        url = _resolve_mrf_url(h["hpt"], h["match"])
        print(f"Streaming {h['id']:24s} ({h['kind']}) ...", flush=True)
        try:
            with httpx.Client(headers={"User-Agent": "Mozilla/5.0"}, follow_redirects=True, timeout=240) as client:
                updated, cash = _extract_csv(client, url) if h["kind"] == "csv" else _extract_json(client, url)
            if not updated:
                raise ValueError(f"Missing last_updated_on disclosure date in {url}")
            if not cash:
                raise ValueError(f"Zero cash prices extracted from {url}")
            rec = {
                "id": h["id"],
                "county": h["county"],
                "name": h["name"],
                "updated": updated,
                "source": url,
                "cash": cash,
            }
            dest.write_text(json.dumps(rec, separators=(",", ":")))
            print(f"  -> {h['id']:24s}: {len(cash):5d} codes with cash prices", flush=True)
            return None
        except Exception as e:
            print(f"  !! {h['id']:24s}: FAILED ({e})", flush=True)
            return f"{h['id']}: {e}"

    if todo:
        with ThreadPoolExecutor(6) as pool:
            failed = [err for err in pool.map(fetch_one, todo) if err]
        if failed:
            raise RuntimeError(f"Failed to extract {len(failed)} hospital(s): {'; '.join(failed)}")


def _cost_plus_extras() -> dict[str, dict]:
    cp_path = CACHE_DIR / "costplus.json"
    if not cp_path.exists():
        return {}
    catalog = json.loads(cp_path.read_text())["results"]
    existing_ids = {id_ for m in MEDICINES if m.cost_plus for id_, kind, _ in m.versions() if kind == "generic"}
    out = {}
    for drug_id, (name, strength, form, units, url_substr) in EXTRA_COST_PLUS.items():
        if drug_id in existing_ids:
            continue
        hits = []
        for x in catalog:
            mn = x["medication_name"].lower()
            if not mn.startswith(name.lower()):
                continue
            if "-" not in name and "/" in mn:
                continue
            st = x["strength"].replace(" ", "").lower()
            if st != strength.lower():
                continue
            if x["form"].strip().lower() != form.lower():
                continue
            if url_substr and url_substr.lower() not in x["url"].lower():
                continue
            if x.get("pill_nonpill") == "Non-pill" and units != 1:
                raise ValueError(f"{drug_id}: Non-pill package item must use units=1, got {units}")
            try:
                p = float(x["unit_price"].strip("$").replace(",", ""))
            except ValueError:
                continue
            hits.append((p, x["url"]))
        if hits:
            price, url = min(hits)
            out[drug_id] = {
                "cash": round(price * units + COST_PLUS_LABOR + COST_PLUS_SHIPPING, 2),
                "url": url,
            }
    return out


def package() -> None:
    missing = [h["id"] for h in HOSPITALS if not (EXTRACTED_DIR / f"{h['id']}.json").exists()]
    if missing:
        raise RuntimeError(f"Incomplete hospital cash cache; missing {len(missing)} hospital(s): {', '.join(missing)}")
    # Curated single-code services in site/wa/king/data/services.json (or R2 stage) plus preventive vaccine codes
    wa_root = wa_data_root()
    king_services = json.loads((wa_root / "king/data/services.json").read_text())["services"]
    curated_codes = {s["codes"][0] for s in king_services if len(s.get("codes", [])) == 1}
    curated_codes.update(v["code"] for v in CDC_VACCINES.values())

    by_county: dict[str, list[dict]] = defaultdict(list)
    r2_by_code: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    total_extracted_codes = 0

    for p in sorted(EXTRACTED_DIR.glob("*.json")):
        rec = json.loads(p.read_text())
        county = rec["county"]
        cash_map = rec["cash"]
        if not cash_map:
            raise RuntimeError(f"Empty cash price map in {p.name}")
        total_extracted_codes += len(cash_map)

        # Compact curated slice for GitHub Pages (preserve [min, max] when a hospital lists multiple cash prices)
        curated_slice = {
            c: (vals[0] if vals[0] == vals[-1] else [vals[0], vals[-1]])
            for c, vals in cash_map.items()
            if c in curated_codes
        }
        if curated_slice:
            by_county[county].append({
                "id": rec["id"],
                "name": rec["name"],
                "updated": rec["updated"],
                "source": rec["source"],
                "cash": curated_slice,
            })

        # Full R2 slice across ALL CPT/HCPCS/MS-DRG codes
        for code, vals in cash_map.items():
            r2_by_code[code][county].append({
                "id": rec["id"],
                "name": rec["name"],
                "cents": vals,
            })

    # Also fold existing 17 hospital-prices.json hospitals into R2 export
    for hp_path in sorted(wa_root.glob("*/data/hospital-prices.json")):
        county = hp_path.parent.parent.name
        d = json.loads(hp_path.read_text())
        for hid, h in d.get("hospitals", {}).items():
            for code, rows in h.get("rows", {}).items():
                cents = {c for row in rows if row.get("kind") == "cash" for c in row.get("cents", [])}
                if cents:
                    r2_by_code[code][county].append({"id": hid, "name": h["hospital"], "cents": _bounds(cents)})

    extra_drugs = _cost_plus_extras()
    site_payload = {
        "checked": date.today().isoformat(),
        "drugs": extra_drugs,
        "vaccines": CDC_VACCINES,
        "hospitals": dict(sorted(by_county.items())),
    }
    SITE_OUT.parent.mkdir(parents=True, exist_ok=True)
    site_text = json.dumps(site_payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    SITE_OUT.write_text(site_text)

    # Write 16 privacy-preserving hash-sharded gzipped JSONs (part-a .. part-p) so lookups never
    # transmit an individual billing code in the request URL.
    if R2_OUT.exists():
        for old in R2_OUT.glob("*.json.gz"):
            old.unlink()
    R2_OUT.mkdir(parents=True, exist_ok=True)
    shards: dict[str, dict[str, dict]] = defaultdict(dict)
    for code, counties_map in r2_by_code.items():
        shards[cash_part(code)][code] = dict(sorted(counties_map.items()))
    r2_bytes = 0
    for part_name, shard_data in sorted(shards.items()):
        raw = json.dumps(shard_data, ensure_ascii=False, separators=(",", ":")).encode()
        gz = gzip.compress(raw, compresslevel=6, mtime=0)
        (R2_OUT / f"{part_name}.json.gz").write_bytes(gz)
        r2_bytes += len(gz)

    print(
        f"Wrote {SITE_OUT} ({len(site_text):,} bytes): "
        f"{len(extra_drugs)} extra Cost Plus drugs, "
        f"{sum(len(v) for v in by_county.values())} new WA hospitals across {len(by_county)} counties"
    )
    print(
        f"Wrote {R2_OUT}: {len(r2_by_code):,} unique billing codes across {len(shards)} privacy shards ({r2_bytes:,} bytes gzipped total)"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fetch", action="store_true", help="Stream hospital MRFs into local cache")
    ap.add_argument("--limit", type=int, default=None, help="Limit number of hospitals to fetch")
    args = ap.parse_args()
    if args.fetch:
        fetch_all(limit=args.limit)
    package()


if __name__ == "__main__":
    main()
