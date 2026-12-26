"""Verify 2027 Antidote network and SBC evidence, keeping group prices separate."""

import argparse
import collections
import csv
import hashlib
import json
import re
import struct
import subprocess
import zlib
from pathlib import Path
from zipfile import ZipFile

from scripts.discovery_ky import digest, require

PINS = {
    "11819TX0030090.pdf": "199b604d6368a3a349d40d354ffe175308bd9257f28435270e30744c6602e1c5",
    "11819TX0030211.pdf": "02f36e04ef07f7070771c7a58a0b97765cb1de69fab122386abb5b0ee9c00b54",
    "AZ.part": "511565db0fa066a63b9db114640f80b26453ae259aff015e8f50b58a1ff9d735",
    "GA.part": "faf9156b32fc48459275e9c6fd78bac14932156ddc0464bb13f71eea329c174f",
    "GA.zip": "c6809887c45fa860ca911fc3b0b3ea2ae0275749e6e82c9c47b0e2bcd4073099",
    "OH.part": "c6a326da3133e494560506751510e0a71b8d878a4ae939d69b5d3420b8f01878",
    "TX.part": "419e0e7c8d4ee4c41b7df6babbe90ef6dbd6426c0068490fe84c1742961ce197",
    "TX.zip": "49f2290fed86f0f6f0917219c63ed355cec8522c6fbe8c00bb17b28a18b0eb19",
    "az.json": "47635468a1b0506ae73daf40ae8f831787c7f48013d4a631805d8553a8ebc31c",
    "coverage.html": "e0bba084db7cecfded22be9ed3b12ab32317038af8fc764ff4eb5d0d70a8a22d",
    "ga-index.json": "ae6a6c92c156b1d6b4e1a07ba7d270a6c2fb7748aa1fb9ddad45e1020a3edddc",
    "ga.json": "8abc257cc8cdb025cc75be706e37e929bdc2a1db24879e9807509f654ee1a54a",
    "index.json": "a6f10d7ea4b08c0e0dcd3c7d8b36f8ee1508b07d0ec989570e9daca04a7b91ab",
    "landing.html": "dca0d8fb35256568d898df6bb9f94908cad502c3ac55779573b8158b873e6520",
    "off-headers.json": "491f3263f2345ff77d4c3b7e2cbd84960b91f4c85d378dc4d82e9846e7008418",
    "oh.json": "46cd90adad6324bb3721b40cf6f51d87e44ec7b9368d2f7fa93ce4d915d00c82",
    "overlap.json": "7f8f38e40ac1c91cd8a2f9e425493ea054d8319b36ba8216e2d01a4f46bbb7e8",
    "tx.json": "eeec1374bf69deb4e209afe280bebc6e5c7b6ded4adc6496e66e56780476a7a1",
}
TIERS = {"TIERONE", "TIERTWO"}
PREFIX = {
    "AZ": "68445AZ001",
    "GA": "10243GA001",
    "OH": "31981OH001",
    "TX": "11819TX003",
}
DIRECTORY_URL = "https://api.antidotehealth.ai/antidote-{}-{}-2027.json"
LANDING = "https://antidote.mrf.claimsbridge.net/"
INDEX = LANDING + "Download.ashx?file=index.json"
INFO = "https://www.antidotehealth.com/legal/transparency-in-coverage"
MANIFEST = "d326fc2827437f6463ce01f93e14425ddf768daead1cace866d9ff88b4e51701"
FILINGS = "8d58d347019b129de892cbd360e643a6ca5ca40cf37c567d3b15afd53d6bd6a3"
DUPLICATE = "e346623f561e7f143f683cc8bc776c7ea15fb83fa3e8d2b35fe24aa7656a5d7a"


DIRECTORY = {
    "GA": "/mnt/benefitpredict/raw/parity20/clinicians-7a33f993d4017412",
    "OH": Path.home()
    / ".cache/benefitpredict/national-20261212/providers/beed58f1fa57c62eb676.json",
    "TX": Path.home()
    / ".cache/benefitpredict/national-20261212/providers/9615edffb1c022a3404d.json",
    "AZ": Path.home()
    / ".cache/benefitpredict/national-20261212/providers/427ac3a8ee757ab37695.json",
}


def compare_directory(path, ids, samples):
    import ijson

    sha = hashlib.sha256()

    class Reader:
        def read(self, n):
            b = f.read(n)
            sha.update(b)
            return b

    groups = collections.defaultdict(set)
    with open(path, "rb") as f:
        for r in ijson.items(Reader(), "item"):
            if not re.fullmatch(r"[0-9]{10}", str(r.get("npi", ""))):
                continue
            n = int(r["npi"])
            for p in r.get("plans", []):
                if (
                    n
                    and p["plan_id"] in ids
                    and 2027 in p["years"]
                    and p["plan_id_type"] == "HIOS-PLAN-ID"
                ):
                    groups[(p["plan_id"], p["network_tier"])].add(n)
    all_npis = set().union(*groups.values())
    return {
        "sha256": sha.hexdigest(),
        "all_npis": len(all_npis),
        "overlap_by_file": {k: len(v & all_npis) for k, v in samples.items()},
        "plans": {
            pid: {
                tier: {
                    "directory": len(groups[pid, tier]),
                    "overlap": {
                        k: len(v & groups[pid, tier]) for k, v in samples.items()
                    },
                }
                for tier in ("TIERONE", "TIERTWO")
            }
            for pid in sorted(ids)
        },
    }


def group_references(raw):
    """Use the complete reference array and ignore all subsequent prices."""
    pre, marker, _ = raw.partition(b'"in_network"')
    require(marker and pre.rstrip().endswith(b","), "Incomplete references")
    data = json.loads(pre.rstrip()[:-1] + b"}")
    require(
        data["plan_id_type"] == "ein"
        and data["plan_id"] == "341874064"
        and data["plan_market_type"] == "group"
        and data["plan_name"] == "Antidote"
        and data["last_updated_on"] == "2026-12-01"
        and data["version"] == "v2.2.0",
        "Hold for new disclosure review",
    )
    refs = data["provider_references"]
    require(
        all(r["network_name"] == ["Antidote"] for r in refs), "Check network changes"
    )
    npis = {n for r in refs for g in r["provider_groups"] for n in g["npi"] if n > 0}
    return len(refs), npis


def rate_file(root, state):
    blob = (root / (state + ".part")).read_bytes()
    n, h = struct.unpack_from("<HH", blob, 26)
    name = f"Antidote{state}_in-Network-rates.json"
    require(blob[30 : 30 + n].decode() == name, "Wrong file name")
    raw = zlib.decompressobj(-15).decompress(blob[30 + n + h :], 10_000_000)
    count, npis = group_references(raw)
    info = {
        "url": LANDING + "Download.ashx?file=2026-12-01_" + name + ".zip",
        "group_count": count,
        "unique_nonzero_npis": len(npis),
    }
    if state in {"TX", "GA"}:
        path = root / (state + ".zip")
        with path.open("rb") as source:
            require(source.read(len(blob)) == blob, "Prefix mismatch")
        with ZipFile(path) as z, z.open(name) as member:
            require(
                hashlib.file_digest(member, "sha256").hexdigest() == DUPLICATE,
                "New cross-state files",
            )
        info["inner_sha256"] = DUPLICATE
    return info, npis


def plans(rows, state):
    """Re-index the source links by the HIOS ID on the SBC, retaining mismatches."""
    by_id, links = {}, {}
    for r in rows:
        pid = r["plan_id"]
        require(
            pid.startswith(PREFIX[state])
            and pid not in by_id
            and r["years"] == [2027]
            and r["plan_id_type"] == "HIOS-PLAN-ID"
            and {n["network_tier"] for n in r["network"]} == TIERS,
            "Unexpected plan",
        )
        url = r["summary_url"]
        match = re.fullmatch(
            r"https://antidotehealth\.com/assets/docs/27/m-27-"
            + state.lower()
            + r"-en-ifp-sbc-(\d{5}[A-Z]{2}\d{7})-(0[01])-.+-(on|off)\.pdf",
            url,
        )
        require(
            match
            and match[1] not in links
            and (match[2], match[3]) in (("00", "off"), ("01", "on")),
            "Bad SBC identity",
        )
        links[match[1]] = (url, match[2])
        by_id[pid] = r
    require(by_id.keys() == links.keys(), "Missing or foreign SBC")
    return by_id, links


def check_pdf(path, sha, pid, variant, metal):
    require(digest(Path(path)) == sha, "SBC hash changed")
    text = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "1", "-l", "1", path, "-"], text=True
    )
    require(
        "01/01/2027-12/31/2027" in text
        and f"-sbc-{pid}-{variant}-" in text.splitlines()[0]
        and re.search(r"Antidote Health [^\n]+: " + metal + r"\b", text),
        "SBC first-page conflict",
    )


def catalog(root, sbcs, filings):
    on, off, held = {}, {}, []
    headers = json.loads((root / "off-headers.json").read_bytes())
    for state, prefix in PREFIX.items():
        rows, links = plans(
            json.loads((root / (state.lower() + ".json")).read_bytes()), state
        )
        for pid, row in rows.items():
            url, v = links[pid]
            record = {"name": row["marketing_name"].strip(), "sbc": url}
            if v == "00":
                status, kind, size, final_url = headers[pid]
                require(
                    state == "TX"
                    and pid not in filings
                    and status == 200
                    and kind == "application/pdf"
                    and final_url.endswith("/" + url.split("/")[-1]),
                    "Reconcile off-exchange row",
                )
                key = pid + ".pdf"
                record["head_bytes"] = int(size)
                if key in PINS:
                    check_pdf(root / key, PINS[key], pid, v, record["name"].split()[0])
                    record["verified_pdf_sha256"] = PINS[key]
                off[pid] = record
            else:
                require(pid in filings, "Missing filed plan")
                if row["summary_url"] != url:
                    metal = filings[pid]["metal"]
                    require(
                        record["name"] == filings[pid]["name"]
                        and record["name"].startswith(metal),
                        "Conflicting filing",
                    )
                    doc = sbcs[url]
                    check_pdf(doc["path"], doc["sha256"], pid, v, metal)
                    record.update(
                        rejected_summary_url=row["summary_url"],
                        verified_pdf_sha256=doc["sha256"],
                        source_path=doc["path"],
                    )
                on[pid] = record
        held.extend(
            pid for pid in filings if pid.startswith(prefix) and pid not in rows
        )
    require(
        (
            len(on),
            len(off),
            len(held),
            sum("rejected_summary_url" in v for v in on.values()),
        )
        == (113, 16, 10, 8),
        "New plan scope",
    )
    return on, off, sorted(held)


def review(root, parity, scan=False):
    for filename, sha in PINS.items():
        if filename == "overlap.json" and scan:
            continue
        require(digest(root / filename) == sha, "Changed " + filename)
    require(
        digest(parity / "filings-2027.csv") == FILINGS
        and digest(parity / "manifest.csv") == MANIFEST,
        "Changed filing sources",
    )
    with (parity / "filings-2027.csv").open() as f:
        filings = {
            r["hios_id"]: r
            for r in csv.DictReader(f)
            if r["year"] == "2027" and r["hios_id"].startswith(tuple(PREFIX.values()))
        }
    with (parity / "manifest.csv").open() as f:
        sbcs = {
            r["source"]: r
            for r in csv.DictReader(f)
            if r["source"].startswith("https://antidotehealth.com/assets/docs/27/")
        }
    on, off, held = catalog(root, sbcs, filings)
    index = json.loads((root / "index.json").read_bytes())
    (entry,) = index["reporting_structure"]
    (group,) = entry["reporting_plans"]
    require(
        index["last_updated_on"] == "2026-12-24"
        and group["plan_market_type"] == "group"
        and group["plan_id"] == "341874064",
        "Changed index scope",
    )
    status = {}
    samples = {}
    for state in PREFIX:
        s = state.lower()
        record, samples[state] = rate_file(root, state)
        require(
            record["url"] in {f["location"] for f in entry["in_network_files"]},
            "Unlisted file",
        )
        record["plans_url"] = DIRECTORY_URL.format("plan", s)
        record["providers_url"] = DIRECTORY_URL.format("provider", s)
        status[state] = record
    if scan:
        evidence = {
            state: compare_directory(
                path, {pid for pid in filings if pid.startswith(PREFIX[state])}, samples
            )
            for state, path in DIRECTORY.items()
        }
        blob = (json.dumps(evidence, sort_keys=True, indent=2) + "\n").encode()
        require(
            hashlib.sha256(blob).hexdigest() == PINS["overlap.json"],
            "Directory audit changed",
        )
    else:
        evidence = json.loads((root / "overlap.json").read_bytes())
    for state, row in evidence.items():
        status[state]["provider_directory_sha256"] = row["sha256"]
        valid = {pid for pid in on if pid.startswith(PREFIX[state])}
        require(
            set(row["plans"])
            == valid | {pid for pid in held if pid.startswith(PREFIX[state])},
            "Unexpected directory IDs",
        )
        for pid in valid:
            on[pid]["tiers"] = row["plans"][pid]
    return {
        "index": INDEX,
        "notice": INFO,
        "retrieved": "2026-12-25",
        "source_hashes": PINS,
        "index_scope": group,
        "individual_price_matches": 0,
        "files": status,
        "marketplace": on,
        "off_exchange": off,
        "filings_without_plan_record": held,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("parity", type=Path)
    parser.add_argument(
        "--scan",
        action="store_true",
        help="Recheck the four local clinician directories",
    )
    args = parser.parse_args()
    print(
        json.dumps(review(args.root, args.parity, args.scan), indent=2, sort_keys=True)
    )
