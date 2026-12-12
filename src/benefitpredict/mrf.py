"""High-speed single-pass streaming parser for Transparency in Coverage (TiC) MRF files.

Supports:
- .json, .json.gz (GZIP), and .json.zip (streaming single-entry DEFLATE ZIP)
- Both TiC layouts:
  1. provider_references BEFORE in_network (e.g., Regence BlueShield)
  2. in_network BEFORE provider_references (e.g., LifeWise / Premera)
"""

from __future__ import annotations

import gzip
import io
import json
import re
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

import httpx

from benefitpredict.models import NegotiatedRateRecord


@dataclass
class MatchedProviderGroup:
    """A provider_group_id from provider_references."""

    provider_group_id: int | str
    business_name: str = ""
    tin: str = ""
    matched_npis: list[str] = field(default_factory=list)
    network_names: list[str] = field(default_factory=list)


@dataclass
class ScanResult:
    """Result of scanning an MRF file."""

    matched_groups: dict[int | str, MatchedProviderGroup]
    all_groups_count: int
    records: list[NegotiatedRateRecord]
    network_fallback_records: list[NegotiatedRateRecord] = field(default_factory=list)
    last_updated_on: str = ""


class _ProgressStream(io.RawIOBase):
    """Wraps a binary chunk iterator and reports compressed bytes read."""

    def __init__(
        self,
        chunks,
        on_bytes: Callable[[int], None] | None = None,
    ) -> None:
        self._iter = iter(chunks)
        self._buf = b""
        self._on_bytes = on_bytes

    def readable(self) -> bool:
        return True

    def readinto(self, b: bytearray) -> int:
        if not self._buf:
            try:
                chunk = next(self._iter)
            except StopIteration:
                return 0
            self._buf = chunk
            if self._on_bytes:
                self._on_bytes(len(chunk))

        n = min(len(b), len(self._buf))
        b[:n] = self._buf[:n]
        self._buf = self._buf[n:]
        return n


class _StreamingZipEntryReader(io.RawIOBase):
    """Streams the first DEFLATE-compressed entry of a ZIP archive without seeking or saving to disk."""

    def __init__(self, raw_stream: BinaryIO) -> None:
        self._raw = raw_stream
        self._decomp = zlib.decompressobj(-zlib.MAX_WBITS)
        self._out_buf = b""
        self._out_pos = 0
        self._eof = False

        header = self._read_exact(30)
        sig, _ver, _flags, comp, _mt, _md, _crc, _csz, _usz, fnlen, exlen = struct.unpack(
            "<IHHHHHIIIHH", header
        )
        if sig != 0x04034B50:
            raise ValueError("Invalid ZIP local file header signature")
        if comp != 8:
            raise ValueError(f"Unsupported ZIP compression method {comp} (expected 8/DEFLATE)")
        self._read_exact(fnlen + exlen)

    def _read_exact(self, n: int) -> bytes:
        chunks = []
        rem = n
        while rem > 0:
            c = self._raw.read(rem)
            if not c:
                break
            chunks.append(c)
            rem -= len(c)
        return b"".join(chunks)

    def readable(self) -> bool:
        return True

    def readinto(self, b: bytearray) -> int:
        while self._out_pos >= len(self._out_buf) and not self._eof:
            comp_chunk = self._raw.read(262144)
            if not comp_chunk:
                self._out_buf = self._decomp.flush()
                self._out_pos = 0
                self._eof = True
                break
            self._out_buf = self._decomp.decompress(comp_chunk)
            self._out_pos = 0
            if self._decomp.eof:
                self._eof = True

        avail = len(self._out_buf) - self._out_pos
        if avail <= 0:
            return 0
        n = min(len(b), avail)
        b[:n] = self._out_buf[self._out_pos : self._out_pos + n]
        self._out_pos += n
        return n


def _find_json_object_end(buf: bytes, start: int) -> int:
    """Find the index immediately after the closing '}' matching buf[start] == '{', or -1 if incomplete."""
    depth = 0
    in_string = False
    escape = False
    n = len(buf)
    i = start
    while i < n:
        ch = buf[i]
        if in_string:
            if escape:
                escape = False
            elif ch == 92:
                escape = True
            elif ch == 34:
                in_string = False
        else:
            if ch == 34:
                in_string = True
            elif ch == 123:
                depth += 1
            elif ch == 125:
                depth -= 1
                if depth == 0:
                    return i + 1
        i += 1
    return -1


def _find_item_start(buf: bytes, code_pos: int) -> int:
    """Walk backward from a '"billing_code"' match to the opening '{' of its in_network item."""
    window_start = max(0, code_pos - 2048)
    depth = 0
    in_string = False
    i = code_pos - 1
    while i >= window_start:
        ch = buf[i]
        if ch == 34 and (i == 0 or buf[i - 1] != 92):
            in_string = not in_string
        elif not in_string:
            if ch == 125:
                depth += 1
            elif ch == 123:
                if depth == 0:
                    return i
                depth -= 1
        i -= 1
    return -1


def _parse_provider_references_list(
    provider_refs: list[dict],
    norm_npis: set[str],
    name_needles: list[str],
) -> tuple[dict[int | str, MatchedProviderGroup], dict[int | str, MatchedProviderGroup]]:
    all_groups: dict[int | str, MatchedProviderGroup] = {}
    matched_groups: dict[int | str, MatchedProviderGroup] = {}

    for pr in provider_refs:
        pg_id = pr.get("provider_group_id")
        if pg_id is None:
            continue
        net_names = [str(n) for n in pr.get("network_name", [])]
        matched_npis: list[str] = []
        name_hit = False
        bname = ""
        tin_val = ""

        for pg in pr.get("provider_groups", []):
            tin = pg.get("tin", {}) or {}
            if not tin_val and tin.get("value"):
                tin_val = str(tin["value"])
            if tin.get("business_name"):
                bname = str(tin["business_name"])
                low = bname.lower()
                if any(needle in low for needle in name_needles):
                    name_hit = True
            for npi in pg.get("npi", []):
                npi_str = str(npi)
                if npi_str in norm_npis:
                    matched_npis.append(npi_str)

        group_obj = MatchedProviderGroup(
            provider_group_id=pg_id,
            business_name=bname,
            tin=tin_val,
            matched_npis=sorted(set(matched_npis)),
            network_names=net_names,
        )
        all_groups[pg_id] = group_obj
        if matched_npis or name_hit:
            matched_groups[pg_id] = group_obj

    return all_groups, matched_groups


def _extract_records_from_item(
    item: dict,
    *,
    matched_groups: dict[int | str, MatchedProviderGroup],
    all_groups: dict[int | str, MatchedProviderGroup],
    carrier: str,
    plan_id: str,
    network_name: str,
    source_file: str,
    last_updated_on: str,
    collect_network_fallback: bool,
) -> tuple[list[NegotiatedRateRecord], list[NegotiatedRateRecord]]:
    """Extract provider-matched and optional network-wide NegotiatedRateRecords from one in_network item."""
    code = str(item.get("billing_code", "")).upper().strip()
    code_type = str(item.get("billing_code_type", ""))
    desc = str(item.get("description", ""))
    provider_records: list[NegotiatedRateRecord] = []
    fallback_records: list[NegotiatedRateRecord] = []

    for nr in item.get("negotiated_rates", []):
        refs = nr.get("provider_references", [])
        inline_pgs = nr.get("provider_groups", [])
        prices = nr.get("negotiated_prices", [])
        if not prices:
            continue

        if inline_pgs and not refs:
            # TiC v1.0.0 inline provider_groups (e.g., CHPW)
            tin_val = ""
            npi_list: list[str] = []
            for pg in inline_pgs:
                t = pg.get("tin", {}) or {}
                if not tin_val and t.get("value"):
                    tin_val = str(t["value"])
                for n in pg.get("npi", []):
                    npi_list.append(str(n))
            for p in prices:
                fallback_records.append(
                    NegotiatedRateRecord(
                        carrier=carrier,
                        plan_id=plan_id,
                        network_name=network_name,
                        billing_code=code,
                        billing_code_type=code_type,
                        description=desc,
                        negotiated_rate=float(p.get("negotiated_rate", 0.0)),
                        negotiated_type=str(p.get("negotiated_type", "negotiated")),
                        billing_class=str(p.get("billing_class", "")),
                        service_codes=[str(s) for s in p.get("service_code", [])],
                        billing_code_modifiers=[str(m) for m in p.get("billing_code_modifier", [])],
                        expiration_date=str(p.get("expiration_date", "")),
                        provider_group_id=tin_val or "inline",
                        business_name=f"TIN {tin_val} ({len(npi_list)} NPIs)" if tin_val else "Inline Provider",
                        tin=tin_val,
                        matched_npis=[],
                        source_file=source_file,
                        last_updated_on=last_updated_on,
                    )
                )
            continue

        hit_ids = [ref for ref in refs if ref in matched_groups]
        if hit_ids:
            for ref_id in hit_ids:
                pg = matched_groups[ref_id]
                for p in prices:
                    provider_records.append(
                        NegotiatedRateRecord(
                            carrier=carrier,
                            plan_id=plan_id,
                            network_name=network_name or ", ".join(pg.network_names),
                            billing_code=code,
                            billing_code_type=code_type,
                            description=desc,
                            negotiated_rate=float(p.get("negotiated_rate", 0.0)),
                            negotiated_type=str(p.get("negotiated_type", "negotiated")),
                            billing_class=str(p.get("billing_class", "")),
                            service_codes=[str(s) for s in p.get("service_code", [])],
                            billing_code_modifiers=[str(m) for m in p.get("billing_code_modifier", [])],
                            expiration_date=str(p.get("expiration_date", "")),
                            provider_group_id=pg.provider_group_id,
                            business_name=pg.business_name,
                            tin=pg.tin,
                            matched_npis=pg.matched_npis,
                            source_file=source_file,
                            last_updated_on=last_updated_on,
                        )
                    )
        elif collect_network_fallback and refs:
            sample_pg = all_groups.get(refs[0])
            sample_name = sample_pg.business_name if (sample_pg and sample_pg.business_name) else f"Group {refs[0]}"
            label = f"{sample_name} (+{len(refs) - 1} groups)" if len(refs) > 1 else sample_name
            for p in prices:
                fallback_records.append(
                    NegotiatedRateRecord(
                        carrier=carrier,
                        plan_id=plan_id,
                        network_name=network_name,
                        billing_code=code,
                        billing_code_type=code_type,
                        description=desc,
                        negotiated_rate=float(p.get("negotiated_rate", 0.0)),
                        negotiated_type=str(p.get("negotiated_type", "negotiated")),
                        billing_class=str(p.get("billing_class", "")),
                        service_codes=[str(s) for s in p.get("service_code", [])],
                        billing_code_modifiers=[str(m) for m in p.get("billing_code_modifier", [])],
                        expiration_date=str(p.get("expiration_date", "")),
                        provider_group_id=refs[0],
                        business_name=label,
                        tin=sample_pg.tin if sample_pg else "",
                        matched_npis=[],
                        source_file=source_file,
                        last_updated_on=last_updated_on,
                    )
                )

    return provider_records, fallback_records


def extract_rates_from_stream(
    stream: BinaryIO,
    *,
    target_npis: set[str],
    target_codes: set[str],
    business_name_substrings: list[str] | None = None,
    carrier: str = "regence",
    plan_id: str = "",
    network_name: str = "",
    source_file: str = "",
    network_fallback: bool = True,
    on_status: Callable[[str], None] | None = None,
) -> ScanResult:
    """
    Blazing-fast single-pass streaming scan of a TiC in-network-rates JSON stream.

    Handles both leading `provider_references` (Regence) and trailing `provider_references` (LifeWise/Premera).
    """
    norm_npis = {str(n).strip() for n in target_npis if str(n).strip()}
    norm_codes = sorted({c.upper().strip() for c in target_codes if c.strip()})
    name_needles = [s.lower().strip() for s in (business_name_substrings or []) if s.strip()]

    chunk_size = 4 * 1024 * 1024  # 4 MiB decompressed chunks
    in_network_marker = re.compile(rb'"in_network"\s*:\s*\[')
    prov_refs_marker = re.compile(rb'"provider_references"\s*:\s*\[')

    # --- Phase 1: Read header up to "in_network": [ ---
    header_buf = bytearray()
    marker_match = None
    while True:
        chunk = stream.read(chunk_size)
        if not chunk:
            break
        search_from = max(0, len(header_buf) - 64)
        header_buf.extend(chunk)
        marker_match = in_network_marker.search(header_buf, search_from)
        if marker_match:
            break

    if marker_match is None:
        return ScanResult(matched_groups={}, all_groups_count=0, records=[])

    prefix_bytes = bytes(header_buf[: marker_match.end()]) + b"]}"
    remainder = bytes(header_buf[marker_match.end() :])
    del header_buf

    header_data = json.loads(prefix_bytes)
    last_updated_on = str(header_data.get("last_updated_on", ""))

    has_leading_prov_refs = "provider_references" in header_data
    all_groups: dict[int | str, MatchedProviderGroup] = {}
    matched_groups: dict[int | str, MatchedProviderGroup] = {}

    if has_leading_prov_refs:
        all_groups, matched_groups = _parse_provider_references_list(
            header_data.get("provider_references", []), norm_npis, name_needles
        )
    del header_data

    if has_leading_prov_refs:
        if on_status:
            if matched_groups:
                on_status(f"Matched {len(matched_groups)} provider group(s); scanning codes...")
            elif network_fallback:
                on_status(f"0 exact provider matches in {len(all_groups)} groups; scanning network-wide rates...")
            else:
                on_status("Provider not found in network; stopping.")
        if not matched_groups and not network_fallback:
            return ScanResult(
                matched_groups={},
                all_groups_count=len(all_groups),
                records=[],
                last_updated_on=last_updated_on,
            )
    else:
        if on_status:
            on_status("Scanning in_network codes (provider_references at end of file)...")

    # --- Phase 2: C-speed literal bytes.find scan for target billing codes ---
    # Using bytes.find(b'"billing_code"') runs at C memmem speed (~5+ GB/s), 100x faster than regex on 36GB+ files.
    target_code_bytes = {c.encode("ascii") for c in norm_codes}
    code_val_re = re.compile(rb'"billing_code"\s*:\s*"([^"]+)"')
    next_item_marker = re.compile(rb',\s*\{\s*"negotiation_arrangement"\s*:')

    records: list[NegotiatedRateRecord] = []
    fallback_records: list[NegotiatedRateRecord] = []
    deferred_items: list[dict] = []
    trailing_prov_buf: bytearray | None = None

    buf = remainder
    eof = False
    while True:
        while not eof and len(buf) < chunk_size:
            more = stream.read(chunk_size)
            if not more:
                eof = True
                break
            buf += more

        # Detect trailing "provider_references" array (note: in_network items also have
        # nested "provider_references" arrays, so only match top-level after closing "]")
        scan_limit_reached = False
        if not has_leading_prov_refs and trailing_prov_buf is None:
            # Top-level trailing provider_references is preceded by `]` (end of in_network) + `,`
            end_in_net = buf.find(b'"provider_references"')
            while end_in_net != -1:
                # Check if this occurrence is at top-level (preceded by `],` with optional whitespace)
                lookback = buf[max(0, end_in_net - 32) : end_in_net].rstrip()
                if lookback.endswith(b",") and lookback[:-1].rstrip().endswith(b"]"):
                    # Verify it's not a nested array by checking if `"provider_group_id"` appears soon after
                    # (or read one more chunk if near end of buf)
                    if end_in_net + 256 > len(buf) and not eof:
                        more = stream.read(chunk_size)
                        if more:
                            buf += more
                        else:
                            eof = True
                    snippet = buf[end_in_net : end_in_net + 512]
                    if b"provider_group_id" in snippet or b"provider_groups" in snippet or b"location" in snippet:
                        in_net_tail = buf[:end_in_net]
                        trailing_prov_buf = bytearray(buf[end_in_net:])
                        buf = in_net_tail
                        scan_limit_reached = True
                        break
                end_in_net = buf.find(b'"provider_references"', end_in_net + 21)

        pos = 0
        while True:
            bc_pos = buf.find(b'"billing_code"', pos)
            if bc_pos == -1:
                break
            # Ensure enough bytes after bc_pos to read the code value
            if bc_pos + 40 > len(buf) and not eof and not scan_limit_reached:
                break
            m = code_val_re.match(buf, bc_pos)
            if m is None:
                pos = bc_pos + 14
                continue
            found_code = m.group(1).upper()
            if found_code not in target_code_bytes:
                pos = m.end()
                continue

            item_start = _find_item_start(buf, bc_pos)
            if item_start == -1:
                pos = m.end()
                continue

            search_from = m.end()
            end_match = next_item_marker.search(buf, search_from)
            while end_match is None and not eof and not scan_limit_reached:
                search_from = max(m.end(), len(buf) - 64)
                more = stream.read(chunk_size)
                if not more:
                    eof = True
                    break
                buf += more
                end_match = next_item_marker.search(buf, search_from)

            if end_match is not None:
                item_bytes = buf[item_start : end_match.start()]
                pos = end_match.start() + 1
            else:
                exact_end = _find_json_object_end(buf, item_start)
                if exact_end != -1:
                    item_bytes = buf[item_start:exact_end]
                    pos = exact_end
                else:
                    pos = m.end()
                    continue

            try:
                item_obj = json.loads(item_bytes)
            except json.JSONDecodeError:
                exact_end = _find_json_object_end(buf, item_start)
                if exact_end == -1:
                    pos = m.end()
                    continue
                item_obj = json.loads(buf[item_start:exact_end])
                pos = exact_end

            if has_leading_prov_refs:
                collect_fb = (not matched_groups) and network_fallback
                p_recs, fb_recs = _extract_records_from_item(
                    item_obj,
                    matched_groups=matched_groups,
                    all_groups=all_groups,
                    carrier=carrier,
                    plan_id=plan_id,
                    network_name=network_name,
                    source_file=source_file,
                    last_updated_on=last_updated_on,
                    collect_network_fallback=collect_fb,
                )
                records.extend(p_recs)
                fallback_records.extend(fb_recs)
            else:
                deferred_items.append(item_obj)

        if scan_limit_reached or eof:
            break

        if pos > 0:
            buf = buf[pos:]
        elif len(buf) > 2048:
            buf = buf[-2048:]

    # --- Phase 3: resolve deferred items (trailing provider_references OR TiC v1.0 inline provider_groups) ---
    if not has_leading_prov_refs and deferred_items:
        if trailing_prov_buf is not None:
            if on_status:
                on_status(
                    f"Found {len(deferred_items)} matching code block(s); reading trailing provider_references..."
                )
            while not eof:
                more = stream.read(chunk_size)
                if not more:
                    break
                trailing_prov_buf.extend(more)
            raw_tail = bytes(trailing_prov_buf).rstrip()
            if not raw_tail.startswith(b"{"):
                raw_tail = b"{" + raw_tail
            if not raw_tail.endswith(b"}"):
                raw_tail = raw_tail + b"}"
            tail_data = json.loads(raw_tail)
            all_groups, matched_groups = _parse_provider_references_list(
                tail_data.get("provider_references", []), norm_npis, name_needles
            )
            del tail_data, trailing_prov_buf

        collect_fb = (not matched_groups) and network_fallback
        for item_obj in deferred_items:
            p_recs, fb_recs = _extract_records_from_item(
                item_obj,
                matched_groups=matched_groups,
                all_groups=all_groups,
                carrier=carrier,
                plan_id=plan_id,
                network_name=network_name,
                source_file=source_file,
                last_updated_on=last_updated_on,
                collect_network_fallback=collect_fb,
            )
            records.extend(p_recs)
            fallback_records.extend(fb_recs)

    return ScanResult(
        matched_groups=matched_groups,
        all_groups_count=len(all_groups),
        records=records,
        network_fallback_records=fallback_records,
        last_updated_on=last_updated_on,
    )


def scan_mrf_url(
    url: str,
    *,
    target_npis: set[str],
    target_codes: set[str],
    business_name_substrings: list[str] | None = None,
    carrier: str = "regence",
    plan_id: str = "",
    network_name: str = "",
    network_fallback: bool = True,
    on_progress: Callable[[int, int | None], None] | None = None,
    on_status: Callable[[str], None] | None = None,
    timeout: float = 60.0,
) -> ScanResult:
    """Stream a remote .json, .json.gz, or .json.zip MRF file over HTTP and extract matching rates."""
    clean_url = url.split("?")[0]
    lower = clean_url.lower()
    downloaded = 0

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
    }
    with httpx.Client(timeout=httpx.Timeout(timeout, read=600.0), follow_redirects=True, headers=headers) as client:
        with client.stream("GET", url) as resp:
            resp.raise_for_status()
            total_bytes_hdr = resp.headers.get("content-length")
            total_bytes = int(total_bytes_hdr) if total_bytes_hdr and total_bytes_hdr.isdigit() else None

            def _on_bytes(n: int) -> None:
                nonlocal downloaded
                downloaded += n
                if on_progress:
                    on_progress(downloaded, total_bytes)

            raw_stream = _ProgressStream(resp.iter_bytes(chunk_size=262144), on_bytes=_on_bytes)
            buffered = io.BufferedReader(raw_stream, buffer_size=524288)
            if lower.endswith(".gz"):
                json_stream: BinaryIO = gzip.GzipFile(fileobj=buffered, mode="rb")
            elif lower.endswith(".zip"):
                json_stream = io.BufferedReader(_StreamingZipEntryReader(buffered), buffer_size=524288)
            else:
                json_stream = buffered

            return extract_rates_from_stream(
                json_stream,
                target_npis=target_npis,
                target_codes=target_codes,
                business_name_substrings=business_name_substrings,
                carrier=carrier,
                plan_id=plan_id,
                network_name=network_name,
                source_file=clean_url,
                network_fallback=network_fallback,
                on_status=on_status,
            )


def scan_mrf_file(
    path: Path,
    *,
    target_npis: set[str],
    target_codes: set[str],
    business_name_substrings: list[str] | None = None,
    carrier: str = "regence",
    plan_id: str = "",
    network_name: str = "",
    network_fallback: bool = True,
) -> ScanResult:
    """Scan a local .json, .json.gz, or .json.zip MRF file."""
    suffix = path.suffix.lower()
    if suffix == ".gz":
        with gzip.open(path, "rb") as fh:
            return extract_rates_from_stream(
                fh,
                target_npis=target_npis,
                target_codes=target_codes,
                business_name_substrings=business_name_substrings,
                carrier=carrier,
                plan_id=plan_id,
                network_name=network_name,
                source_file=str(path),
                network_fallback=network_fallback,
            )
    if suffix == ".zip":
        with open(path, "rb") as fh:
            zstream = io.BufferedReader(_StreamingZipEntryReader(fh), buffer_size=524288)
            return extract_rates_from_stream(
                zstream,
                target_npis=target_npis,
                target_codes=target_codes,
                business_name_substrings=business_name_substrings,
                carrier=carrier,
                plan_id=plan_id,
                network_name=network_name,
                source_file=str(path),
                network_fallback=network_fallback,
            )
    with open(path, "rb") as fh:
        return extract_rates_from_stream(
            fh,
            target_npis=target_npis,
            target_codes=target_codes,
            business_name_substrings=business_name_substrings,
            carrier=carrier,
            plan_id=plan_id,
            network_name=network_name,
            source_file=str(path),
            network_fallback=network_fallback,
        )
