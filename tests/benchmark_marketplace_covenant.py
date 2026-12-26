"""Covenant HPT metadata pilot. Offline by default. No pricing credit or raw data."""

import hashlib
import io
import json
import re
import sqlite3
import sys
import time
from contextlib import closing
from urllib.parse import urlsplit

import httpx
import ijson

from scripts.marketplace_discovery import category
from scripts.marketplace_pages import AGENT, PublisherSession
from scripts.wa_storage import ROOT, data_directory, reservation

PAGE = "https://www.providence.org/cms-hpt.txt"
FILES = {
    "plainview": "https://pricetransparency.providence.org/txnm/live/752426010_covenant-hospital-plainview_standardcharges.json",
    "levelland": "https://pricetransparency.providence.org/txnm/live/752246348_covenant-hospital-levelland_standardcharges.json",
}
CHECKPOINT = ROOT / "staging/national-coverage/review-lg2ivqqj/inventory.sqlite"
LIMIT = 294912
# Two robots and one index, each including one possible over-limit HTTPX chunk.
assert 3 * 131072 + 2 * LIMIT <= 1_000_000


class Pilot(PublisherSession):
    def _read(self, url, stage, limit, events, deadline, delay=2):
        return super()._read(url, stage, min(limit, 65536), events, deadline, delay)


def describe(data, city):
    if len(data) > LIMIT:
        raise ValueError("JSON over cap")
    if re.search(rb"captcha|access denied|verify you are human", data[:8192].lower()):
        raise ValueError("access denied")
    meta = {}
    labels = set()
    current = {}
    scope = (
        "standard_charge_information.item.standard_charges.item.payers_information.item"
    )
    try:
        for path, event, value in ijson.parse(
            io.BytesIO(data.removeprefix(b"\xef\xbb\xbf"))
        ):
            if path in {
                "hospital_name",
                "last_updated_on",
                "version",
                "hospital_location.item",
                "hospital_address.item",
                "hospital_npi.item",
                "hospital_npi",
                "license_information.license_number",
                "license_information.state",
                "hospital_ccn",
                "hospital_ccn.item",
            } and event in {"string", "number"}:
                meta.setdefault(path, []).append(str(value)[:250])
            elif path == scope:
                if event == "start_map":
                    current = {}
                if event == "end_map" and set(current) == {"payer_name", "plan_name"}:
                    labels.add((current["payer_name"], current["plan_name"]))
            elif (
                path in {scope + ".payer_name", scope + ".plan_name"}
                and event == "string"
            ):
                current[path.split(".")[-1]] = value[:180]
    except ijson.IncompleteJSONError as exc:
        if not any(reason in str(exc) for reason in ("premature EOF", "partial UTF8")):
            raise ValueError("JSON parse error") from None
    if (
        city
        not in " ".join(
            meta.get("hospital_name", []) + meta.get("hospital_location.item", [])
        ).casefold()
    ):
        raise ValueError("Hospital identity mismatch")
    return {
        "metadata": meta,
        "complete_labels_in_prefix": len(labels),
        "targets": sorted(
            pair
            for pair in labels
            if re.search(
                r"united|exchange|marketplace|uhc|hix|ambetter|oscar|40220|70754|ifp",
                " ".join(pair),
                re.IGNORECASE,
            )
        ),
    }


def sample(session, events, city):
    url = FILES[city]
    host = urlsplit(url).hostname
    deadline = time.monotonic() + 35
    with session.locks[host]:
        delay = session._policy(url, events, deadline)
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
                url,
                headers={
                    "User-Agent": AGENT,
                    "Range": f"bytes=0-{LIMIT - 1}",
                    "Accept-Encoding": "identity",
                },
                follow_redirects=False,
            ) as response:
                status = response.status_code
                match = re.fullmatch(
                    rf"bytes 0-{LIMIT - 1}/([0-9]+)",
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
                    raise ValueError("Short JSON prefix")
                return {"total_bytes": int(match[1]), **describe(bytes(buf), city)}
        except (ValueError, OSError, httpx.HTTPError) as exc:
            error = type(exc).__name__ + " " + str(exc)[:100]
            raise
        finally:
            session.next_allowed[host] = time.monotonic() + delay
            reason = category(status, error)
            if reason == "access restriction":
                session.blocked.update(FILES.values())
            events.append(
                [
                    url,
                    "prefix",
                    then,
                    status,
                    reason,
                    error,
                    hashlib.sha256(buf).hexdigest() if buf else None,
                    len(buf),
                    time.time() - then,
                ]
            )


def links(body):
    result = set()
    location = ""
    for line in body.decode("utf-8-sig").splitlines():
        name, _, value = line.partition(":")
        if name.strip().lower() == "location-name":
            location = value.strip().lower()
        if name.strip().lower() == "mrf-url":
            for city, url in FILES.items():
                if value.strip() == url and city in location:
                    result.add(city)
    return result


def run(db, client):
    session = Pilot(client, db)
    events, body, _ = session.fetch(PAGE, "hpt", 65536, max_redirects=0)
    result = {
        "credit": 0,
        "events": events,
        "samples": {},
        "checkpoint": str(CHECKPOINT),
    }
    if body:
        events[-1][6] = hashlib.sha256(body).hexdigest()
    if not body or events[-1][4]:
        result["reason"] = events[-1][4] or "access restriction"
        return result
    try:
        confirmed = links(body)
    except UnicodeError:
        result["reason"] = "unsupported format"
        return result
    for city, url in FILES.items():
        row = result["samples"][city] = {"reason": "insufficient matching evidence"}
        if city not in confirmed:
            row["reason"] = "stale source"
        elif db.execute("select 1 from source where url=?", (url,)).fetchone():
            row["reuse"] = True
        else:
            try:
                row.update(sample(session, events, city))
            except (ValueError, OSError, httpx.HTTPError) as exc:
                row["detail"] = type(exc).__name__ + " " + str(exc)[:100]
                row["reason"] = (
                    events[-1][4] if events[-1][0] == url else None
                ) or category(None, row["detail"])
    return result


def pilot():
    with reservation(1_000_000):
        folder = data_directory(
            ROOT / "reports/national-coordination/integration/covenant-hpt-lg2ivqqj"
        )
        wal = CHECKPOINT.with_name("inventory.sqlite-wal")
        if wal.exists() and wal.stat().st_size:
            raise RuntimeError("Pending checkpoint")
        with (
            closing(
                sqlite3.connect(CHECKPOINT.as_uri() + "?mode=ro&immutable=1", uri=True)
            ) as db,
            httpx.Client(timeout=10, follow_redirects=False) as client,
            (folder / "report.json").open("x") as target,
        ):
            result = run(db, client)
            json.dump(result, target, indent=2)
            print(folder, result)


def test():
    for city, url in FILES.items():
        assert links(
            f"location-name: Covenant Hospital {city}\nmrf-url: {url}\n".encode()
        ) == {city}
        assert not links(f"location-name: other\nmrf-url: {url}\n".encode())
        doc = {
            "hospital_name": city,
            "standard_charge_information": [
                {
                    "standard_charges": [
                        {
                            "payers_information": [
                                {"payer_name": "TEST", "plan_name": "Exchange"},
                                {"payer_name": "TEST", "plan_name": "HIX"},
                            ]
                        }
                    ]
                }
            ],
        }
        result = describe(json.dumps(doc).encode().split(b"HIX")[0], city)
        assert result["targets"] == [("TEST", "Exchange")]
    print("Offline checks passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--pilot"]:
        pilot()
    else:
        test()
