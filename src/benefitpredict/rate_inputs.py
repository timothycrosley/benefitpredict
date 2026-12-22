"""Offline TiC input handling shared by archive validation and normalization."""

import gzip
import hashlib
import io
import json
import math
import re
import sqlite3
import zipfile
import zlib
from compression import zstd
from contextlib import closing
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import ijson


def repair_header(prefix):
    """Remove only a proven dangling comma after a complete provider object."""
    match = re.search(rb'},[ \t\r\n]*\][ \t\r\n]*,[ \t\r\n]*"in_network"\s*:', prefix)
    if not match:
        return prefix
    pos = match.start() + 1
    # Parsing this exact prefix proves the delimiter is outside a string and
    # closes the top-level provider list. Never patch a truncated document.
    try:
        obj = json.loads(prefix[:pos] + b"]}")
    except ValueError:
        return prefix
    providers = obj.get("provider_references") if isinstance(obj, dict) else None
    if (
        not providers
        or list(obj)[-1] != "provider_references"
        or not isinstance(providers, list)
        or not isinstance(providers[-1], dict)
    ):
        return prefix
    return prefix[:pos] + prefix[pos + 1 :]


class RateReader:
    def __init__(self, stream):
        self.stream = stream
        header = stream.read(65536).removeprefix(b"\xef\xbb\xbf")
        while (
            b'"in_network"' not in header
            and b'"provider_references"' in header
            and len(header) < 4194304
        ):
            block = stream.read(524288)
            if not block:
                break
            header += block
        self.prefix = io.BytesIO(repair_header(header))
        self.repaired = self.prefix.getbuffer().nbytes != len(header)

    def read(self, size=-1):
        start = self.prefix.read(size)
        if size < 0:
            return start + self.stream.read()
        return (
            start if len(start) == size else start + self.stream.read(size - len(start))
        )


def _members(stream, depth=0):
    if depth > 3:
        raise ValueError("Too many archive layers")
    with io.BufferedReader(stream) as buffered:
        yield from _unpack(buffered, depth)


def _unpack(stream, depth):
    magic = stream.peek(4)[:4]
    if magic.startswith(b"PK"):
        if depth or not stream.seekable():
            data = stream.read(256_000_001)
            if len(data) > 256_000_000:
                raise ValueError("Wrapped ZIP exceeds memory limit")
            stream = io.BytesIO(data)
        with zipfile.ZipFile(stream) as archive:
            for entry in archive.infolist():
                if not entry.is_dir():
                    with archive.open(entry) as member:
                        yield from _members(member, depth + 1)
    elif magic.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=stream) as gz:
            yield from _members(gz, depth + 1)
    elif magic == b"\x28\xb5\x2f\xfd":
        with zstd.open(stream, "rb") as raw:
            yield from _members(raw, depth + 1)
    else:
        yield RateReader(stream)


def members(path):
    with Path(path).open("rb") as stream:
        yield from _members(stream)


def _id(value):
    if not re.fullmatch(r"[0-9]{1,19}", str(value)) or int(value) >= 2**63:
        raise ValueError("Invalid provider reference")
    return int(value)


def _groups(record):
    present = False
    for group in record.get("provider_groups") or []:
        npi = group.get("npi", [])
        if isinstance(npi, str):
            npi = json.loads(npi)
            if not isinstance(npi, list) or any(
                not str(i).isascii() or not str(i).isdigit() for i in npi
            ):
                raise ValueError("Invalid encoded NPI list")
            group["npi"] = npi
        if not isinstance(npi, list):
            raise TypeError("Invalid NPI list")
        present |= any(re.fullmatch(r"[12][0-9]{9}", str(i)) is not None for i in npi)
    return present


def _medical(item):
    system = str(item.get("billing_code_type")).upper()
    code = str(item.get("billing_code")).upper()
    if system in ("MS-DRG", "MSDRG"):
        return code != "000" and re.fullmatch("[0-9]{3}", code)
    return (
        system in ("CPT", "HCPCS", "HCPCS/CPT", "CPT/HCPCS")
        and code != "00000"
        and re.fullmatch("[0-9]{5}|[A-CE-Z][0-9]{4}|[0-9]{4}[FTUM]", code)
    )


def _dollars(price):
    typ = str(price.get("negotiated_type", "")).strip().upper()
    return (
        price["negotiated_rate"] >= 0.20
        and "PERCENT" not in typ
        and "DIEM" not in typ
        and typ not in ("%", "CAPITATION")
    )


def _price(price):
    if "Price" in price:
        if "negotiated_rate" in price:
            raise ValueError("Conflicting amounts")
        price["negotiated_rate"] = price.pop("Price")
    value = price.get("negotiated_rate")
    value = 0 if value is None else value
    if isinstance(value, bool) or not math.isfinite(float(value)):
        raise ValueError("Invalid rate")
    price["negotiated_rate"] = float(value)
    for key in ("service_code", "billing_code_modifier"):
        values = price.get(key) or []
        if (
            key == "billing_code_modifier"
            and isinstance(values, str)
            and re.fullmatch("[A-Z0-9]{2}", values)
        ):
            values = [values]
        if not isinstance(values, list):
            raise TypeError("Invalid code list")
        price[key] = [v[key] if isinstance(v, dict) else v for v in values if v != {}]


def _blocks(item):
    rates = item.get("negotiated_rates") or []
    if "provider_references" in item:
        if isinstance(rates, dict) and set(rates) == {"negotiated_prices"}:
            rates = rates["negotiated_prices"]
        prices = rates if isinstance(rates, list) else [rates]
        if any(
            "negotiated_rate" not in p
            and "Price" not in p
            or any(
                k in p
                for k in (
                    "provider_groups",
                    "provider_references",
                    "negotiated_prices",
                    "negotiated_price",
                )
            )
            for p in prices
        ):
            raise ValueError("Ambiguous item-level provider scope")
        rates = [
            {
                "provider_references": item.pop("provider_references"),
                "negotiated_prices": prices,
            }
        ]
        item["negotiated_rates"] = rates
    for rate in rates:
        if "negotiated_price" in rate:
            if "negotiated_prices" in rate:
                raise ValueError("Conflicting price arrays")
            rate["negotiated_prices"] = rate.pop("negotiated_price")
        for price in rate.get("negotiated_prices", []):
            _price(price)
        yield rate


def _value(events, first):
    builder = ijson.common.ObjectBuilder()
    event, value = first
    builder.event(event, value)
    if event in ("start_map", "start_array"):
        fields = [set() if event == "start_map" else None]
        while fields:
            event, value = next(events)
            builder.event(event, value)
            if event == "map_key":
                if value in fields[-1]:
                    raise ValueError("Duplicate field in rate record")
                fields[-1].add(value)
            elif event in ("start_map", "start_array"):
                fields.append(set() if event == "start_map" else None)
            elif event in ("end_map", "end_array"):
                fields.pop()
    return builder.value


def convert(stream, output=None, rosters=None, *, unsigned_ids=False):
    """Check an entire JSON member, optionally writing canonical TiC to scratch.

    Group IDs are local to this member. External groups must be provided by
    exact disclosure URL from a trusted local mapping. Never fetch input URLs.
    """
    # The default fast float mode rejects unsigned 64-bit JSON integers.
    # Map every group and reference in this member together, never via float.
    ids = {}

    def group_id(value):
        if not unsigned_ids:
            return _id(value)
        if not re.fullmatch(r"[0-9]{1,20}", str(value)) or int(value) >= 2**64:
            raise ValueError("Invalid unsigned provider reference")
        return ids.setdefault(int(value), len(ids) + 1)

    events = iter(ijson.basic_parse(stream, use_float=not unsigned_ids))
    if unsigned_ids:
        events = (
            (kind, float(v) if isinstance(v, Decimal) else v) for kind, v in events
        )
    if next(events, None) != ("start_map", None):
        raise ValueError("Expected a TiC object")
    providers, pending, keys = set(), set(), set()
    found = False
    missing = 0
    updated = None

    def write(data):
        if output is not None:
            output.write(data)

    def emit(obj):
        if output is not None:
            write(json.dumps(obj, allow_nan=False, separators=(",", ":")).encode())

    write(b"{")
    for event, key in events:
        if event == "end_map":
            break
        if key == "in_networks":
            key = "in_network"
        if key == "last_updated_on" and key in keys:
            second = _value(events, next(events))
            if (
                second == updated
                or datetime.strptime(second, "%m/%d/%Y").date().isoformat() == updated
            ):
                continue
            raise ValueError("Conflicting disclosure dates")
        if key in keys:
            raise ValueError("Duplicate root key")
        # Drain unrelated root arrays without buffering them.
        if key not in (
            "provider_references",
            "in_network",
            "last_updated_on",
            "reporting_entity_name",
            "version",
            "reporting_entity_type",
        ):
            depth = 0
            for token, _ in events:
                depth += (token in ("start_map", "start_array")) - (
                    token in ("end_map", "end_array")
                )
                if depth == 0:
                    break
            continue
        if keys:
            write(b",")
        keys.add(key)
        emit(key)
        write(b":")
        first = next(events)
        if key not in ("provider_references", "in_network"):
            value = _value(events, first)
            if key == "last_updated_on":
                updated = value
            emit(value)
            continue
        if first[0] != "start_array":
            raise ValueError("Expected array")
        write(b"[")
        for index, first in enumerate(events):
            if first[0] == "end_array":
                break
            if first[0] != "start_map":
                raise ValueError("Expected record")
            obj = _value(events, first)
            if key == "provider_references":
                rid = group_id(obj["provider_group_id"])
                if unsigned_ids:
                    obj["provider_group_id"] = rid
                if obj.get("location") and not obj.get("provider_groups"):
                    groups = (rosters or {}).get(obj["location"])
                    if not groups:
                        missing += 1
                    else:
                        obj["provider_groups"] = groups
                if _groups(obj):
                    providers.add(rid)
                    found |= rid in pending
            else:
                medical = _medical(obj)
                for block in _blocks(obj):
                    inline = _groups(block)
                    refs = [group_id(i) for i in block.get("provider_references") or []]
                    if unsigned_ids and "provider_references" in block:
                        block["provider_references"] = refs
                    if (
                        not found
                        and medical
                        and any(map(_dollars, block.get("negotiated_prices", [])))
                    ):
                        found = inline or any(i in providers for i in refs)
                        if not found and "provider_references" not in keys:
                            pending.update(refs)
            if index:
                write(b",")
            emit(obj)
        write(b"]")
    write(b"}")
    if next(events, None) is not None:
        raise ValueError("Trailing data")
    return {
        "price": found,
        "repaired": stream.repaired,
        "missing_rosters": missing,
        "network": "in_network" in keys,
    }


def validate(path, rosters=None):
    reports = [convert(stream, rosters=rosters) for stream in members(path)]
    return reports


def has_payload(path, expected_size=None, rosters=None):
    try:
        size = Path(path).stat().st_size
        if not size or expected_size is not None and size != expected_size:
            return False
        return any(r["price"] for r in validate(path, rosters))
    except (
        OSError,
        EOFError,
        ValueError,
        TypeError,
        LookupError,
        AttributeError,
        RuntimeError,
        zlib.error,
        OverflowError,
        ijson.JSONError,
        zipfile.BadZipFile,
        zstd.ZstdError,
    ):
        return False


def available_rates(db, urls=None, rosters=None, *, cache=None):
    """Optionally reuse checks of unchanged files under this exact reader and roster set."""
    if cache is None:
        return _available(db, urls, rosters, None, None)
    digest = hashlib.sha256(Path(__file__).read_bytes())
    digest.update(json.dumps(rosters, sort_keys=True).encode())
    with closing(sqlite3.connect(cache, timeout=30)) as index:
        index.execute(
            "create table if not exists checks(path text primary key, fingerprint text, passed integer)"
        )
        return _available(db, urls, rosters, index, digest.hexdigest())


def _available(db, urls, rosters, index, version):
    """Return only validated local files, preferring the newest passing fetch."""
    checked = {}
    found = {}
    for url, path, size, stamp in db.execute(
        "SELECT url, path, stored_bytes, fetched_at FROM fetches "
        "JOIN blobs USING(sha256) WHERE kind='rate' ORDER BY fetched_at DESC"
    ):
        if url in found or (urls is not None and url not in urls):
            continue
        key = (path, size)
        if key not in checked:
            try:
                stat = Path(path).stat()
            except OSError:
                continue
            if size != stat.st_size:
                continue
            fingerprint = json.dumps(
                [
                    version,
                    stat.st_dev,
                    stat.st_ino,
                    size,
                    stat.st_ctime_ns,
                    stat.st_mtime_ns,
                ]
            )
            prior = (
                index.execute(
                    "select passed from checks where path=? and fingerprint=?",
                    (path, fingerprint),
                ).fetchone()
                if index
                else None
            )
            if prior:
                checked[key] = bool(prior[0])
            else:
                checked[key] = has_payload(path, size, rosters)
                if index:
                    with index:
                        index.execute(
                            "insert or replace into checks values(?,?,?)",
                            (path, fingerprint, checked[key]),
                        )
        if checked[key]:
            found[url] = path
    return found


def load_rosters(manifest):
    """A private, reviewed JSON map of exact disclosure URLs to local ZIP paths."""
    rosters = {}
    for url, path in json.loads(Path(manifest).read_bytes()).items():
        with zipfile.ZipFile(path) as archive:
            files = [n for n in archive.namelist() if not n.endswith("/")]
            if len(files) != 1 or Path(files[0]).stem != Path(url).stem:
                raise ValueError("Roster name mismatch")
            data = json.loads(archive.read(files[0]))
            if not _groups(data):
                raise ValueError("No NPI in external roster")
            rosters[url] = data["provider_groups"]
    return rosters
