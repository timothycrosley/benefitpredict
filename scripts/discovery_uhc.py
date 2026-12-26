"""Offline product-only United Healthcare Insurance Company inpatient review.

Keep UHC's two similarly named TOCs separate. Require the exact local exchange
role, a single facility, typed terms, explicit plan/year/tier, and independent
county evidence. Nothing here establishes eligibility or a 2027 contracted price.
"""

import csv
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.discovery_rates import digest, require
from scripts.wa_storage import ROOT

TOC = "https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_United-Healthcare-Insurance-Company_index.json"
ENTITY = "United-Healthcare-Insurance-Company"
INDEX = ROOT / "cache/discovery19/d881a2ea7a8859f8"
REPORT = ROOT / "reports/national-discovery"
FD = REPORT / "facility-directory-jqhgoes4"
CROSSWALK = REPORT / "hospital-counties-vsna9bvi"
ADMIT = (
    ROOT
    / "normalized/national-coverage/admissions/4aa7ee4ba8a9a7a4d84d502c4edf4aef61e3fcb8d8b6e248787b81f09f1a4cf5"
)
REG = ROOT / "staging/national-providers-20261220/registry.parquet"
STATE = {"NE": "Nebraska", "AL": "Alabama", "IN": "Indiana", "WY": "Wyoming"}
WORK = Path("build/discovery-uhchosp")
METHODIST = Path("build/discovery-hpt/methodist.txt")
METHODIST_URL = "https://bestcare.org/cms-hpt.txt"


def exchange(index):
    require(
        index["reporting_entity_name"] == ENTITY
        and index["reporting_entity_type"] == "Insurer"
        and index["last_updated_on"] == "2027-01-01"
        and index["version"] == "2.0.0",
        "Changed index",
    )
    routes = defaultdict(dict)
    for position, structure in enumerate(index["reporting_structure"]):
        for plan in structure["reporting_plans"]:
            product = plan["plan_id"]
            state = product[5:7]
            if state not in STATE:
                continue
            network = STATE[state] + "-Provider-Network"
            if plan["plan_name"] != network:
                continue
            require(
                re.fullmatch(r"\d{5}[A-Z]{2}\d{3}", product)
                and plan["plan_market_type"] == "individual"
                and plan["plan_id_type"] == "HIOS"
                and plan["issuer_name"] == ENTITY,
                "Wrong product scope",
            )
            url = (
                TOC.removesuffix("_index.json")
                + f"_Insurer_{network}_{state}NETWORKEXGN_in-network-rates.json.gz"
            )
            require(
                [f["location"] for f in structure["in_network_files"]] == [url],
                "Unreviewed file role",
            )
            require(product not in routes[state], "Duplicate local product")
            routes[state][product] = {"url": url, "position": position}
    return dict(routes)


def represented(path):
    found = {}
    for plan in json.loads(path.read_bytes()):
        if 2027 not in plan["years"]:
            continue
        pid = plan["plan_id"]
        require(
            pid not in found and plan["plan_id_type"] == "HIOS-PLAN-ID",
            "Duplicate or untyped plan",
        )
        if plan["network"] == [{"network_tier": "NON-PREFERRED"}]:
            found[pid] = plan["marketing_name"]
    return found


def legal(s):
    return re.sub(r"[^A-Z0-9]", "", re.sub(r"[, ]+(?:LLC|INC)\.?$", "", s.upper()))


def aliases(npis, inputs):
    path = ROOT / "raw/parity20/NPPES_Data_Dissemination_December_2026_V2.zip"
    member = "othername_pfile_20050523-20261213.csv"
    names = defaultdict(set)
    h = hashlib.sha256()
    with ZipFile(path) as z, z.open(member) as f:
        require(z.getinfo(member).file_size < 60_000_000, "NPPES size")
        for line in f:
            h.update(line)
            if line[1:11].decode("ascii") in npis:
                npi, other, kind, day = next(csv.reader([line.decode("utf-8")]))
                if kind == "3" and npi in npis:
                    names[npi].add((other, day))
    inputs[str(path) + "!" + member] = h.hexdigest()
    return names


def billing(name, org, labels, aligned, alternate=(), facility=""):
    if not name or not org or not legal(name):
        return "missing"
    if labels != 1:
        return "conflicting labels"
    if legal(name) != legal(org):
        if name.upper() == facility.upper() and any(
            alias.upper() == name.upper() for alias, _ in alternate
        ):
            return "NPPES alternate name and exact directory"
        return "name mismatch"
    return "official EIN and NPI" if aligned else "legal name"


def audit(db, src, fd, state, sha, directory_sha):
    # A second conflicting name anywhere in this disclosure is material, even
    # when its own terms failed the admission screen. Never join IDs across files.
    for name in ("rates", "rate_providers", "providers"):
        db.read_parquet(str(src / f"{name}.parquet")).create_view(name, replace=True)
    if fd is not None:
        db.read_parquet(str(fd)).create_view("facility", replace=True)
    result = db.execute(
        """
    with p as (
      select *,count(distinct npi) over (partition by provider_group_id) as members,
      count(distinct tin) over (partition by npi) as bills,
      count(distinct business_name) over (partition by npi) as labels from providers
    ), r as (
      select distinct npi,provider_group_id,tin,business_name,labels,
        'MS-DRG-'||right(billing_code,3) as code,negotiated_rate,expiration_date
      from p join rate_providers using(provider_group_id) join rates using(rate_group_id)
      where members=1 and bills=1 and regexp_full_match(tin,'[0-9]{9}') and
      billing_class='institutional' and setting='inpatient' and negotiation_arrangement='ffs'
      and negotiated_type='negotiated' and modifiers='' and service_codes=''
      and billing_code_type='MS-DRG' and regexp_full_match(billing_code,'0?[0-9]{3}')
      and try_cast(expiration_date as date)>=date '2026-12-25'
      and negotiated_rate between 1 and 250000
      and abs(negotiated_rate*100-round(negotiated_rate*100))<0.00001
    ), units as (
      select * from r qualify count(*) over (partition by npi,code)=1
    )
    select f.plan_id,f.county,f.npi,f.code,f.cents,f.basket_unit,f.tier,
      f.last_updated_on::varchar as observed, u.provider_group_id as group_id,
      u.business_name, u.labels,n.organization, h.ccn,u.expiration_date,u.tin
    from units u join facility f on u.npi=f.npi and u.code=f.code and round(u.negotiated_rate*100)=f.cents
    join registry n on n.state=f.state and n.npi=f.npi and n.postal=f.postal
    join hospitals h on h.npi=n.npi and h.postal=f.postal and h.state=f.state
      and h.county=f.county and h.city=n.city
    where f.state=? and f.sha=? and f.directory_sha=? and f.tier='NON-PREFERRED'
    and f.last_updated_on between date '2026-12-01' and date '2026-12-25'
    and n.kind='2' and (n.county is null or n.county=f.county)
    order by f.plan_id, f.county, f.npi, f.code""",
        [state, sha, directory_sha],
    )
    names = [col[0] for col in result.description]
    return [dict(zip(names, row)) for row in result.fetchall()]


def run(out):
    require(
        digest(INDEX)
        == "053f74cd0c8966975d67ba93fc7bca5e5bb4a44eeec010b0b59d11cfbbb587d8",
        "Index drift",
    )
    routes = exchange(json.loads(INDEX.read_bytes()))
    require(routes.keys() == STATE.keys(), "Missing state")
    checks = json.loads((CROSSWALK / "evidence.json").read_bytes())
    require(
        digest(REG) == checks["registry"]
        and digest(CROSSWALK / "matches.parquet") == checks["sha256"],
        "Geography drift",
    )
    dirs = json.loads((FD / "audit.json").read_bytes())
    summary = {}
    all_rows = []
    inputs = {
        str(p): digest(p)
        for p in (INDEX, METHODIST, FD / "audit.json", CROSSWALK / "evidence.json")
    }
    proof = WORK / "review/hospitals.csv"
    inputs[str(proof)] = digest(proof)
    require(
        inputs[str(proof)]
        == "1f060dad42ac62fbee5d5c0e6ae222fcce8f33c4d1c328a6ef6adaf8d56a10e2",
        "Street review drift",
    )
    hospitals = {}
    with proof.open() as f:
        for hospital in csv.DictReader(f):
            key = tuple(
                hospital[k] for k in ("plan_id", "county", "npi", "tier", "ccn")
            )
            require(key not in hospitals, "Duplicate address")
            hospitals[key] = hospital
    names = aliases({k[2] for k in hospitals}, inputs)
    methodist = METHODIST.read_text().splitlines()
    with (
        sqlite3.connect(
            (REPORT / "inventory.sqlite").as_uri() + "?mode=ro", uri=True
        ) as inv,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "450MB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        db.read_parquet(str(REG)).create_view("registry")
        db.read_parquet(str(CROSSWALK / "matches.parquet")).create_view("hospitals")
        for st, mapping in routes.items():
            (url,) = {v["url"] for v in mapping.values()}
            ((sha, path),) = inv.execute(
                "select distinct sha,path from source join asset using(sha) where url=?",
                [url],
            )
            require(digest(Path(path)) == sha, "Rate file drift")
            src = ADMIT / sha
            meta = json.loads((src / "audit.json").read_bytes())
            require(
                meta["digest"] == sha
                and meta["source"] == url
                and meta["state"] == st
                and meta["network"] == STATE[st] + " Provider Network",
                "Wrong route",
            )
            for name in (
                "providers.parquet",
                "rates.parquet",
                "rate_providers.parquet",
                "meta.json",
            ):
                require(digest(src / name) == meta["hashes"][name], "Admission drift")
            raw = json.loads((src / "meta.json").read_bytes())
            require(
                raw["last_updated_on"] == "2026-12-01"
                and raw["reporting_entity_name"].replace(" ", "-") == ENTITY,
                "Wrong month or issuer",
            )
            fd = FD / f"{st}.parquet"
            require(digest(fd) == dirs[st]["file"], "Facility file drift")
            inputs[str(src / "audit.json")] = digest(src / "audit.json")
            target = {
                tuple(r)
                for r in inv.execute(
                    """select distinct o.plan,o.county from offering o join routes r on o.plan=r.plan
                where o.state=? and r.url=? and o.services=0 and o.name='Individual Exchange Benefit Plan Network'""",
                    [st, url],
                )
                if r[0][:10] in mapping
            }
            rows = audit(db, src, fd, st, sha, dirs[st]["sha256"])
            desc = summary[st] = {
                "product_routes": mapping,
                "archive": path,
                "sha256": sha,
                "prior_directory": dirs[st],
                "target_plans": sorted({p for p, c in target}),
                "target_pairs": len(target),
                "joined": len(rows),
            }
            if not rows:
                continue
            path = WORK / f"JSON_PLANS_{st}.json"
            plans = represented(path)
            inputs[str(path)] = digest(path)
            desc["tier_url"] = (
                f"https://providermrf.uhc.com/api/stream/ui/ifp/plans/{path.name}"
            )
            statuses = Counter()
            observed = set()
            for row in rows:
                pid = row["plan_id"]
                if (pid, row["county"]) not in target or pid not in plans:
                    continue
                npi = row["npi"]
                site = hospitals.get((pid, row["county"], npi, row["tier"], row["ccn"]))
                if not site or row["observed"] not in site["directory_dates"].split():
                    statuses["unconfirmed street"] += 1
                    continue
                tag = row.pop("tin") + "-" + npi + "_"
                aligned = any(
                    line.startswith("mrf-url: https://bestcare.org/")
                    and "/" + tag in line
                    for line in methodist
                )
                status = billing(
                    row["business_name"],
                    row["organization"],
                    row.pop("labels"),
                    aligned,
                    names[npi],
                    site["facility_names"],
                )
                statuses[status] += 1
                key = (pid, row["county"], npi, row["code"])
                require(key not in observed, "Duplicate opportunity")
                observed.add(key)
                if status not in {
                    "official EIN and NPI",
                    "legal name",
                    "NPPES alternate name and exact directory",
                }:
                    continue
                row.update(
                    state=st,
                    product=pid[:10],
                    network=meta["network"],
                    identity=status,
                    alias_dates=" ".join(
                        sorted(
                            day
                            for name, day in names[npi]
                            if name.upper() == row["business_name"].upper()
                        )
                    ),
                    facility=site["facility_names"],
                    street=site["street"],
                    postal=site["postal"],
                    city=site["city"],
                    sha256=sha,
                    scope="product inference only",
                    plan_label=plans[pid],
                )
                all_rows.append(row)
            desc["identity"] = dict(statuses)
    require(all_rows, "No surviving admissions")
    out.mkdir(parents=True, exist_ok=False)
    with (out / "opportunities.csv").open("x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0]))
        w.writeheader()
        w.writerows(all_rows)
    result = {
        "reviewed": "2026-12-25",
        "index": TOC,
        "index_retrieved": "2026-12-19",
        "index_stamp": "2027-01-01",
        "rate_month": "2026-12-01",
        "methodist": METHODIST_URL,
        "states": summary,
        "inputs": inputs,
        "crosswalk": checks,
        "files": {"opportunities.csv": digest(out / "opportunities.csv")},
        "plans": len({r["plan_id"] for r in all_rows}),
        "pairs": len({(r["plan_id"], r["county"]) for r in all_rows}),
        "rows": len(all_rows),
        "basket": sum(r["basket_unit"] for r in all_rows),
        "limitation": "Product-level inference only. Require independent exact-address and plan continuity checks. Tier is a directory key only. December rates, no 2027 price or cost-sharing claim.",
    }
    (out / "manifest.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n"
    )
    print({k: result[k] for k in ("plans", "pairs", "rows", "basket")})


if __name__ == "__main__":
    run(Path("build/discovery-uhc-review-v2"))
