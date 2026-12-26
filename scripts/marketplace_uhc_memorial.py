"""Private acquisition of the indexed Memorial City file with an 80 MB cap."""

import json
import sys
import tempfile
from pathlib import Path

import httpx

from scripts.marketplace_uhc_hpt import probe
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

URL = "https://memorialhermann.org/-/media/memorial-hermann/org/files/patients-and-visitors/cms-standard-hospital-charges/741152597_memorial-hermann-memorial-city-medical-center_standardcharges.ashx"
LIMIT = 80_000_000
INDEX = "6a806b8454b4c14cd8826ecc616a56cb09b437e666951bebb8ad53ce588975d9"


def download(index):
    require(
        hashfile(index) == INDEX and URL in json.loads(index.read_bytes())[-2]["links"],
        "Missing indexed link",
    )
    folder = ROOT / "raw/national-coverage/memorial-city" / INDEX
    dest = folder / "source.csv"
    log = folder / "attempts.json"
    if dest.exists():
        require(
            hashfile(dest) == json.loads(log.read_bytes())[-1]["prefix_sha256"],
            "Source drift",
        )
        return dest
    attempts = json.loads(log.read_bytes()) if log.exists() else []
    with httpx.Client(timeout=25, follow_redirects=False) as client:
        data = probe(client, URL, LIMIT, attempts)
    last = attempts[-1]
    if data and (
        len(data) >= LIMIT
        or last["status"] != 200
        or (last["length"] and str(len(data)) != last["length"])
        or not data.lstrip(b"\xef\xbb\xbf")
        .lower()
        .startswith((b"hospital_name", b'"hospital_name"'))
    ):
        last["failure"] = "unsupported format"
        data = None
    with reservation(85_000_000):
        data_directory(folder)
        log.write_text(json.dumps(attempts, indent=2))
        print(last, flush=True)
        require(bool(data), "Incomplete or unsupported file")
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
            tmp.write(data)
        Path(tmp.name).rename(dest)
    return dest


if __name__ == "__main__":
    print(download(Path(sys.argv[1])))
