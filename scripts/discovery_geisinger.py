"""Offline Geisinger filing, network and county consistency review."""

import hashlib
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts import wa_lookup as wa
from scripts.discovery_continuity import historical
from scripts.discovery_highmark import cell_cents, center
from scripts.discovery_rates import digest, require
from scripts.discovery_sc_tn import (
    BASE,
    BASKET,
    LOCAL,
    PINS,
    RAW,
    REGISTRY,
    SSD,
    array_table,
    csv_records,
)

SITE = Path("site/us/data")

HASH = "66fdfbcad9441441477ceb10817fa9ee29598c1b295fbdf2da661210b71e7694"
TOC = SSD / "archive/blobs/66" / (HASH + ".zip")
FILING = RAW / "sbc-42011257a6c31fc7"
GUIDE = RAW / "sbc-0480819a5338703f"
PUF = RAW / "pennsylvaniasbepuf2026.zip"
LOCAL_SHA = {
    FILING: "974a5d71d58cdc1d148db8b49100e5542b510941461d5da2df11376a317911ec",
    GUIDE: "95bdbaca69c916e885311350538b872d1320ae9c3bee6a6611e66d41ebfa5701",
    PUF: "427a126ed79003bf28eac6630c51aab187d78fec8b3b6d9e87ce3b001491e3ac",
    SITE
    / "PA.json": "e856c8ffa500eadf957eada35d5a3d9aa4ab16a95a2eb9858ec98bc9831406a6",
    BASE
    / "PA/plans.parquet": "3cc97aa7ba303af83c2cbcc2704ec3209a144db21f98f21b071cfb81c3c34ebc",
    BASE
    / "PA/prices.parquet": "c1c6ae21520194c78aa676ef2184975bf5550de922f062e6fe2ccf9939427507",
    TOC: HASH,
    **{
        p: PINS[p]
        for p in [
            REGISTRY,
            BASKET,
            LOCAL / "pricecheck19/sources.csv",
            LOCAL / "pricecheck19/rates.csv",
            LOCAL / "parity20/manifest.csv",
        ]
    },
}
PANEL = {"FINS3": "a84ad405d4490f3f08c9", "FINS4": "23d673e68f4fa74d7210"}
PREMIER = "GHP Premier Narrow Network"
AUX = "58203794a26dc0a7420c"


def pdf(path, page):
    return subprocess.check_output(
        [
            "pdftotext",
            "-q",
            "-layout",
            "-f",
            str(page),
            "-l",
            str(page),
            str(path),
            "-",
        ],
        text=True,
    )


def matrix(contracts):
    refs = {
        v[0].removesuffix(" County").lower(): k
        for k, v in json.loads((SITE / "PA.json").read_bytes()).items()
    }
    result = defaultdict(dict)
    xml = subprocess.check_output(
        ["pdftotext", "-q", "-bbox", "-f", "82", "-l", "85", str(FILING), "-"]
    )
    for page, pg in enumerate(ET.fromstring(xml).findall(".//{*}page"), 82):
        words = [
            (center(w, "x"), center(w, "y"), w.text) for w in pg.findall("{*}word")
        ]
        ids = [(y, v) for _, y, v in words if v in contracts]
        require({v for _, v in ids} == contracts.keys(), "Plan column")
        cutoff = min(ids)[0] - 0.2
        columns = sorted(
            (x, refs[v.lower()])
            for x, y, v in words
            if y < cutoff and v.lower() in refs
        )
        for x, y, v in words:
            if y < cutoff or x < columns[0][0] - 1 or not v.startswith("$"):
                continue
            _x0, c = min(columns, key=lambda t: abs(x - t[0]))
            yy, pid = min(ids, key=lambda t: abs(y - t[0]))
            cents = cell_cents(v, c)
            require(abs(y - yy) < 0.2 and cents and c not in result[pid], "Age 21 cell")
            result[pid][c] = {"age21_cents": cents, "page": page}
    return result


def scope():
    past, nets, old = historical(PUF, "PA", {"22444"})
    contracts = {}
    for line in pdf(FILING, 37).splitlines():
        m = re.search(
            r"Plan\s+\d+\s+(22444PA\d{7})\s+(POS|HMO)\s+(Geisinger Marketplace .+?)\s+[A-Z]\s+\1\s+.+?Approach \(1\)\s+(\S+)",
            line,
        )
        if not m:
            continue
        pid, mode, name, exchange = m.groups()
        require(pid not in contracts and exchange in {"On/Off", "Off"}, "Filing row")
        contracts[pid] = {
            "name": " ".join(name.split()),
            "type": mode,
            "exchange": exchange,
        }
    require(len(contracts) == 54 and len(past) == 46, "Filing or prior count")
    guide = " ".join(pdf(GUIDE, 7).split())
    require(
        "Premier network" in guide
        and "All-Access network" in guide
        and "narrow" in guide,
        "Network guide",
    )
    off = sorted(pid for pid, p in contracts.items() if p["exchange"] == "Off")
    require(
        len(off) == 4 and all("Off Exchange Only" in contracts[x]["name"] for x in off),
        "Exchange",
    )
    cells = matrix(contracts)
    plans = {}
    for pid, p in contracts.items():
        if pid in off:
            continue
        p["counties"] = cells[pid]
        if pid not in past:
            require(pid[-4:] in ("0216", "0217", "0218", "0219"), "New plan")
            p.update(family=None, scope="new_state_approved")
        else:
            oldp = past[pid]
            key = oldp["SERVICE AREA ID"]
            net = oldp["NETWORK ID"]
            family = "FINS3" if net == "PAN002" else "FINS4"
            require(
                oldp["PLAN TYPE"] == p["type"]
                and oldp["HIOS PRODUCT ID"] == pid[:10]
                and (("Premier" in p["name"]) == (net == "PAN002"))
                and (("All-Access" in p["name"]) == (net == "PAN001")),
                "Product change",
            )
            require(
                set(cells[pid])
                == {c for i, a, c in old if a == key and not old[i, a, c]},
                f"County change {pid}",
            )
            p.update(
                family=family,
                scope="continuity_only",
                prior_network=net,
                prior_network_name=nets["22444", net]["NETWORK NAME"],
                prior_area=key,
            )
        plans[pid] = p
    return plans, off


def file_index(blob, member, eligible):
    seen = set()
    identifiers = set()
    digest = hashlib.sha256()
    with blob.open(member) as raw:
        line = next(raw)
        digest.update(line)
        header = json.loads(line.rstrip() + b"]}")
        require(
            header["reporting_entity_name"] == "GHP_HMO"
            and header["last_updated_on"] == member[:10]
            and header["reporting_entity_type"] == "GHP - Health Insurance Company",
            "Issuer mismatch",
        )
        for line in raw:
            digest.update(line)
            if line.strip() in (b",", b"]}", b""):
                continue
            # Original array separators are broken. Only parse complete object lines.
            entry = json.loads(line)
            current = set()
            for r in entry["reporting_plans"]:
                if r.get("plan_id") not in eligible:
                    continue
                require(
                    r["plan_name"] == "GHP_Individual Exchange"
                    and r["plan_market_type"] == "individual"
                    and r["plan_id_type"] == "HIOS",
                    "Market",
                )
                current.add(r["plan_id"])
            (file,) = entry["in_network_files"]
            u = file["location"]
            require(
                u not in seen
                and u.startswith(
                    "https://mrf.thehealthplan.com/content/MRF/" + member[11:25]
                )
                and current == eligible,
                "Disclosure association",
            )
            seen.add(u)
            identifiers.update(current)
    require(identifiers == eligible, "No individual groups")
    return digest.hexdigest(), seen


def schedules(plans):
    sources = {
        r["source_without_query"]: r["sha256"]
        for r in csv_records("pricecheck19/sources.csv")
        if re.search(r"/FINS[34]_", r["source_without_query"])
    }
    headers = {
        r["sha256"]: r
        for r in csv_records("pricecheck19/rates.csv")
        if "mrf.thehealthplan.com" in r["source_hosts"]
    }
    result = {}
    with ZipFile(TOC) as z:
        for family, count in [("FINS3", 993), ("FINS4", 1633)]:
            eligible = {k for k, p in plans.items() if p["family"] == family}
            urls = {}
            members = {}
            for member in z.namelist():
                if family not in member or "GHP_HMO" not in member:
                    continue
                h, links = file_index(z, member, eligible)
                members[member] = {"sha256": h, "schedules": len(links)}
                for u in links:
                    urls[u] = sources[u]
            require(len(members) == 3 and len(urls) == count, "Schedule set")
            result[family] = {"members": members, "files": urls, "panel": PANEL[family]}
    return result, headers


def table_checks(db, plans, links):
    db.read_parquet(str(BASKET)).create_view("basket")
    for n in ("plans", "prices"):
        db.read_parquet(str(BASE / "PA" / (n + ".parquet"))).create_view(n)
    prior = {
        (p, c): key
        for p, c, key in db.execute(
            "select plan_id,county,network from plans where starts_with(plan_id,'22444PA') and year=2026"
        ).fetchall()
    }
    current = {
        (p, c): key
        for p, c, key in db.execute(
            "select plan_id,county,network from plans where starts_with(plan_id,'22444PA') and year=2027"
        ).fetchall()
    }
    eligible = {
        (pid, c) for pid, p in plans.items() if p["family"] for c in p["counties"]
    }
    require(
        set(prior) == eligible
        and len(eligible) == 458
        and len(current) == 502
        and set(current)
        == {(pid, c) for pid, p in plans.items() for c in p["counties"]},
        "Prior pairs",
    )
    for (pid, c), key in current.items():
        f = plans[pid]["family"]
        require(
            (f and not key and prior[pid, c] == PANEL[f]) or (not f and key == AUX),
            "Unexpected prior route",
        )
    for family, panel in links.items():
        key = panel["panel"]
        used = {
            h
            for (h,) in db.execute(
                "select distinct unnest(sources) from prices where network=?", [key]
            ).fetchall()
        }
        require(used and used <= set(panel["files"].values()), "Unmatched sources")
        panel["retained"] = sorted(used)
        if family == "FINS4":
            require(
                used
                == {
                    h
                    for (h,) in db.execute(
                        "select distinct unnest(sources) from prices where network=?",
                        [AUX],
                    ).fetchall()
                },
                "Name-only panel changed",
            )
        expected = (
            "single network" if family == "FINS3" else "provider scope unverified"
        )
        metrics = defaultdict(dict)
        for c, code, basis, n in db.execute(
            """select county,code,basis,count(distinct provider_id)
           from prices semi join basket using(code) where network=? and scope=? and modifier='' and len(cents)=1 and cents[1]>0 and basis in ('fee schedule','negotiated')
           group by all""",
            [key, expected],
        ).fetchall():
            metrics[c].setdefault(code, {})[basis] = n
        panel["prior_scope"] = expected
        panel["prior_basket"] = metrics


def inspect_groups(path):
    with zstd.open(path) as f:
        raw = f.read(160000)
    header, sep, _tail = raw.partition(b'"in_network"')
    if not sep:
        return None
    # Only a trailing comma before the final closing bracket may be removed.
    part = re.sub(rb",\s*\]\s*,\s*$", b"]", header)
    body = json.loads(part.rstrip().removesuffix(b",") + b"}")
    require(
        body["reporting_entity_name"] == "GHP_HMO"
        and body["last_updated_on"] == "2026-11-12",
        "Schedule identity",
    )
    result = {}
    for ref in body["provider_references"]:
        (label,) = ref["network_name"]
        (item,) = ref["provider_groups"]
        (npi,) = item["npi"]
        k = ref["provider_group_id"]
        require(k not in result, "Duplicate group")
        result[k] = (label, str(npi))
    return result


def provider_screen(db, panel, headers):
    roles = wa.web.WHO | wa.EXTRA
    rules = []
    for (code,) in db.execute("select code from basket").fetchall():
        for role, mode, places in wa.rules("CPT" if code.isdigit() else "HCPCS", code):
            if mode == "" and "11" in places:
                rules.append((code, role))
    array_table(db, "rules", "code practice", rules)
    array_table(
        db,
        "tax_rules",
        "practice prefix",
        [(role, t) for role, prefixes in roles.items() for t in prefixes],
    )
    db.execute(
        """create temp table specialties as with reg as (
         select npi,county,unnest(string_split(tax,' ')) taxonomy
         from read_parquet(?) where state='PA' and kind='1' and county is not null)
         select distinct npi,county,practice from reg join tax_rules on starts_with(taxonomy,prefix)""",
        [str(REGISTRY)],
    )
    sizes = Counter()
    tags = defaultdict(set)
    evidence = defaultdict(set)
    inputs = {}
    for url, h in sorted(panel["files"].items()):
        source = SSD / "normalized/national-20261220" / h
        if "FINS3_PS1_" not in url or not source.is_dir():
            continue
        sizes["retained_files"] += 1
        r = headers[h]
        require(
            r["checksum"] == "ok" and r["header_dates"] == "2026-11-12",
            "Previous check",
        )
        refs = inspect_groups(Path(r["path"]))
        if refs is None:
            sizes["header_too_large"] += 1
            continue
        for label, npi in refs.values():
            tags[npi].add(label)
        present = {
            (str(pid), npi) for pid, (label, npi) in refs.items() if label == PREMIER
        }
        if not present:
            continue
        sizes["label_files"] += 1
        sizes["label_groups"] += len(present)
        array_table(db, "narrow", "group_key npi", present)
        inputs[h] = {}
        for name in ("rates", "providers", "rate_providers"):
            f = source / (name + ".parquet")
            sizes["normalized_bytes"] += f.stat().st_size
            inputs[h][name] = digest(f)
            db.read_parquet(str(f)).create_view(name, replace=True)
        db.execute("""create or replace temp table eligible as
          select provider_group_id,npi,regexp_replace(tin,'[^0-9]','','g') as ein from providers
           join narrow using(npi) where cast(provider_group_id as varchar)=group_key
           and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}') and len(list_distinct(string_split(ein,'')))>1""")
        sizes["linked_groups"] += db.execute(
            "select count(distinct provider_group_id) from eligible semi join rate_providers using(provider_group_id)"
        ).fetchone()[0]
        for (
            c,
            code,
            role,
            ein,
            npi,
            basis,
            cents,
        ) in db.execute("""select distinct county,code,practice,ein,npi,negotiated_type,round(negotiated_rate*100)::bigint
           from rates join rules on billing_code=code join rate_providers using(rate_group_id)
           join eligible using(provider_group_id) join specialties using(npi,practice)
           where billing_class='professional' and service_codes='11' and modifiers='' and billing_code_type in ('CPT','HCPCS')
              and negotiated_type in ('negotiated','fee schedule') and negotiated_rate between 0.2 and 1000000
              and abs(round(negotiated_rate*100)-negotiated_rate*100)<0.000001""").fetchall():
            evidence[c, code, role, ein, basis].add((npi, cents, h))
    sizes["unique_npi_labels"] = sum(v == {PREMIER} for v in tags.values())
    sizes["multi_network_npi"] = sum(PREMIER in v and len(v) > 1 for v in tags.values())
    result = defaultdict(lambda: defaultdict(Counter))
    supporting = set()
    for (c, code, role, ein, basis), obs in evidence.items():
        if len({price for n, price, h in obs}) != 1:
            continue
        result[c][code]["linked"] += 1
        if all(tags[n] == {PREMIER} for n, _, _ in obs):
            supporting.update(h for _, _, h in obs)
            result[c][code]["exclusive"] += 1
            if basis == "negotiated":
                result[c][code]["negotiated"] += 1
    panel["review"] = {
        "counts": sizes,
        "source_hashes": inputs,
        "supporting": sorted(supporting),
        "screen": result,
    }


def assignments(plans, links):
    out = []
    for pid, p in plans.items():
        for c in p["counties"]:
            record = {"plan_id": pid, "county": c, "family": p["family"]}
            if p["family"]:
                panel = links[p["family"]]
                metrics = panel["prior_basket"].get(c, {})
                record.update(
                    retained_codes=len(metrics),
                    negotiated_codes=sum("negotiated" in m for m in metrics.values()),
                    three=sum(max(m.values()) >= 3 for m in metrics.values()),
                )
                if "review" in panel:
                    data = panel["review"]["screen"].get(c, {})
                    record.update(
                        linked=len(data),
                        exclusive=sum(bool(v.get("exclusive")) for v in data.values()),
                        strict_negotiated=sum(
                            bool(v.get("negotiated")) for v in data.values()
                        ),
                    )
            out.append(record)
    return out


def main():
    for path, h in LOCAL_SHA.items():
        require(digest(path) == h, f"Changed {path}")
    plans, excluded = scope()
    parts, audits = schedules(plans)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "126MB", "max_temp_directory_size": "0GB"}
    ) as db:
        table_checks(db, plans, parts)
        provider_screen(db, parts["FINS3"], audits)
    sources = {
        r["name"]: r["source"]
        for r in csv_records("parity20/manifest.csv")
        if r["name"] in {FILING.name, GUIDE.name, PUF.name}
    }
    sources["index"] = "https://mrf.thehealthplan.com/content/MRF/toc.zip"
    print(
        json.dumps(
            {
                "plans": plans,
                "excluded": excluded,
                "panels": parts,
                "offerings": assignments(plans, parts),
                "sources": sources,
                "local_hashes": {str(p): h for p, h in LOCAL_SHA.items()},
                "reviewed": "2026-12-25",
                "issuer": "22444",
                "state": "PA",
                "year": 2027,
                "new_verified_prices": 0,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
