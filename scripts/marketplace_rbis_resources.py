"""Check plan-resource links from dated SBCs. Never infer providers or covered drugs."""

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from collections import Counter
from functools import lru_cache
from pathlib import Path

import duckdb

from scripts.marketplace_illinois import pdf
from scripts.marketplace_illinois_bcbs import CACHE as IL_CACHE
from scripts.marketplace_kentucky import RAW
from scripts.marketplace_newmexico import CACHE as NM_CACHE
from scripts.marketplace_rbis_benefits import checksum
from scripts.marketplace_rbis_benefits_compare import references
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

CACHE = ROOT / "raw/national-coverage/rbis-resources"
PINS = {
    "2027_IL_6T_HMO_POS_HIM.pdf": "c311e86b93e915df61dc333502806740cd964016459e2190972649bfbb26113e",
    "2027_IL_4T_HMO_POS_HIM.pdf": "d91df521f9c469969b18b1bb7ea80cfe0ebc0b3eb2449fed80d3be0dd996b89e",
    "2027_IL_6T_HIM.pdf": "01a32e95291dc470c21e56477e41a7b9e71aba59231c10738a681674d5656c99",
    "2027_IL_4T_HIM.pdf": "bd876b13e2aa66b65f1deeb692b1e3c5d675ab818e96a346e2bee95353df81a0",
    "2027_NM_5T_HIE.pdf": "2548cbf1d676dfeb0e7a1b0af9ed289e84ccb4f9b11a957b73e123f750c3a3ab",
    "2027_NM_6T_HIE.pdf": "bf2754a802f2f26c8b474fc3a1ead996868858a8cedce911c1a39443934d8ead",
    "ky-formulary": "01cadd579e0f23a21bf5d1f01766d129b7804905577973829cbf71e2beec9a69",
    "il-formulary": "34e8d34265b73e9019b0d0f337d45909eb03dff86ecd8887e0fff9a6a48ba3b5",
}


def archived(url):
    return RAW / ("sbc-" + hashlib.sha256(url.encode()).hexdigest()[:16])


@lru_cache(maxsize=300)
def annotations(path, expected):
    require(checksum(path) == expected, "SBC hash drift")
    text = pdf(path)
    require("01/01/2027" in text and "12/31/2027" in text, "SBC dates")
    urls = {
        r.split()[-1]
        for r in subprocess.check_output(
            ["pdfinfo", "-url", path], text=True
        ).splitlines()
        if "https://" in r
    }
    (drug,) = [
        u
        for u in urls
        if "myprime.com/content/" in u
        or "client.formularynavigator.com/" in u
        or u.endswith("/2027formulary")
    ]
    (directory,) = [
        u
        for u in urls
        if re.fullmatch(
            r"https://www\.bcbs(?:il|nm)\.com/(?:blueprecisionhmo|bluecaredirect|myblueplus|bluechoicepreferredppo|bluecomm)",
            u,
        )
        or u.startswith("https://www2.phs.org/providers")
        or u.endswith("/findadoc")
    ]
    return drug, directory, text


@lru_cache(maxsize=32)
def title_page(path):
    return " ".join(
        subprocess.check_output(
            ["pdftotext", "-f", "1", "-l", "1", "-layout", path, "-"], text=True
        ).split()
    ).replace("–", "-")


def formulary_status(pid, name, page):
    if pid.startswith("36096IL"):
        require(
            "January 2027" in page and name in page,
            "Illinois drug list design mismatch",
        )
        return "2027 issuer design and formulary title"
    if pid.startswith("75605NM"):
        require("January 2027" in page and "bcbsnm.com" in page, "New Mexico drug list")
    else:
        state = pid[5:7]
        require(
            "EFFECTIVE JANUARY 1, 2027" in page
            and {"IL": "AmbetterHealth.com/en/il", "KY": "of Kentucky"}[state] in page,
            "Ambetter year/state",
        )
    return "2027 SBC ID and dated formulary"


def destination(pid, url, kind, attempts, name):
    record = attempts.get(url)
    if record and record.get("reason"):
        return None, record["reason"]
    path = CACHE / record["file"] if record else archived(url)
    if not path.is_file():
        return None, "unverified link"
    sha = checksum(path)
    if record:
        require(record["sha256"] == sha, "Destination drift")
    if kind == "provider directory":
        if (
            pid.startswith("57173")
            and "Find a Doctor | Presbyterian Healthcare Services" in path.read_text()
        ):
            return sha, "issuer directory landing page only"
        return sha, "insufficient matching evidence"
    if pid.startswith("57173"):
        body = path.read_text()
        require(
            (
                "Presbyterian Clear Cost Metal Plans"
                if "Clear Cost" in name
                else "PHP Individual and Family Metal Plans"
            )
            in body,
            "Undated formulary product mismatch",
        )
        return sha, "issuer formulary page, date unverified"
    key = record["file"] if record else url.split("/")[-1]
    require(PINS[key] == sha, "Review changed formulary")
    return sha, formulary_status(pid, name, title_page(path))


def build(rbis, il, nm):
    refs, inputs = references(il, nm)
    attempts = {
        r["url"]: r
        for r in map(json.loads, (CACHE / "attempts.jsonl").read_text().splitlines())
    }
    names = {
        p["hios_id"]: p["name"] for p in json.loads((il / "filings.json").read_bytes())
    }
    names.update(
        {
            p["id"][:-3]: p["name"]
            for p in json.loads((nm / "benefits.json").read_bytes())
            if p["variant"] == "Base"
        }
    )
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db:
        plan_input = rbis / "base.parquet"
        require(
            checksum(plan_input)
            == json.loads((rbis / "metadata.json").read_bytes())["files"][
                "base.parquet"
            ],
            "RBIS drift",
        )
        inputs[str(plan_input)] = checksum(plan_input)
        ids = {
            p: (network, drug)
            for p, network, drug in db.execute(
                "select plan_id,network_id,formulary_id from read_parquet(?) where candidate_2027",
                [str(plan_input)],
            ).fetchall()
        }
    pins = {}
    for prefix, filename in [
        ("72001", "national_kentucky_sources.json"),
        ("27833", "national_il_ambetter_sources.json"),
    ]:
        pins[prefix] = json.loads((Path("scripts") / filename).read_bytes())
    sbcs = {
        r["sbc"]: r["sha256"] for r in json.loads((il / "benefits.json").read_bytes())
    }
    for folder in (nm,):
        metadata = json.loads((folder / "metadata.json").read_bytes())
        sbcs.update(metadata["source_urls"])
    links = []
    for pid, ref in sorted(refs.items()):
        url = ref["source"]
        path = archived(url)
        if pid.startswith("36096IL"):
            path = IL_CACHE / url.split("/")[-1]
        if pid.startswith("57173") and checksum(path) != sbcs[url]:
            path = NM_CACHE / (url[-5:] + ".pdf")
        expected = pins[pid[:5]][pid + "-01"] if pid[:5] in pins else sbcs[url]
        drug, directory, text = annotations(path, expected)
        if ref["basis"] == "issuer SBC ID":
            require(pid + "-01" in text, "SBC identity")
        for which, kind, endpoint in [
            (0, "provider directory", directory),
            (1, "formulary", drug),
        ]:
            label = ids[pid][which] if pid in ids else None
            sha, status = destination(pid, endpoint, kind, attempts, names.get(pid))
            links.append(
                {
                    "plan_id": pid,
                    "state": pid[5:7],
                    "kind": kind,
                    "label": label,
                    "url": endpoint,
                    "status": status,
                    "destination_sha": sha,
                    "sbc": url,
                    "sbc_sha": expected,
                    "basis": ref["basis"],
                    "year": 2027,
                    "candidate_rbis_id": pid in ids,
                }
            )
    require(len(links) == 514, "Resource count")
    return links, inputs, list(attempts.values())


def run(rbis, il, nm):
    links, inputs, attempts = build(rbis, il, nm)
    summary = dict(Counter(r["status"] for r in links))
    with reservation(3000000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="rbis-resources-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        (out / "sources.json").write_text(
            json.dumps(links, indent=2, sort_keys=True) + "\n"
        )
        report = {
            "private": True,
            "inputs": inputs,
            "summary": summary,
            "attempts": attempts,
            "files": {"sources.json": checksum(out / "sources.json")},
            "scope": "Resource labels are candidate RBIS IDs only. Links extracted from 2027 issuer base SBCs. No drug, pharmacy, provider participation, or eligibility inferred.",
        }
        (out / "metadata.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n"
        )
        print(out, summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("rbis", "il", "nm"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
