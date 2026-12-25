"""Private Ambetter billing leads in ten unpriced counties. No geography assigned."""

import argparse
import csv
import gzip
import hashlib
import json
import os
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path

import duckdb

from scripts.broad_roster import ROLES, wa
from scripts.discovery_centene_geography import (
    CONFIG,
    DEST,
    DIRECTORY,
    REG,
    REGISTRY_SHA,
    norm,
)
from scripts.discovery_centene_office import eligible
from scripts.discovery_centene_sites import ZIP_SHA, zipareas
from scripts.discovery_ga import EVIDENCE, TIC, TIC_SHA
from scripts.discovery_rates import digest, require
from scripts.wa_storage import ROOT

DIR = Path("build/discovery-centene-ga-ky")
PANELS = {
    "Premier": (
        "GA",
        "Exchange GA",
        26,
        ["13217", "13247", "13095", "13115", "13047"],
        "ambetter-ga-premier-qrp5rpgh",
        "922c5de31df3006b1472ae5b487cb8f44d1c22d086c6423bbff3abf92b5fa2ac",
    ),
    "Plus SELECT": (
        "GA",
        "Exchange Select Plus",
        3,
        ["13217", "13247"],
        "ambetter-ga-plus-d5oz7n9q",
        "c05d91a2bee6fee850951e96edac0077c0bd86169999121d60aa05a94802f3a6",
    ),
    "KYN001": (
        "KY",
        "Exchange KY",
        22,
        ["21019", "21235", "21021", "21035", "21073"],
        "ambetter-ky-review-a1y873f4",
        "b358d60cfeafa29334541261096c8887840b815c8c9da78de2190b81ecb63e27",
    ),
}
PINS = {
    "KY": "494182039067fd96e89c82d74b341cfb57e46015bdbc2c22205e97dee581e32e",
    "GA": "937570d94fe5d4bbaa868b2a26d7e5ae09f8956a61c3343cbbe9380e8d6f8292",
}
TITLE = "bc0482ceca12140b6b40b50762c96bad8658570455814b9b892b5968bd74f18b"
HELD = "70893GA0030076"


def save(path, data):
    text = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    body = gzip.compress(text, mtime=0)
    require(len(body) < 3500000, "Check larger output")
    with path.open("xb") as f:
        f.write(body)
    print(path, len(body), digest(path))


def index_names(index, st, url):
    names = Counter()
    for row in index["reporting_structure"]:
        if not row.get("in_network_files"):
            continue
        for p in row["reporting_plans"]:
            if not p["plan_id"].startswith({"GA": "70893GA", "KY": "72001KY"}[st]):
                continue
            require(
                p["plan_id_type"] == "hios"
                and p["plan_market_type"] == "individual"
                and [f["location"] for f in row["in_network_files"]] == [url],
                "Product route mismatch",
            )
            names[p["plan_id"], p["plan_name"]] += 1
    return names


def products(db):
    with zstd.open(ROOT / "archive/blobs/e8" / (TIC_SHA + ".json.zst"), "rb") as f:
        raw = f.read()
    require(hashlib.sha256(raw).hexdigest() == TIC_SHA, "Index changed")
    index = json.loads(raw)
    ga = Path("build/discovery-ga/typed.json")
    require(digest(ga) == TITLE, "GA title evidence changed")
    typed = json.loads(ga.read_bytes())["plans"]
    out = {}
    for panel, (st, label, size, regions, folder, pin) in PANELS.items():
        loc = DEST / folder
        require(digest(loc / "evidence.json") == pin, "Plan evidence drift")
        meta = json.loads((loc / "evidence.json").read_bytes())
        cat = loc / "catalog.parquet"
        require(
            digest(cat) == meta["files"][cat.name]
            and meta["index"] == TIC_SHA
            and meta["registry"] == REGISTRY_SHA,
            "Catalog drift",
        )
        matches = index_names(index, st, meta["url"])
        plans = {}
        for pid, name, network, prior, n in db.execute(
            """select plan_id,name,network,continuing,count(distinct county) from read_parquet(?)
        where county in (from unnest(?)) group by all order by 1""",
            [str(cat), regions],
        ).fetchall():
            require(
                pid not in plans and pid != HELD and n == len(regions),
                "Unexpected area",
            )
            if st == "GA":
                row = typed[pid]
                require(
                    network == meta["network"]
                    and meta["label"] == label
                    and row["network"] == panel
                    and set(regions) <= set(row["fips"]),
                    "GA label drift",
                )
                title = row["tic_name"]
            else:
                require(network == panel, "KY label drift")
                title = "Ambetter KY " + name
            require(matches[pid[:10], title] == 1, "Ambiguous product or title")
            plans[pid] = {"name": name, "title": title, "prior": prior}
        require(len(plans) == size, "Incomplete plans")
        out[panel] = {
            "plans": plans,
            "network": network,
            "label": label,
            "state": st,
            "target_counties": regions,
            "source": meta["source"],
            "sha256": meta["sha256"],
            "url": meta["url"],
            "catalog": str(cat),
            "proof": pin,
        }
    return out


def panel_sites(site, members, panel, zipmap):
    if site["state"] != panel["state"]:
        return []
    areas = sorted(set(panel["target_counties"]) & zipmap.get(site["postal"], set()))
    if not areas:
        return []
    wanted = set(panel["plans"])
    listed = members.get(site["plan_set"], set())
    if not wanted & listed:
        return []
    require(wanted <= listed, "Incomplete membership")
    return areas


def project(db):
    panels = products(db)
    proof = DIRECTORY / "evidence.json"
    require(digest(proof) == EVIDENCE, "Directory evidence changed")
    d = json.loads(proof.read_bytes())
    require(
        d["type"] == "INDIVIDUAL"
        and d["year"] == 2027
        and d["tier"] == "PREFERRED"
        and all(digest(DIRECTORY / k) == v for k, v in d["files"].items()),
        "Directory drift",
    )
    members = defaultdict(set)
    for key, pid in db.execute(
        "from read_parquet(?)", [str(DIRECTORY / "memberships.parquet")]
    ).fetchall():
        members[key].add(pid)
    z = zipareas()
    postal = sorted(
        k
        for k, v in z.items()
        if any(v.intersection(p["target_counties"]) for p in panels.values())
    )
    addrs = db.execute(
        """select distinct npi,state,postal,city,street,suite,as_of::varchar as_of,accepting,plan_set,shard from read_parquet(?)
      where state in ('GA','KY') and postal in (from unnest(?)) order by all""",
        [str(DIRECTORY / "addresses.parquet"), postal],
    )
    keys = [a[0] for a in addrs.description]
    sites = []
    for row in addrs.fetchall():
        site = dict(zip(keys, row))
        matches = {
            k: areas
            for k, p in panels.items()
            if (areas := panel_sites(site, members, p, z))
        }
        if not matches:
            continue
        require(site["as_of"] == "2026-12-11", "Site date drift")
        sites.append({**site, "targets": matches})
    require(digest(REG) == REGISTRY_SHA, "Registry drift")
    ids = sorted({s["npi"] for s in sites})
    tax = defaultdict(set)
    for npi, st, zipcode, city, county, code in db.execute(
        """select npi,state,postal,upper(trim(city)),county,tax from read_parquet(?) where kind='1' and state in ('GA','KY') and npi in (from unnest(?))""",
        [str(REG), ids],
    ).fetchall():
        tax[npi, st].add((zipcode, city, county, code))
    results = []
    for s in sites:
        rec = tax[s["npi"], s["state"]]
        if len(rec) != 1:
            continue
        postal, city, county, codes = next(iter(rec))
        if not codes:
            continue
        same = postal == s["postal"] and city == s["city"]
        if (
            same
            and county
            and not any(county in targets for targets in s["targets"].values())
        ):
            continue
        results.append(
            {
                **s,
                "registry_city_zip": same,
                "registry_county": county,
                "taxonomy": codes.split(),
            }
        )
    print(
        len(sites),
        len(results),
        Counter((s["state"], s["registry_city_zip"]) for s in results),
    )
    save(
        DIR / "addresses.json.gz",
        {
            "panels": panels,
            "sites": results,
            "index": TIC,
            "index_sha": TIC_SHA,
            "directory": EVIDENCE,
            "year": 2027,
            "tier": "PREFERRED",
            "scope": "INDIVIDUAL",
            "zip": ZIP_SHA,
            "registry": REGISTRY_SHA,
            "ga_titles": TITLE,
        },
    )


ADDRESSES = "fe0a4c1a4553b3b378db49454f1d0da7a7b4df2619fb498a755dcf9777de1d02"


def sources(meta, st):
    p = Path(meta["source"])
    require(digest(p / "evidence.json") == PINS[st], "Typed proof drift")
    evidence = json.loads((p / "evidence.json").read_bytes())
    require(
        evidence["inputs"]["digest"] == meta["sha256"]
        and all(digest(p / k) == v for k, v in evidence["hashes"].items()),
        "Typed inputs changed",
    )
    if st == "KY":
        require(evidence["inputs"]["network"] == "Exchange KY", "Wrong KY network")
    require(
        json.loads((p / "meta.json").read_bytes())["last_updated_on"] == "2026-12-02",
        "Drift in date",
    )
    return p


def provider_table(db, p, ids):
    # Retain every billing group. Only target clinicians need an NPI.
    db.execute(
        """create or replace temp table scoped as select distinct provider_group_id,
    replace(tin,'-','') bill,tin_type,trim(business_name) business,
    case when npi in (from unnest(?)) then npi end person from read_parquet(?)""",
        [ids, str(p / "providers.parquet")],
    )
    db.execute("""create or replace temp table bills as select bill,row_number() over(order by bill) as billing_key from
    (select distinct bill from scoped where person is not null)""")


def projected(db, p, groups):
    query = db.execute(
        """with raw as (select *,count(*) over(partition by rate_group_id) multiplicity from read_parquet(?))
    select distinct provider_group_id,raw.* from read_parquet(?) join raw using(rate_group_id)
    where billing_code_type='CPT' and billing_class='professional' and coalesce(modifiers,'')=''
    and (coalesce(service_codes,'')='' or list_contains(string_split(service_codes,','),'11'))
    order by all""",
        [str(p / "rates.parquet"), str(p / "rate_providers.parquet")],
    )
    fields = [v[0] for v in query.description]
    terms = defaultdict(list)
    for row in query.fetchall():
        t = dict(zip(fields, row))
        g = t["provider_group_id"]
        if groups is not None and g not in groups:
            continue
        code = t["billing_code"]
        if not code.isdecimal():
            continue
        rules = [r for r, m, ps in wa.rules("CPT", code) if not m and "11" in ps]
        if rules:
            terms[g].append(
                {
                    **t,
                    "roles": rules,
                    "labels": groups[g] if groups is not None else ["Exchange KY"],
                }
            )
    return terms


def unique_rows(db, terms):
    rows = db.execute(
        """select distinct provider_group_id,billing_key,tin_type,business,person,bill from scoped join bills using(bill)
    where provider_group_id in (from unnest(?)) order by all""",
        [list(terms)],
    ).fetchall()
    # A code with more than one applicable group for the same TIN or NPI is held,
    # even when amounts agree or a competing schedule uses multiple POS.
    by_bill = {}
    by_person = {}

    def observe(index, key, signature):
        if index.setdefault(key, signature) != signature:
            index[key] = None

    for g, b, kind, bn, npi, bill in rows:
        for t in terms[g]:
            code = t["billing_code"]
            sig = (g, b, kind, norm(bn), t["rate_group_id"])
            observe(by_bill, (b, code), sig)
            if npi:
                observe(by_person, (npi, code), sig)
    found = defaultdict(list)
    for g, b, kind, bn, npi, bill in rows:
        if not npi:
            continue
        for t in terms[g]:
            code = t["billing_code"]
            if not by_bill[b, code] or not by_person[npi, code]:
                continue
            if eligible(
                {**t, "business_name": bn, "tin": bill, "tin_type": kind}, "11"
            ):
                found[npi].append(
                    {**t, "business_name": bn, "billing_key": b, "tin_type": kind}
                )
    return found


def screen(db):
    stage = DIR / "addresses.json.gz"
    require(digest(stage) == ADDRESSES, "Address evidence changed")
    data = json.loads(gzip.decompress(stage.read_bytes()))
    targets = set()
    out = {}
    for st in ("KY", "GA"):
        panels = {k: m for k, m in data["panels"].items() if m["state"] == st}
        sites = [(i, a) for i, a in enumerate(data["sites"]) if a["state"] == st]
        require(
            len({(m["source"], m["sha256"]) for m in panels.values()}) == 1,
            "File scope",
        )
        p = sources(next(iter(panels.values())), st)
        provider_table(db, p, sorted({a["npi"] for _, a in sites}))
        for k, m in panels.items():
            groups = (
                None
                if st == "KY"
                else {
                    int(g): labels
                    for g, labels in json.loads(
                        (p / "groups.json").read_bytes()
                    ).items()
                    if m["label"] in labels
                }
            )
            people = unique_rows(db, projected(db, p, groups))
            links = []
            for i, a in sites:
                if k not in a["targets"]:
                    continue
                for t in people[a["npi"]]:
                    for role in t["roles"]:
                        if not any(c.startswith(ROLES[role]) for c in a["taxonomy"]):
                            continue
                        links.append({"site_index": i, "role": role, "term": t})
                        targets.add((a["npi"], st, a["postal"]))
            print(
                k,
                len(links),
                len({a["site_index"] for a in links}),
                Counter(a["role"] for a in links).most_common(6),
            )
            out[k] = links
    save(
        DIR / "terms.json.gz",
        {"addresses": ADDRESSES, "typed": PINS, "snapshot": "2026-12-02", "links": out},
    )
    path = DIR / "targets.csv"
    with path.open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(("npi", "state", "postal"))
        writer.writerows(sorted(targets))
    print(path, len(targets), digest(path))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", action="store_true")
    args = parser.parse_args()
    DIR.mkdir(exist_ok=True)
    with duckdb.connect(config=CONFIG) as db:
        if args.project:
            project(db)
        else:
            screen(db)
