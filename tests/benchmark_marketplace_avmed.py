"""Offline checks by default. One reviewed Homestead HPT prefix, no price credit."""

import csv
import hashlib
import io
import json
import re
import sqlite3
import struct
import sys
import time
import zipfile
import zlib
from contextlib import closing
from urllib.parse import urlsplit

import httpx

from scripts.marketplace_discovery import category
from scripts.marketplace_pages import AGENT, PublisherSession
from scripts.wa_storage import ROOT, data_directory, reservation

PAGE = "https://baptisthealth.net/cms-hpt.txt"
ZIP = "https://baptisthealth.net/-/media/Documents/Patient-Resources/Patient-Pricing/Apr-2026/650232993_homestead-hospital_standardcharges.zip"
LIMIT = 262144
CHECKPOINT = ROOT / "staging/national-coverage/review-lg2ivqqj/inventory.sqlite"


def describe(body):
    if len(body) < 30 or len(body) > LIMIT:
        raise ValueError("ZIP prefix length")
    sig, _, flags, method, _, _, _, size, _, n, x = struct.unpack_from(
        "<4s5H3I2H", body
    )
    start = 30 + n + x
    if (
        sig != b"PK\x03\x04"
        or start >= len(body)
        or flags & ~0x80E
        or method not in (0, 8)
    ):
        raise ValueError("ZIP member format")
    if not body[30 : 30 + n].lower().endswith(b".csv"):
        raise ValueError("ZIP member not CSV")
    raw = (
        body[start:] if flags & 8 or size == 0xFFFFFFFF else body[start : start + size]
    )
    plain = zlib.decompressobj(-15).decompress(raw, 2_000_000) if method else raw
    if plain.count(b"\n") < 3:
        raise ValueError("ZIP CSV header incomplete")
    rows = csv.reader(
        io.StringIO(plain.rsplit(b"\n", 1)[0].decode("utf-8-sig")), strict=True
    )
    meta, details, fields = next(rows), next(rows), next(rows)
    if (
        meta[0].strip().lower() != "hospital_name"
        or "homestead hospital" not in details[0].lower()
    ):
        raise ValueError("Hospital identity mismatch")
    fields = [f.strip().lower() for f in fields]
    labels = set()
    if "payer_name" in fields and "plan_name" in fields:
        fmt = "tall"
        a, b = fields.index("payer_name"), fields.index("plan_name")
        for row in rows:
            if len(row) == len(fields):
                labels.add((row[a], row[b]))
    elif any(f.startswith("standard_charge|") for f in fields):
        fmt = "wide"
        for field in fields:
            parts = field.split("|")
            if len(parts) >= 4 and parts[0] == "standard_charge":
                labels.add(tuple(parts[1:3]))
    else:
        raise ValueError("Unknown CSV format")
    return {
        "format": fmt,
        "columns": len(fields),
        "hospital": details[0],
        "date": details[1],
        "version": details[2],
        "avmed": sorted(
            (a, b)
            for a, b in labels
            if re.search(r"av\s*med|entrust", a + " " + b, re.IGNORECASE)
        ),
        "header_sha256": hashlib.sha256(plain.split(b"\n", 3)[2]).hexdigest(),
    }


def sample(session, events):
    host = urlsplit(ZIP).hostname
    deadline = time.monotonic() + 35
    with session.locks[host]:
        delay = session._policy(ZIP, events, deadline)
        if delay is None:
            raise ValueError("robots.txt policy hold")
        time.sleep(max(0, session.next_allowed.get(host, 0) - time.monotonic()))
        if time.monotonic() > deadline:
            raise TimeoutError("deadline")
        then = time.time()
        status = None
        buf = bytearray()
        error = ""
        try:
            with session.client.stream(
                "GET",
                ZIP,
                headers={
                    "User-Agent": AGENT,
                    "Range": f"bytes=0-{LIMIT - 1}",
                    "Accept-Encoding": "identity",
                },
                follow_redirects=False,
            ) as response:
                status = response.status_code
                match = re.fullmatch(
                    r"bytes 0-262143/([0-9]+)",
                    response.headers.get("content-range", ""),
                )
                if (
                    status != 206
                    or not match
                    or int(match[1]) < LIMIT
                    or response.headers.get("content-encoding", "identity").lower()
                    != "identity"
                    or response.headers.get("content-length", str(LIMIT)) != str(LIMIT)
                ):
                    raise ValueError("Unsupported range format")
                for chunk in response.iter_raw(16384):
                    if time.monotonic() > deadline:
                        raise TimeoutError("deadline")
                    if len(buf) + len(chunk) > LIMIT:
                        raise ValueError("Unsupported format over cap")
                    buf.extend(chunk)
                    if len(buf) == LIMIT:
                        break
                if len(buf) != LIMIT:
                    raise ValueError("Short ZIP prefix")
                return dict(total_bytes=int(match[1]), **describe(bytes(buf)))
        except (
            ValueError,
            IndexError,
            StopIteration,
            OSError,
            zlib.error,
            httpx.HTTPError,
            csv.Error,
        ) as exc:
            error = type(exc).__name__ + " " + str(exc)[:180]
            raise
        finally:
            session.next_allowed[host] = time.monotonic() + delay
            events.append(
                [
                    ZIP,
                    "prefix",
                    then,
                    status,
                    category(status, error),
                    error,
                    hashlib.sha256(buf).hexdigest() if buf else None,
                    len(buf),
                    time.time() - then,
                ]
            )


def pilot():
    with reservation(1_000_000):
        folder = data_directory(
            ROOT / "reports/national-coordination/integration/avmed-homestead-lg2ivqqj"
        )
        wal = CHECKPOINT.with_name("inventory.sqlite-wal")
        if wal.exists() and wal.stat().st_size:
            raise RuntimeError("Pending checkpoint")
        with (
            closing(
                sqlite3.connect(CHECKPOINT.as_uri() + "?mode=ro&immutable=1", uri=True)
            ) as db,
            httpx.Client(timeout=10, follow_redirects=False) as client,
        ):
            if db.execute("select 1 from source where url=?", (ZIP,)).fetchone():
                raise RuntimeError("Reuse retained source")
            session = PublisherSession(client, db)
            with (folder / "report.json").open("x") as target:
                result = {
                    "credit": 0,
                    "checkpoint": str(CHECKPOINT),
                    "events": [],
                    "reason": "insufficient matching evidence",
                }
                try:
                    events, page, last = session.fetch(
                        PAGE, "hpt", 65536, max_redirects=0
                    )
                    result["events"] = events
                    if page:
                        events[-1][6] = hashlib.sha256(page).hexdigest()
                    if not page or events[-1][4] or last != PAGE:
                        result["reason"] = events[-1][4] or "access restriction"
                    elif not any(
                        block.strip().startswith("Homestead Hospital\n")
                        and "mrf-url: " + ZIP in block.splitlines()
                        for block in re.split(
                            r"(?m)^location-name: ",
                            page.decode("utf-8-sig").replace("\r\n", "\n"),
                        )[1:]
                    ):
                        result["reason"] = "stale source"
                    else:
                        result["sample"] = sample(session, events)
                except (
                    ValueError,
                    IndexError,
                    StopIteration,
                    OSError,
                    zlib.error,
                    httpx.HTTPError,
                    csv.Error,
                ) as exc:
                    result["detail"] = type(exc).__name__ + " " + str(exc)[:180]
                    result["reason"] = (
                        result["events"][-1][4] if result["events"] else None
                    )
                    result["reason"] = result["reason"] or category(
                        None, result["detail"]
                    )
                json.dump(result, target, indent=2)
                print(folder, result)


def test():
    for method in [0, 8]:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", method) as z:
            z.writestr(
                "site.csv",
                "hospital_name,date,version\nHomestead Hospital,2026,3\nstandard_charge|AVMED|AVMED ENTRUST|negotiated_dollar\n",
            )
        assert describe(out.getvalue())["avmed"] == [("avmed", "avmed entrust")]
    for bad in [b"", b"x" * 100, out.getvalue()[:32], out.getvalue() + bytes(LIMIT)]:
        try:
            describe(bad)
        except ValueError:
            continue
        raise AssertionError("Bad prefix accepted")
    print("Offline checks passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--homestead"]:
        pilot()
    else:
        test()
