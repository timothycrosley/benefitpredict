"""Local Parquet + DuckDB warehouse for instant (<50ms) queries across ALL billing codes and providers."""

from __future__ import annotations

import shutil
import ssl
import subprocess
from collections.abc import Callable
from pathlib import Path

import duckdb
import httpx

from benefitpredict.cache import get_cache_dir


def get_raw_dir() -> Path:
    d = get_cache_dir() / "raw"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_parquet_dir() -> Path:
    d = get_cache_dir() / "parquet"
    d.mkdir(parents=True, exist_ok=True)
    return d


def find_ingest_binary() -> Path:
    """Locate the compiled Rust `benefitpredict-ingest` binary."""
    # 1. Project-local release build
    repo_root = Path(__file__).resolve().parents[2]
    candidates = [
        repo_root / "ingest" / "target" / "release" / "benefitpredict-ingest",
        repo_root / "ingest" / "target" / "debug" / "benefitpredict-ingest",
    ]
    for c in candidates:
        if c.exists():
            return c
    on_path = shutil.which("benefitpredict-ingest")
    if on_path:
        return Path(on_path)
    raise FileNotFoundError(
        "Rust binary `benefitpredict-ingest` not found. Build it with:\n"
        "  cargo build --release --manifest-path ingest/Cargo.toml"
    )


def download_mrf(
    url: str,
    dest_path: Path,
    *,
    force: bool = False,
    rate_file: bool = False,
    verify: ssl.SSLContext | None = None,
    on_progress: Callable[[int, int | None], None] | None = None,
) -> Path:
    """Optionally require usable prices before accepting a cached or new MRF."""
    if rate_file:
        from .rate_inputs import has_payload

    if dest_path.exists() and not force:
        if rate_file and not has_payload(dest_path):
            raise ValueError("Cached rate file has no usable prices")
        return dest_path

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
    downloaded = 0

    with httpx.Client(timeout=httpx.Timeout(60.0, read=600.0), follow_redirects=True, verify=verify or True) as client:
        with client.stream("GET", url) as resp:
            resp.raise_for_status()
            total_hdr = resp.headers.get("content-length")
            total = int(total_hdr) if total_hdr and total_hdr.isdigit() else None
            with open(tmp_path, "wb") as fh:
                for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                    fh.write(chunk)
                    downloaded += len(chunk)
                    if on_progress:
                        on_progress(downloaded, total)

    if rate_file and not has_payload(tmp_path):
        tmp_path.unlink(missing_ok=True)
        raise ValueError("Rate response has no usable prices")
    tmp_path.replace(dest_path)
    return dest_path


def run_rust_ingest(
    raw_path: Path,
    carrier_out_dir: Path,
    *,
    codes: list[str] | None = None,
    expected_network: str | None = None,
    filter_network: bool = False,
    outpatient_only: bool = False,
    include_inpatient_drg: bool = False,
) -> dict:
    """Invoke the compiled Rust `benefitpredict-ingest` binary to convert a raw MRF into Parquet tables."""
    import json

    binary = find_ingest_binary()
    carrier_out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(binary),
        "--input",
        str(raw_path),
        "--out-dir",
        str(carrier_out_dir),
    ]
    if outpatient_only:
        cmd.append("--outpatient-only")
    if include_inpatient_drg:
        cmd.append("--include-inpatient-drg")
    if filter_network:
        cmd.append("--filter-network")
    if expected_network:
        cmd.extend(["--expected-network", expected_network])
    if codes:
        cmd.extend(["--codes", ",".join(c.upper().strip() for c in codes)])

    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(proc.stdout.strip().splitlines()[-1])


def query_provider_rates(
    carrier: str,
    *,
    codes: list[str],
    provider_query: str | None = None,
    npi: str | None = None,
    billing_class: str | None = None,
    limit: int = 100,
) -> list[dict]:
    """
    Instant (<50ms) DuckDB SQL query over ingested Parquet tables for a carrier.

    Returns exact negotiated rates matching the requested codes and optional provider name/NPI.
    """
    cdir = get_parquet_dir() / carrier.lower().strip()
    providers_pq = cdir / "providers.parquet"
    rates_pq = cdir / "rates.parquet"
    rp_pq = cdir / "rate_providers.parquet"

    if not (providers_pq.exists() and rates_pq.exists() and rp_pq.exists()):
        raise FileNotFoundError(
            f"Parquet warehouse for carrier '{carrier}' not found in {cdir}.\n"
            f"Run: uv run benefitpredict ingest --carriers {carrier}"
        )

    norm_codes = [c.upper().strip() for c in codes if c.strip()]
    con = duckdb.connect()

    where_clauses = [
        "r.billing_code IN (SELECT UNNEST(?))",
        "r.negotiated_type = 'negotiated'",
    ]
    params: list = [norm_codes]

    if billing_class:
        where_clauses.append("LOWER(r.billing_class) = LOWER(?)")
        params.append(billing_class)

    if npi:
        where_clauses.append("p.npi = ?")
        params.append(npi.strip())
    elif provider_query:
        where_clauses.append("UPPER(p.business_name) LIKE ?")
        params.append(f"%{provider_query.upper().strip()}%")

    sql = f"""
        SELECT
            r.billing_code,
            r.billing_code_type,
            r.billing_class,
            r.modifiers,
            r.negotiated_rate,
            p.business_name,
            p.tin,
            COUNT(DISTINCT p.npi) AS npi_count,
            MIN(p.npi) AS sample_npi
        FROM read_parquet('{rates_pq}') r
        JOIN read_parquet('{rp_pq}') rp ON r.rate_group_id = rp.rate_group_id
        JOIN read_parquet('{providers_pq}') p ON rp.provider_group_id = p.provider_group_id
        WHERE {' AND '.join(where_clauses)}
        GROUP BY
            r.billing_code,
            r.billing_code_type,
            r.billing_class,
            r.modifiers,
            r.negotiated_rate,
            p.business_name,
            p.tin
        ORDER BY r.billing_code, r.negotiated_rate ASC, p.business_name ASC
        LIMIT {int(limit)}
    """

    rows = con.execute(sql, params).fetchall()
    cols = [d[0] for d in con.description]
    return [dict(zip(cols, row)) for row in rows]
