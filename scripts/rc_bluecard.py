"""Read only Washington BlueCard references from Anthem's December index."""

import gzip
import hashlib
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from scripts.rc_december import ANT, BLUE, ROOT, check, download
from scripts.rc_employers import group_record

MEDICAL = re.compile(
    r"\b(PPO|POS|EPO|BLUE ACCESS|BLUE PREFERRED|KEY ?CARE|PREFERRED|BLUE CHOICE|HEALTHKEEPERS OPEN ACCESS)\b",
    re.IGNORECASE,
)
OTHER = re.compile(
    r"DENTAL|VISION|DRUG|PHARM|MEDICARE|MEDICAID|BEHAVIOR|DIABET|ONLINE|VIRTUAL|HMO|TELEHEALTH",
    re.IGNORECASE,
)


def blue_links(item):
    mirrors = {}
    for link in item.get("in_network_files", []):
        u = urlsplit(link["location"])
        name = u.path[1:]
        if (
            name not in BLUE
            or u.scheme != "https"
            or not (u.hostname or "").endswith(".mrf.bcbs.com")
        ):
            continue
        if link["description"] != (
            "Premera BC : PrudentBuyer Washington"
            if name in BLUE[:4]
            else "Regence BlueShield : BlueCard PPO"
        ):
            continue
        mirrors.setdefault(u.hostname, {})[name] = link["location"]
    return mirrors


def scan():
    check()
    urls = {}
    count = 0
    with (
        gzip.open(ROOT / "anthem.gz") as source,
        gzip.open(ROOT / "blue.jsonl.gz", "wt") as out,
    ):
        header = json.loads(b"".join(next(source) for _ in range(5)) + b"]}")
        if (
            header["last_updated_on"] != "2026-12-01"
            or header["reporting_entity_name"] != "Anthem Inc"
        ):
            raise ValueError(header)
        for line in source:
            if b"_430_65B0_" not in line and b"_932_67B0_" not in line:
                continue
            text = line.decode().strip()
            item, end = json.JSONDecoder().raw_decode(text)
            if text[end:].strip() not in (",", "", "]}", "]"):
                raise ValueError(repr(text[end : end + 8]))
            mirrors = blue_links(item)
            for host, files in mirrors.items():
                urls.setdefault(host, {}).update(files)
            if not mirrors:
                continue
            for plan in item["reporting_plans"]:
                name = (plan.get("plan_name") or "").split(" - ")[0]
                if not MEDICAL.search(name) or OTHER.search(name):
                    continue
                for sponsor, label, ein, _ in group_record(plan, {}):
                    if sponsor and label and ein:
                        print(
                            json.dumps(
                                [
                                    sponsor,
                                    label,
                                    ein,
                                    {h: sorted(fs) for h, fs in mirrors.items()},
                                ]
                            ),
                            file=out,
                        )
                        count += 1
    (ROOT / "hosts.json").write_text(json.dumps(urls))
    print(count, len(urls), flush=True)


def signature(item):
    host, name, url = item
    raw = subprocess.check_output(
        [
            "curl",
            "-fsSL",
            "--retry",
            "3",
            "-r",
            "0-63",
            "--max-filesize",
            "128",
            "-D",
            "-",
            "-o",
            "/dev/null",
            url,
        ],
        stderr=subprocess.DEVNULL,
    )
    headers = {
        k.lower(): v.strip()
        for line in raw.decode("latin1").splitlines()
        if ":" in line
        for k, v in [line.split(":", 1)]
    }
    etag = headers.get("etag", "")
    if not re.fullmatch('"[0-9a-f]{32}(-[0-9]+)?"', etag):
        raise ValueError(host)
    return host, name, (int(headers["content-range"].split("/")[-1]), etag)


def verify():
    check()
    urls = json.loads((ROOT / "hosts.json").read_text())
    original = "empirebcbs.mrf.bcbs.com"
    evidence = {}
    with ThreadPoolExecutor(4) as pool:
        for host, name, fingerprint in pool.map(
            signature,
            [(h, n, u) for h, entries in urls.items() for n, u in entries.items()],
        ):
            evidence.setdefault(host, {})[name] = fingerprint
    for name in BLUE:
        size, etag = evidence[original][name]
        path = ROOT / "raw" / name
        if path.stat().st_size != size:
            raise ValueError(name)
        # Verify the actual first-host download against its S3 object tag.
        parts = int(etag.strip('"').split("-")[1]) if "-" in etag else 1
        with path.open("rb") as f:
            chunks = [
                hashlib.md5(b, usedforsecurity=False).digest()
                for b in iter(lambda: f.read(100 * 1024 * 1024), b"")
            ]
        if parts == 1:
            with path.open("rb") as f:
                actual = hashlib.file_digest(
                    f, lambda: hashlib.md5(usedforsecurity=False)
                ).hexdigest()
        else:
            actual = (
                hashlib.md5(b"".join(chunks), usedforsecurity=False).hexdigest()
                + "-"
                + str(len(chunks))
            )
        if actual != etag.strip('"'):
            raise ValueError((name, actual, etag))
    accepted = {
        h: [n for n, x in fs.items() if x == evidence[original][n]]
        for h, fs in evidence.items()
    }
    (ROOT / "verified.json").write_text(json.dumps(accepted, indent=2))
    (ROOT / "tags.json").write_text(json.dumps(evidence, indent=2))
    print(len(accepted), sum(map(len, accepted.values())))


if __name__ == "__main__":
    check()
    download(ANT, ROOT / "anthem.gz", 12_000_000_000)
    scan()
    (ROOT / "raw").mkdir(exist_ok=True)
    for name, url in json.loads((ROOT / "hosts.json").read_text())[
        "empirebcbs.mrf.bcbs.com"
    ].items():
        download(url, ROOT / "raw" / name, 2_000_000_000)
    verify()
