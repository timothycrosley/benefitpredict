"""Small, non-publishing probes for named insurance products in Texas hospital files."""

import csv
import hashlib
import io
import json
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import httpx

from scripts.wa_storage import ROOT, data_directory, reservation

PAGES = {
    "https://www.texashealth.org/cms-hpt.txt": "https://thrpricetransparency01.blob.core.windows.net/mrf/752890358_texas-health-presbyterian-hospital-allen_standardcharges.csv",
    "https://www.bswhealth.com/cms-hpt.txt": "https://wadcdn.azureedge.net/bswhealth/com/siteassets/pricing-transparency/751837454_baylor-university-medical-center_standardcharges.csv",
    "https://www.houstonmethodist.org/cms-hpt.txt": "https://www.houstonmethodist.org/-/media/files/patient-resources/74110155_the-methodist-hospital_standardcharges.ashx",
    "https://memorialhermann.org/cms-hpt.txt": "https://memorialhermann.org/-/media/memorial-hermann/org/files/patients-and-visitors/cms-standard-hospital-charges/741152597_memorial-hermann-cypress-hospital_standardcharges.ashx",
}


def probe(client, url, limit, attempts, *, sample=False):
    row = {
        "at": datetime.now(UTC).isoformat(),
        "url": url,
        "status": None,
        "failure": None,
    }
    attempts.append(row)
    try:
        headers = {"Accept-Encoding": "identity"}
        if sample:
            headers["Range"] = f"bytes=0-{limit - 1}"
        with client.stream("GET", url, headers=headers) as response:
            status = row["status"] = response.status_code
            row["length"] = response.headers.get(
                "content-range"
            ) or response.headers.get("content-length")
            row["content_type"] = response.headers.get("content-type")
            if status not in (200, 206):
                row["failure"] = (
                    "access restriction"
                    if status in (401, 403, 429)
                    else "missing file"
                    if status in (404, 410)
                    else "HTTP status"
                )
                return None
            if response.headers.get("content-encoding", "identity") != "identity":
                row["failure"] = "unsupported format"
                return None
            data = bytearray()
            for chunk in response.iter_raw(16_384):
                data.extend(chunk[: limit - len(data)])
                if len(data) >= limit:
                    break
            row.update(bytes=len(data), prefix_sha256=hashlib.sha256(data).hexdigest())
            return bytes(data)
    except httpx.HTTPError as error:
        detail = str(error)
        row["detail"] = detail[:200]
        row["failure"] = (
            "timeout"
            if isinstance(error, httpx.TimeoutException)
            else "DNS failure"
            if "name" in detail.lower()
            else "TLS failure"
            if re.search("TLS|SSL|CERTIFICATE", detail)
            else "transport error"
        )
        return None


def identify(data):
    if data.startswith(b"PK"):
        return {"format": "zip", "failure": "unsupported format"}
    try:
        text = data.decode("utf-8-sig", errors="replace").rsplit("\n", 1)[0]
        rows = csv.reader(io.StringIO(text))
        metadata = next(rows)
        values = next(rows)
        fields = next(rows)
        if not metadata or metadata[0].strip().lower() != "hospital_name" or not fields:
            return {"format": "unrecognized", "failure": "unsupported format"}
        header = [field.strip().lower() for field in fields]
        labels = set()
        if "payer_name" in header and "plan_name" in header:
            form = "tall"
            i, j = header.index("payer_name"), header.index("plan_name")
            for row in rows:
                if len(row) == len(fields):
                    labels.add((row[i], row[j]))
        else:
            form = "wide"
            for name in fields:
                parts = name.split("|")
                if len(parts) >= 4 and parts[0].strip().lower() == "standard_charge":
                    labels.add((parts[1], parts[2]))
        return {
            "format": form,
            "columns": len(fields),
            "hospital": values[0],
            "date": values[1],
            "version": values[2],
            "labels": len(labels),
            "relevant": [
                list(pair)
                for pair in sorted(labels)
                if re.search(
                    r"united|uhc|exchange|marketplace|40220|\bifp\b",
                    " ".join(pair),
                    re.IGNORECASE,
                )
            ],
            "failure": "insufficient matching evidence",
        }
    except StopIteration, csv.Error, IndexError:
        return {"format": "unreadable prefix", "failure": "unsupported format"}


def run():
    attempts = []
    with httpx.Client(timeout=15, follow_redirects=False) as client:
        for page, url in PAGES.items():
            body = probe(client, page, 65_536, attempts)
            if not body:
                continue
            links = [
                line.split(":", 1)[1].strip()
                for line in body.decode("utf-8-sig", errors="replace").splitlines()
                if line.lower().strip().startswith("mrf-url:")
            ]
            attempts[-1]["links"] = links
            if url not in links:
                attempts[-1]["failure"] = "stale source"
                continue
            data = probe(client, url, 262_144, attempts, sample=True)
            if data:
                attempts[-1].update(identify(data))
    with reservation(5_000_000):
        out = Path(
            tempfile.mkdtemp(
                prefix="uhc-hpt-",
                dir=data_directory(ROOT / "reports/national-discovery"),
            )
        )
        (out / "attempts.json").write_text(json.dumps(attempts, indent=2))
        print(out)


if __name__ == "__main__":
    run()
