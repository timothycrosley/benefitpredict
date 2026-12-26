"""Trace original UHC facility entries for conditional DRG schedules. Research only."""

import hashlib
import json
import tempfile
from collections import defaultdict
from pathlib import Path

import duckdb
import ijson

from scripts.marketplace_admission_originals import OUT, losses
from scripts.marketplace_maternity_gaps import DIRECTORY, MATCH, MATCHSHA, Reader
from scripts.national_address import street_keys
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

BASE = OUT / "admission-scopes-b1_nv881"
PIN = "ea831f9f9dd8aeaa8b74dd38bf09e3ab468d51ab37f6eec99ee59bf6b520acdf"
AUDIT = "84c0ef2ceb3963cd9a818462a5e5cda93e9bf549843755eacf07ff781a9ca106"


def local(a, site):
    return (
        a.get("state") == site["state"]
        and str(a.get("zip"))[:5] == site["postal"]
        and (a.get("city") or "").strip().upper() == site["city"].strip().upper()
        and bool(
            set(street_keys(a.get("address") or "")).intersection(
                street_keys(site["street"])
            )
        )
    )


def scan(path, digest, sites, lost):
    proof = []
    with path.open("rb") as f:
        stream = Reader(f)
        for index, r in enumerate(ijson.items(stream, "item")):
            n = r.get("npi")
            if n not in sites or r.get("type") != "FACILITY":
                continue
            site = sites[n]
            addresses = r["addresses"]
            hits = [i for i, a in enumerate(addresses) if local(a, site)]
            plans = defaultdict(set)
            for plan in r["plans"]:
                if (
                    plan.get("plan_id_type") == "HIOS-PLAN-ID"
                    and plan["plan_id"] in lost[site["county"]]
                    and 2027 in plan.get("years", [])
                ):
                    plans[plan["plan_id"]].add(plan.get("network_tier"))
            proof.append(
                {
                    "npi": n,
                    "ccn": site["ccn"],
                    "county": site["county"],
                    "position": index,
                    "source_sha": digest,
                    "types": r.get("facility_type"),
                    "name": r.get("facility_name"),
                    "updated": r.get("last_updated_on"),
                    "addresses": len(addresses),
                    "street": hits,
                    "units": [addresses[i].get("address_2") for i in hits],
                    "plans": {p: sorted(t, key=str) for p, t in plans.items()},
                    "credit": 0,
                }
            )
        require(stream.h.hexdigest() == digest, "Directory drift")
    return proof


def run():
    require(
        hashfile(BASE / "summary.json") == PIN
        and hashfile(BASE / "observations.json")
        == json.loads((BASE / "summary.json").read_bytes())["sha"],
        "Audit drift",
    )
    require(
        hashfile(DIRECTORY / "audit.json") == AUDIT and hashfile(MATCH) == MATCHSHA,
        "Site drift",
    )
    catalog = json.loads((DIRECTORY / "audit.json").read_bytes())
    wanted = defaultdict(set)
    lost = defaultdict(set)
    for x in losses():
        lost[x["county"]].add(x["plan"])
    for x in json.loads((BASE / "observations.json").read_bytes()):
        if (
            x["capability"] == "Yes"
            and x["identity"] in ("exact", "suffix")
            and not x["prior"]
            and x["cents"]
            and x["typed"]
        ):
            wanted[x["state"]].add(x["npi"])
    with duckdb.connect(config={"threads": 1}) as d:
        q = d.execute(
            "select state,npi,county,postal,city,street,ccn from read_parquet(?)",
            [str(MATCH)],
        )
        by_id = defaultdict(list)
        for row in q.fetchall():
            by_id[row[:2]].append(
                dict(zip([c[0] for c in q.description], row, strict=True))
            )
    with reservation(5000000):
        folder = Path(
            tempfile.mkdtemp(prefix="conditional-directory-", dir=data_directory(OUT))
        )
        print(folder, flush=True)
    for st in sorted(wanted):
        with reservation(5000000):
            meta = catalog[st]
            path = (
                ROOT
                / "raw/parity20"
                / (
                    "clinicians-"
                    + hashlib.sha256(meta["directory"].encode()).hexdigest()[:16]
                )
            )
            sites = {}
            for n in wanted[st]:
                (sites[n],) = by_id[st, n]
            proof = scan(path, meta["sha256"], sites, lost)
            (folder / (st + ".json")).write_text(
                json.dumps(
                    {
                        "source": meta["directory"],
                        "sha": meta["sha256"],
                        "wanted": sorted(sites),
                        "entries": proof,
                    },
                    indent=2,
                )
            )
            print(
                st,
                [
                    (x["ccn"], len(x["plans"]), x["addresses"], x["street"], x["types"])
                    for x in proof
                ],
                flush=True,
            )


if __name__ == "__main__":
    run()
