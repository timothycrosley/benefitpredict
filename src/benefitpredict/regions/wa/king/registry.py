"""Who and where: the federal provider registry (NPPES) reduced to what King County shoppers need."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path

import duckdb

NPPES_PAGE = "https://download.cms.gov/nppes/NPI_Files.html"

# 980xx/981xx ZIPs that are not in King County (Kitsap, Snohomish).
_NOT_KING = {"98012", "98020", "98021", "98026", "98036", "98037", "98043", "98046", "98061", "98080", "98082", "98087", "98110"}

# National suppliers and labs that serve King County without a registered local address.
NATIONAL: dict[str, tuple[str, str]] = {
    "byram": ("Byram Healthcare", "dme"),
    "apria": ("Apria Healthcare", "dme"),
    "lincare": ("Lincare", "dme"),
    "edgepark": ("Edgepark Medical Supplies", "dme"),
    "rgh enterprises": ("Edgepark Medical Supplies", "dme"),
    "aeroflow": ("Aeroflow Health", "dme"),
    "ccs medical": ("CCS Medical", "dme"),
    "edwards health care": ("Edwards Health Care Services", "dme"),
    "solara medical": ("Solara Medical Supplies", "dme"),
    "advanced diabetes supply": ("Advanced Diabetes Supply", "dme"),
    "united states medical supply": ("US Med", "dme"),
    "performance modalities": ("Performance Home Medical", "dme"),
    "norco": ("Norco Medical", "dme"),
    "bellevue healthcare": ("Bellevue Healthcare", "dme"),
    "quest diagnostics": ("Quest Diagnostics", "lab"),
    "laboratory corporation of america": ("Labcorp", "lab"),
    "labcorp": ("Labcorp", "lab"),
    "dynacare northwest": ("Labcorp (Dynacare Northwest)", "lab"),
}


def in_king(zip5: str) -> bool:
    return zip5[:3] in ("980", "981") and zip5 not in _NOT_KING


def build_registry(nppes_zip: Path, out: Path, *, statewide: bool = False) -> int:
    """Stream the ~10 GB registry CSV once; keep local providers and national suppliers. The legacy king column marks local records."""
    rows: list[tuple] = []
    with zipfile.ZipFile(nppes_zip) as zf:
        name = next(n for n in zf.namelist() if re.search(r"npidata_pfile_\d+-\d+\.csv$", n, re.I))
        with zf.open(name) as raw:
            reader = csv.reader(io.TextIOWrapper(raw, encoding="utf-8", errors="replace"))
            ix = {h: i for i, h in enumerate(next(reader))}
            col = lambda h: ix[h]  # noqa: E731
            c_zip = col("Provider Business Practice Location Address Postal Code")
            c_state = col("Provider Business Practice Location Address State Name")
            c_org = col("Provider Organization Name (Legal Business Name)")
            c_dead, c_live = col("NPI Deactivation Date"), col("NPI Reactivation Date")
            tax = [ix[f"Healthcare Provider Taxonomy Code_{i}"] for i in range(1, 16)]
            keep = [
                col("NPI"), col("Entity Type Code"), c_org,
                col("Provider Other Organization Name"),
                col("Provider Last Name (Legal Name)"), col("Provider First Name"), col("Provider Credential Text"),
                col("Provider First Line Business Practice Location Address"),
                col("Provider Business Practice Location Address City Name"),
                col("Provider Business Practice Location Address State Name"),
                col("Provider Business Practice Location Address Telephone Number"),
            ]
            for r in reader:
                zip5 = r[c_zip][:5]
                org = r[c_org].lower()
                national = bool(org) and any(org.startswith(k) for k in NATIONAL)
                local = r[c_state] == "WA" if statewide else in_king(zip5)
                if not (local or national) or (r[c_dead] and not r[c_live]):
                    continue
                rows.append((*(r[i].strip() for i in keep), zip5, " ".join(r[i] for i in tax if r[i]), local))
    out.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE reg(npi VARCHAR, kind VARCHAR, org VARCHAR, dba VARCHAR, last VARCHAR, first VARCHAR, cred VARCHAR,"
        " addr VARCHAR, city VARCHAR, state VARCHAR, phone VARCHAR, zip VARCHAR, tax VARCHAR, king BOOLEAN)"
    )
    tmp = out.with_suffix(".csv")
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)
    con.execute(f"COPY reg FROM '{tmp}' (FORMAT csv, HEADER false, NULL '\\N', FORCE_NOT_NULL (org,dba,last,first,cred,addr,city,state,phone,zip,tax))")
    con.execute(f"COPY reg TO '{out}' (FORMAT parquet)")
    tmp.unlink()
    return len(rows)
