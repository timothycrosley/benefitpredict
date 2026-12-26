"""Private retained SC standalone surgery site review. No direct or current price claims."""

import csv
import gzip
import json
import re
import tempfile
from compression import zstd
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts import wa_lookup as wa
from scripts.marketplace_hospital_counties import INPUTS, NPPES
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

REVIEW = ROOT / "reports/national-coordination/discovery/sc-tn-v1-0kp54qu_/audit.json"
PIN = "28b6f7dee45c4710cbffe1138566ecce691286c8797931d0d96c3527bb870ef6"
REGISTRY = REG / "registry.parquet"
DIRECTORY = (
    Path.home()
    / ".cache/benefitpredict/national-20261212/providers/30126e0090b30625a8c6.json"
)
TAX = "261QA1903X"
CODE = "49505"
SHA = "64dabae38e526d6bea8a5ee182f8a7476975302a5a92ad69bb0634b808b1766f"
BLOB = ROOT / "archive/blobs/64" / (SHA + ".gz")
INDEX = "be66e0c146577ce8ed643cdbc57e2b85100996bcfb033aaf1f74b0f965459826"


def read_review():
    require(hashfile(REVIEW) == PIN, "SC review pin")
    return json.loads(REVIEW.read_bytes())


def extract():
    review = read_review()
    require(
        hashfile(REGISTRY) == review["local_hashes"][str(REGISTRY)]
        and hashfile(NPPES) == INPUTS[NPPES],
        "NPPES drift",
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "210MB", "max_temp_directory_size": "0GB"}
    ) as d:
        wanted = {
            n.encode()
            for (n,) in d.execute(
                """select npi from read_parquet(?) where kind='2' and state='SC' and county is not null and list_contains(string_split(tax,' '),?)""",
                [str(REGISTRY), TAX],
            ).fetchall()
        }
    rows = {}
    with ZipFile(NPPES) as z, z.open("npidata_pfile_20050523-20261213.csv") as f:
        head = next(csv.reader([next(f).decode()]))
        require(
            head[28] == "Provider First Line Business Practice Location Address"
            and head[39] == "NPI Deactivation Date",
            "NPPES schema",
        )
        for line in f:
            key = line.split(b",", 1)[0].strip(b'"')
            if key not in wanted:
                continue
            wanted.remove(key)
            r = next(csv.reader([line.decode()]))
            if r[1] == "2" and not r[39] and r[31] == "SC":
                rows[r[0]] = {
                    "organization": r[4],
                    "street": r[28],
                    "suite": r[29],
                    "city": r[30],
                    "postal": r[32][:5],
                }
            if not wanted:
                break
    require(not wanted, "Missing NPI")
    with reservation(2000000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="sc-sites-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        path = folder / "streets.json"
        path.write_text(
            json.dumps(
                {
                    "source": INPUTS[NPPES],
                    "registry": review["local_hashes"][str(REGISTRY)],
                    "sites": rows,
                },
                sort_keys=True,
            )
        )
        print(folder, len(rows), hashfile(path))


PLAN = ROOT / "raw/parity20/plan-8336f2dfec612694"
SITES = {
    "1619672078": 3800002754,
    "1487400636": 3800003509,
    "1073505038": 3800002458,
}


def compatible(system, code, tax):
    return tax == TAX and any(
        r == "surgery"
        and not m
        and "24" in pos
        and tax.startswith((wa.web.WHO | wa.EXTRA)[r])
        for r, m, pos in wa.rules(system, code)
    )


def exact(a, row):
    return (
        a["state"] == "SC"
        and a["zip"] == row["postal"]
        and a["city"].upper() == row["city"]
        and " ".join((a["address"], a.get("address_2", ""))).upper().strip()
        == " ".join((row["street"], row["suite"])).strip()
    )


def legal(x):
    return re.sub("[^A-Z0-9]", "", x.upper())


def valid(p):
    return (
        p["setting"] == "outpatient"
        and p["negotiated_type"] == "negotiated"
        and p["billing_class"] == "institutional"
        and p["billing_code_modifier"] == []
        and p["service_code"] == ["24"]
        and p["expiration_date"] == "9999-12-31"
        and not p.get("additional_information")
        and p["negotiated_rate"] > 0
    )


CONGAREE = "d1f1687143801cb035448c3b86e7c6c940418b11761ceb33cb4cf069b26c4ddc"
NETWORKS = {
    "SCN001": (SHA, "BLUE ESSENTIALS", SITES),
    "SCN005": (CONGAREE, "CONGAREE BLUE (HIX)", {"1073505038": 3800000301}),
}


def schedule(review):
    sources = review["sources"]["SC"]
    require(
        hashfile(PLAN) == sources["plan_sha256"]
        and hashfile(DIRECTORY) == sources["directory_sha256"]
        and hashfile(BLOB) == SHA,
        "SC retained files",
    )
    pids = {
        p
        for p, v in review["plans"].items()
        if v["network"] == "SCN001"
        and v["tic_basis"] == "exact"
        and v["exchange"] in ("Both", "On the Exchange")
    }
    require(
        len(pids) == 14
        and pids
        == {
            x["plan_id"]
            for x in json.loads(PLAN.read_bytes())
            if x["network"] == [{"network_tier": "BLUEESSENTIALS-NETWORK"}]
            and x["years"] == [2027]
            and x["plan_id_type"] == "HIOS-PLAN-ID"
        },
        "SCN001 plans",
    )
    require(
        {p for p, v in review["plans"].items() if v["network"] == "SCN005"}
        == {
            x["plan_id"]
            for x in json.loads(PLAN.read_bytes())
            if x["network"] == [{"network_tier": "CONGAREE-NETWORK"}]
            and x["years"] == [2027]
            and x["plan_id_type"] == "HIOS-PLAN-ID"
        },
        "SCN005 plans",
    )
    pids.update(
        p
        for p, v in review["plans"].items()
        if v["network"] == "SCN005"
        and v["tic_basis"] == "exact"
        and v["exchange"] in ("Both", "On the Exchange")
    )
    require(len(pids) == 21, "SC direct plans")
    path = ROOT / "archive/blobs/be" / (INDEX + ".json.zst")
    import hashlib

    with zstd.open(path) as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == INDEX, "SC index")
    found = set()
    with zstd.open(path) as f:
        for g in ijson.items(f, "reporting_structure.item"):
            for p in g["reporting_plans"]:
                v = p["plan_id"]
                if v[:-2] in pids and v.endswith("01"):
                    net = review["plans"][v[:-2]]["network"]
                    sha, name, _ = NETWORKS[net]
                    files = [
                        x["location"]
                        for x in g["in_network_files"]
                        if x["description"] == "BCBS South Carolina - " + name
                    ]
                    require(
                        v not in found
                        and p["plan_market_type"] == "individual"
                        and p["plan_id_type"] == "HIOS"
                        and files == [review["panels"][net]["files"][sha]],
                        "SC exact standard scope",
                    )
                    found.add(v)
    require(found == {p + "01" for p in pids}, "Missing SC standard variant")
    return pids


def terms(network):
    sha, name, eligible = NETWORKS[network]
    blob = ROOT / "archive/blobs" / sha[:2] / (sha + ".gz")
    require(hashfile(blob) == sha, "SC disclosure hash")
    # This pinned, line-delimited snapshot places each full provider reference
    # and each full billing code object on its own line. Never retain descriptors.
    groups = {}
    amounts = {}
    with gzip.open(blob, "rb") as f:
        require(b'"last_updated_on":"2026-11-10"' in next(f), "SC date")
        for line in f:
            if b'"provider_group_id":' in line[:60] and any(
                str(k).encode() in line[:60] for k in eligible.values()
            ):
                obj = json.loads(line.strip().strip(b","))
                k = obj["provider_group_id"]
                require(
                    k not in groups and obj["network_name"] == [name],
                    "SC billing scope",
                )
                groups[k] = obj["provider_groups"]
            elif b'"billing_code":"49505"' in line:
                obj = json.loads(line.strip().strip(b","))
                for group in obj["negotiated_rates"]:
                    for k in set(group.get("provider_references", [])).intersection(
                        eligible.values()
                    ):
                        (p,) = group["negotiated_prices"]
                        cents = p["negotiated_rate"] * 100
                        require(
                            k not in amounts
                            and valid(p)
                            and abs(round(cents) - cents) < 1e-6
                            and obj["negotiation_arrangement"] == "ffs"
                            and obj["billing_code_type"] == "HCPCS"
                            and obj["billing_code"] == CODE
                            and obj["billing_code_type_version"] == "2026"
                            and compatible("HCPCS", CODE, TAX),
                            "SC institutional terms",
                        )
                        amounts[k] = round(cents)
    require(
        set(groups) == set(amounts) == set(eligible.values()),
        "SC billing reference missing",
    )
    return groups, amounts


FOLDER = ROOT / "reports/national-discovery/sc-sites-r5m_r8e3"
STREET_PIN = "45dd836395d0c2494249042d58265e83aaab93a2125050e3f442ca3d9706341c"
PRIOR = ROOT / "staging/broad-20261223/release/SC"
PRICES = "796fe737b3c6c044aa211ab296336b067515f2ba603cc092b9d6fed9002e841c"
BASKET = ROOT / "reports/basket-5nklk3w3/basket.parquet"


def memberships(items, sites, networks):
    for x in items:
        n = x["npi"]
        if (
            n not in sites
            or x["type"] != "FACILITY"
            or x.get("facility_type") != ["AMBULATORY SURGICAL CENTER"]
            or not "2025-12-25" <= x["last_updated_on"] <= "2026-12-12"
        ):
            continue
        if not any(exact(a, sites[n]) for a in x["addresses"]):
            continue
        preferred = {
            p["plan_id"]
            for p in x["plans"]
            if 2027 in p["years"]
            and p["plan_id_type"] == "HIOS-PLAN-ID"
            and p["network_tier"] == "PREFERRED"
        }
        for net, ids in networks.items():
            if ids and ids <= preferred:
                yield (net, n), (x["last_updated_on"], x["facility_name"])


def candidates(d, review, sites):
    q = d.execute
    for p in (BASKET, REGISTRY):
        require(hashfile(p) == review["local_hashes"][str(p)], "SC prior reference")
    d.read_parquet(str(BASKET)).create_view("basket")
    d.read_parquet(str(REGISTRY)).create_view("reg")
    q(
        "create temp table sites as from reg where kind='2' and state='SC' and county is not null and list_contains(string_split(tax,' '),'261QA1903X')"
    )
    for net, panel in review["panels"].items():
        if not net.startswith("SC"):
            continue
        for h in panel["files"]:
            for name in ("rates", "providers", "rate_providers"):
                path = ROOT / "normalized/national-20261220" / h / (name + ".parquet")
                require(
                    hashfile(path) == review["local_hashes"][str(path)],
                    "SC typed source",
                )
                d.read_parquet(str(path)).create_view(name, replace=True)
            rows = q("""select distinct r.billing_code_type,r.billing_code,n.npi,n.tax,n.organization,n.county,n.postal,n.city,
                      p.business_name,p.provider_group_id,r.negotiated_rate
               from rates r join rate_providers using(rate_group_id)
               join providers p using(provider_group_id) join sites n using(npi)
               semi join basket on r.billing_code=code
               where billing_class='institutional' and modifiers='' and service_codes='24'
               and negotiated_type='negotiated' and billing_code_type in ('CPT','HCPCS') and negotiated_rate between 0.2 and 10000000
               and abs(round(negotiated_rate*100)-negotiated_rate*100)<0.000001""").fetchall()
            for system, code, n, tax, org, c, postal, city, b, k, price in rows:
                role_match = any(
                    not mode
                    and "24" in pos
                    and any(
                        t.startswith((wa.web.WHO | wa.EXTRA)[role]) for t in tax.split()
                    )
                    for role, mode, pos in wa.rules(system, code)
                )
                if not role_match or n not in sites:
                    continue
                s = sites[n]
                require(
                    (s["postal"], s["city"], s["organization"]) == (postal, city, org),
                    "SC practice drift",
                )
                yield (net, n, code, k, h, c, b, org, round(price * 100), tax)


def screen():
    review = read_review()
    pids = schedule(review)
    path = FOLDER / "streets.json"
    require(hashfile(path) == STREET_PIN, "SC streets changed")
    sites = json.loads(path.read_bytes())["sites"]
    networks = {
        net: {p for p, r in review["plans"].items() if r["network"] == net}
        for net in review["panels"]
        if net.startswith("SC")
    }
    with DIRECTORY.open("rb") as f:
        members = dict(memberships(ijson.items(f, "item"), sites, networks))
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "310MB", "max_temp_directory_size": "0GB"}
    ) as d:
        rows = list(candidates(d, review, sites))
    return review, pids, sites, members, rows


def verify():
    from collections import Counter

    review, pids, sites, members, rows = screen()
    qualified = []
    held = Counter()
    prices = PRIOR / "prices.parquet"
    require(
        hashfile(prices) == PRICES
        and hashfile(PRIOR / "providers.parquet")
        == "f775b7ac164542895ae485328f08e43abda2d75f1e50a32cd863147476cd9170",
        "SC prior screens",
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "230MB", "max_temp_directory_size": "0GB"}
    ) as d:
        prior = d.execute(
            """select r.network,r.county,p.provider,p.city,r.sources[1],r.cents[1] from read_parquet(?) r join read_parquet(?) p using(county,provider_id)
          where r.code=? and basis='negotiated' and role='surgery' and modifier='' and scope='single network'
          and snapshot=date '2026-11-10' and len(sources)=1 and len(cents)=1""",
            [str(prices), str(PRIOR / "providers.parquet"), CODE],
        ).fetchall()
    observed = {k: terms(k) for k in NETWORKS}
    pairs = {(x["plan_id"], x["county"]) for x in review["offerings"]}
    for net, n, code, k, h, c, b, org, price, t in rows:
        if (net, n) not in members:
            held["missing current exact directory site or tier"] += 1
            continue
        day, name = members[net, n]
        if (
            net not in NETWORKS
            or NETWORKS[net][2].get(n) != k
            or code != CODE
            or t != TAX
        ):
            held["outside exact billing and role review"] += 1
            continue
        require(NETWORKS[net][0] == h, "SC source scope")
        groups, amounts = observed[net]
        (tin,) = [g["tin"] for g in groups[k] if g["npi"] == [int(n)]]
        suffix = n == "1073505038"
        require(
            tin["type"] == "ein"
            and re.fullmatch(r"\d{2}-?\d{7}", tin["value"])
            and len(set(tin["value"].replace("-", ""))) > 1
            and tin["value"].replace("-", "") not in ("123456789", "987654321")
            and tin["business_name"] == b
            and price == amounts[k]
            and name == b
            and (org == b + " LLC" if suffix else org == b),
            "SC billing identity",
        )
        key = review["panels"][net]["key"]
        site = sites[n]
        matches = [
            p
            for route, county, p, city, digest, cents in prior
            if (route, county, city, digest, cents) == (key, c, site["city"], h, price)
            and legal(p) == legal(b.removesuffix(" LLC"))
        ]
        require(len(matches) == 1, "SC prior price")
        for pid in sorted(pids):
            if review["plans"][pid]["network"] == net and (pid, c) in pairs:
                qualified.append(
                    {
                        "plan": pid,
                        "county": c,
                        "npi": n,
                        "network": net,
                        "code": CODE,
                        "billing_group": k,
                        "price_sha": h,
                        "cents": price,
                        "site": site,
                        "identity": "terminal LLC" if suffix else "exact",
                        "tier": "PREFERRED",
                        "directory_date": day,
                        "setting": "outpatient",
                        "pos": "24",
                        "billing_class": "institutional",
                        "role": "surgery",
                        "taxonomy": TAX,
                        "arrangement": "ffs",
                        "expiry": "9999-12-31",
                        "snapshot": "2026-11-10",
                    }
                )
    require(
        Counter(x["identity"] for x in qualified) == {"exact": 28, "terminal LLC": 21}
        and len({(x["plan"], x["county"], x["npi"]) for x in qualified}) == 49,
        "SC scope changed",
    )
    return {
        "private": True,
        "review_sha": PIN,
        "street_sha": STREET_PIN,
        "prior_sha": PRICES,
        "sources": review["sources"]["SC"],
        "rows": qualified,
        "held_provider_terms": held,
        "incremental_services": 0,
        "limits": "Prior basket site corroboration only. No 2027 rates, patient cost, or eligibility claims.",
    }


def run():
    result = verify()
    with reservation(2000000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="sc-evidence-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        out = folder / "review.json"
        out.write_text(json.dumps(result, sort_keys=True))
        print(folder, hashfile(out), len(result["rows"]), result["held_provider_terms"])
