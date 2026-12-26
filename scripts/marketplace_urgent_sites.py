"""Private, non-admitting urgent care evidence review for three Centene products."""

import gzip
import hashlib
import io
import json
import re
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

MANIFEST = (
    ROOT / "reports/national-coordination/discovery/centene-gaps-7nyodd77/manifest.json"
)
PIN = "8ea42644a5ca30f25e3bf0e125d72c38706261339843fc1f047920b28941680b"
CACHE = Path.home() / ".cache/benefitpredict/national-20261212/networks"
REGISTRY = ROOT / "staging/national-providers-20261220/registry.parquet"


def connection():
    return duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "530MB",
            "temp_directory": "",
            "max_temp_directory_size": "0GB",
        }
    )


def selected(stream, ids):
    require(stream.read(5) == b"[\n {\n", "Unexpected prefix")
    sep = b"\n },\n {\n"
    buf = b""
    index = 0
    while chunk := stream.read(2**20):
        parts = (buf + chunk).split(sep)
        buf = parts.pop()
        require(len(buf) < 4_000_000, "Oversized record")
        for part in parts:
            npi = re.search(rb'"npi": "(\d{10})"', part)
            if npi and npi[1].decode() in ids:
                yield index, json.loads(b"{" + part + b"}")
            index += 1
    tail = json.loads(b"[{" + buf)
    require(len(tail) == 1, "Unexpected tail")
    if tail[0].get("npi") in ids:
        yield index, tail[0]


def save(data, name):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    require(len(raw) < 30_000_000, "Large projection")
    with reservation(40_000_000) as root:
        path = (
            Path(
                tempfile.mkdtemp(
                    prefix=name + "-",
                    dir=data_directory(root / "reports/national-discovery"),
                )
            )
            / "evidence.json.gz"
        )
        path.write_bytes(gzip.compress(raw, mtime=0))
        print(path, hashfile(path), len(raw), flush=True)
    return path


def project():
    require(hashfile(MANIFEST) == PIN, "Manifest drift")
    files = json.loads(MANIFEST.read_bytes())["cached_sources"]
    require(
        len(files) == 64 and sum(v["bytes"] for v in files) == 385094967,
        "Unexpected roster",
    )
    with connection() as db:
        rows = db.execute(
            """select npi,state,county,postal,city,organization,tax from read_parquet(?) where ((state between 'FL' and 'GA') or state='TX') and kind='2' and contains(tax,'261QU0200X')""",
            [str(REGISTRY)],
        ).fetchall()
    sites = {
        npi: [st, county, postal, city, org, tax]
        for npi, st, county, postal, city, org, tax in rows
        if "261QU0200X" in tax.split()
    }
    require(len(sites) == 3697, "Registry drift")
    records = []
    for k, f in enumerate(files):
        name = f["url"].split("/")[-1] + ".gz"
        data = (CACHE / name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == f["sha256"], "Shard drift")
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            for i, item in selected(stream, sites):
                state = sites[item["npi"]][0]
                record = {
                    key: item.get(key)
                    for key in (
                        "npi",
                        "type",
                        "facility_name",
                        "facility_type",
                        "group_name",
                        "last_updated_on",
                        "accepting",
                    )
                }
                record["addresses"] = [
                    {
                        key: a.get(key)
                        for key in ("address", "address_2", "city", "state", "zip")
                    }
                    for a in item.get("addresses") or []
                ]
                record["tiers"] = sorted(
                    {
                        (p["plan_id"], p["network_tier"])
                        for p in item.get("plans") or []
                        if p["plan_id_type"] == "HIOS-PLAN-ID"
                        and p["plan_id"][5:7] == state
                        and 2027 in p["years"]
                    }
                )
                records.append([k, i, record])
            require(stream.tell() == f["expanded"], "Incomplete shard")
        if (k + 1) % 16 == 0:
            print("shards", k + 1, "records", len(records), flush=True)
    return save(
        {"registry": sites, "directories": records, "files": files, "manifest": PIN},
        "urgent-directory",
    )


DIR = ROOT / "reports/national-discovery/urgent-directory-uicfarww/evidence.json.gz"
DIR_SHA = "095495d8d25971af496868937480c63ba6813eda9c900bdaf258d5a15e146521"
PINS = {
    "ambetter-fl-icvysfd1": "7e222c28243c2b5a0c398c2c0d0366834a910849c27f7a9d8aee8969d81e5993",
    "ambetter-tx-sites-t0q34tk5": "d371979797d4ff31b571d7dde5d4a76a2a0e2ce1ea71221eb794e2376b376c82",
    "ambetter-ga-premier-qrp5rpgh": "922c5de31df3006b1472ae5b487cb8f44d1c22d086c6423bbff3abf92b5fa2ac",
}


def loaded(path, pin):
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == pin, "Projection drift")
    return json.loads(gzip.decompress(raw))


def rates(directory=DIR):
    roster = loaded(directory, DIR_SHA)
    reg = roster["registry"]
    result = {}
    with connection() as db:
        for folder, pin in PINS.items():
            f = ROOT / "reports/national-discovery" / folder
            require(hashfile(f / "evidence.json") == pin, "Panel drift")
            e = json.loads((f / "evidence.json").read_bytes())
            src = Path(e["source"])
            state = e["state"]
            require(
                src.name == e["sha256"]
                and hashfile(f / "catalog.parquet") == e["files"]["catalog.parquet"],
                "Product drift",
            )
            catalog = defaultdict(list)
            for p, c, n in db.execute(
                "select distinct plan_id,county,network from read_parquet(?) order by all",
                [str(f / "catalog.parquet")],
            ).fetchall():
                require(n == e["network"] and p[5:7] == state, "Product drift")
                catalog[c].append(p)
            groups = json.loads((src / "groups.json").read_bytes())
            for t in ("rates", "rate_providers", "providers"):
                db.read_parquet(str(src / f"{t}.parquet")).create_view(t)
            rows = db.execute("""select provider_group_id,rate_group_id,service_codes,negotiated_rate,expiration_date,setting
     from rates join rate_providers using(rate_group_id) where billing_code='S9083' and billing_code_type='HCPCS'
     and billing_class='professional' and negotiation_arrangement='ffs' and negotiated_type='negotiated'
     and modifiers='' and setting in ('outpatient','both') and (list_contains(string_split(service_codes,','),'20') or coalesce(service_codes,'') in ('','00','CSTM-00')) order by all""").fetchall()
            terms = defaultdict(list)
            for gid, rid, pos, amount, expiration, setting in rows:
                labels = groups[str(gid)]
                if "Exchange " + state in labels:
                    terms[gid].append([rid, pos, amount, expiration, setting, labels])
            require(
                len(terms) == {"FL": 31, "TX": 8, "GA": 19}[state], "Unexpected terms"
            )
            # Explicit group predicates allow parquet row-group pruning.
            pred = " or ".join(f"provider_group_id={int(gid)}" for gid in terms)
            members = db.execute(
                """select distinct npi,tin_type,replace(tin,'-',''),business_name,provider_group_id
    from providers where """
                + pred
                + " order by all"
            ).fetchall()
            matched = defaultdict(list)
            aliases = {}
            for npi, kind, tin, name, gid in members:
                if npi in reg and reg[npi][0] == state:
                    # Use a local surrogate. Never persist billing tax numbers.
                    key = aliases.setdefault((kind, tin), len(aliases) + 1)
                    matched[npi].append(
                        [
                            key,
                            kind == "ein"
                            and bool(re.fullmatch(r"[0-9]{9}", tin))
                            and tin != "000000000",
                            name,
                            gid,
                        ]
                    )
            result[state] = {
                "terms": terms,
                "members": matched,
                "catalog": catalog,
                "network": e["network"],
                "source": e["sha256"],
                "url": e["url"],
                "snapshot": e["inputs"][1],
                "panel": folder,
                "metadata_sha": pin,
                "registry_expected": e["registry"],
            }
            print(state, len(matched), flush=True)
    return save(result, "urgent-terms")


TERMS = ROOT / "reports/national-discovery/urgent-terms-ly50nbi_/evidence.json.gz"
TERMS_SHA = "a7edf46329536c8b6e908a8fa85c67311e277f8636e625a511dfd592667e067c"


def clean(value):
    return re.sub("[^A-Z0-9]", "", str(value or "").upper())


def review_one(npi, registry, panel, records):
    st, county, postal, city, org, tax = registry
    ids = set(panel["catalog"].get(county, []))
    members = panel["members"][npi]
    terms = [t for r in members for t in panel["terms"][str(r[3])]]
    if (
        not ids
        or len({r[0] for r in members}) != 1
        or not all(r[1] and clean(r[2]) == clean(org) and clean(org) for r in members)
    ):
        return None
    if (
        not any(t[1] == "20" and t[4] == "outpatient" for t in terms)
        or len({t[2] for t in terms}) != 1
        or not all(
            t[3] == "12/31/9999"
            and t[2] > 0
            and abs(t[2] * 100 - round(t[2] * 100)) < 1e-7
            for t in terms
        )
    ):
        return None
    require(
        "261QU0200X" in tax.split() and all("Exchange " + st in t[5] for t in terms),
        "Scope mismatch",
    )
    matches = []
    for k, i, r in records:
        if r["npi"] != npi or not "2025-12-25" <= r["last_updated_on"] <= "2026-12-25":
            continue
        preferred = {p for p, tier in r["tiers"] if tier == "PREFERRED"}
        conflict = {p for p, tier in r["tiers"] if tier != "PREFERRED"}
        if not ids <= preferred or ids & conflict:
            continue
        matches.append([k, i, r])
    status = "no complete preferred directory match"
    if matches:
        status = "group or ambiguous directory records"
        if len(matches) == len(records) == 1 and matches[0][2]["type"] == "FACILITY":
            item = matches[0][2]
            status = "unconfirmed facility alias"
            if clean(item["facility_name"]) == clean(org):
                status = "multiple addresses or location mismatch"
                if len(item["addresses"]) == 1:
                    site = item["addresses"][0]
                    if (
                        site["state"] == st
                        and clean(site["city"]) == clean(city)
                        and (site["zip"] or "")[:5] == postal
                        and clean(site["address"])
                    ):
                        status = (
                            "one facility with urgent care name"
                            if "URGENTCARE" in clean(org)
                            else "one facility with urgent taxonomy only"
                        )
    return {
        "state": st,
        "npi": npi,
        "registry": registry,
        "status": status,
        "plans": sorted(ids),
        "network": panel["network"],
        "cents": round(terms[0][2] * 100),
        "member_groups": [r[3] for r in members],
        "terms": terms,
        "directory": matches,
        "directory_rows": len(records),
        "credit": 0,
    }


def review(directory=DIR, terms=TERMS):
    roster = loaded(directory, DIR_SHA)
    panels = loaded(terms, TERMS_SHA)
    by_npi = defaultdict(list)
    for record in roster["directories"]:
        by_npi[record[2]["npi"]].append(record)
    cases = []
    for st, panel in panels.items():
        for npi in panel["members"]:
            require(roster["registry"][npi][0] == st, "State mismatch")
            item = review_one(npi, roster["registry"][npi], panel, by_npi[npi])
            if item:
                cases.append(item)
    counts = Counter(item["status"] for item in cases)
    units = {
        (p, item["registry"][1])
        for item in cases
        if item["status"].startswith("one facility")
        for p in item["plans"]
    }
    return {
        "summary": {
            "credit": 0,
            "sites": len(cases),
            "single_site_listing_leads": len(units),
            "statuses": dict(counts),
        },
        "code": "S9083",
        "terms_sha": TERMS_SHA,
        "directory_sha": DIR_SHA,
        "manifest_sha": PIN,
        "source_panels": {
            st: {k: v for k, v in p.items() if k not in ("members", "catalog", "terms")}
            for st, p in panels.items()
        },
        "cases": cases,
        "limitations": [
            "Historical professional negotiated outpatient terms only. Product inference, not direct plan prices.",
            "Directory facilities use generic categories. No explicit urgent care role corroborated. Registry city and ZIP only, independent street evidence missing.",
            "Raw conditions not rechecked. Disclosure labels span multiple products. A repeated group amount does not prove applicability.",
            "No price credit or patient estimates. Registry and normalized files read by projection, prior source digests not recomputed.",
        ],
    }


TARGETS = {"FL": "1902204399", "TX": "1366074361"}


def extract_terms(state, npi, digest):
    """Collect every S9083 reference for this NPI including other network labels.
    Retain no tax numbers or service descriptors in the audit.
    """
    from compression import zstd

    import ijson

    from scripts.marketplace_ambetter_ranges_tx import refs
    from scripts.marketplace_ga_alliant_oscar import Fingerprint

    aliases = {}
    memberships = defaultdict(list)
    all_groups = set()
    term_rows = []
    found = 0
    with zstd.open(ROOT / "archive/blobs" / digest[:2] / (digest + ".json.zst")) as f:
        stream = Fingerprint(f)
        events = ijson.parse(stream)
        for index, row in enumerate(
            ijson.items(refs(events), "provider_references.item")
        ):
            gid = row["provider_group_id"]
            require(gid not in all_groups, "Duplicate group")
            all_groups.add(gid)
            for j, group in enumerate(row["provider_groups"]):
                if int(npi) not in group["npi"] and npi not in group["npi"]:
                    continue
                tin = group["tin"]
                val = tin["value"].replace("-", "")
                key = aliases.setdefault((tin["type"], val), len(aliases) + 1)
                memberships[gid].append(
                    {
                        "index": index,
                        "group_index": j,
                        "billing_key": key,
                        "typed_ein": bool(
                            tin["type"] == "ein"
                            and re.fullmatch(r"[0-9]{9}", val)
                            and val != "000000000"
                        ),
                        "business": tin.get("business_name"),
                        "labels": row["network_name"],
                        "extra_fields": sorted(
                            (
                                set(row)
                                - {
                                    "provider_group_id",
                                    "provider_groups",
                                    "network_name",
                                }
                            )
                            | (set(group) - {"npi", "tin"})
                            | (set(tin) - {"type", "value", "business_name"})
                        ),
                    }
                )
        for i, item in enumerate(ijson.items(events, "in_network.item")):
            if item.get("billing_code") != "S9083":
                continue
            found += 1
            extra = sorted(
                set(item)
                - {
                    "billing_code",
                    "billing_code_type",
                    "billing_code_type_version",
                    "negotiated_rates",
                    "negotiation_arrangement",
                    "name",
                    "description",
                }
            )
            for j, rate in enumerate(item["negotiated_rates"]):
                gids = set(rate["provider_references"])
                require(gids <= all_groups, "Unknown provider group")
                for gid in sorted(memberships.keys() & gids):
                    term_rows.append(
                        {
                            "index": i,
                            "rate_index": j,
                            "group_id": gid,
                            "arrangement": item["negotiation_arrangement"],
                            "system": item["billing_code_type"],
                            "version": item.get("billing_code_type_version"),
                            "extra_fields": extra
                            + sorted(
                                set(rate) - {"negotiated_prices", "provider_references"}
                            ),
                            "prices": json.loads(
                                json.dumps(rate["negotiated_prices"], default=str)
                            ),
                        }
                    )
        require(
            stream.digest.hexdigest() == digest and term_rows,
            "Raw digest or membership drift",
        )
    return {
        "state": state,
        "npi": npi,
        "digest": digest,
        "code": "S9083",
        "source_items": found,
        "memberships": dict(memberships),
        "terms": term_rows,
    }


def raw_projection():
    panels = loaded(TERMS, TERMS_SHA)
    data = {}
    for state, npi in TARGETS.items():
        data[state] = extract_terms(state, npi, panels[state]["source"])
        print(
            state,
            len(data[state]["memberships"]),
            len(data[state]["terms"]),
            flush=True,
        )
    return save(data, "urgent-raw")


RAW = ROOT / "reports/national-discovery/urgent-raw-t6ton_xs/evidence.json.gz"
RAW_SHA = "d840e4269b5615dc154e6e4cdb965f6717ab0f7395ab3e966c3ffee0685e5048"
# Manual review 2026-12-25, no external records copied to the private dataset.
PUBLIC = {
    "TX": {
        "address": ["4321 N Mesa St", "Ste B", "El Paso", "TX", "79902"],
        "sources": {
            "https://pininospediatrics.com/": "Practice site gives exact street and suite, advertises pediatric urgent care.",
            "https://pininospediatrics.com/urgent-care/": "Pediatric care only substantiated. No age boundaries inferred.",
            "https://www.molinamarketplace.com/marketplace/tx/en-us/-/media/Molina/PublicWebsite/PDF/members/tx/en-us/Marketplace/TX-El-Paso-Standard-Marketplace_June-2023.pdf#page=32": "Historical indexed listing under urgent care, exact directory name and address. Identity only.",
        },
        "hold": "Pediatric service only. No adult scope. No license validation or confirmation of S9083 billing at this site.",
    },
    "FL": {
        "address": ["5112 N Habana Ave", None, "Tampa", "FL", "33614"],
        "sources": {
            "https://www.fhcp.com/documents/files/providers/map-pdfs/bcare_west.pdf#page=53": "Florida Blue historical urgent care designation, exact legal name, NPI and address. Identity only.",
            "https://search.sunbiz.org/Inquiry/corporationsearch/SearchResultDetail?aggregateId=flal-l13000140439-087136e3-cae7-4e17-b30b-0a8e441db16a&directionType=Initial&inquirytype=EntityName&listNameOrder=AVANTGARDETILEMARBLESTONE+P200000096160&searchNameOrder=AVANTGARDEURGENTCARE+L130001404390&searchTerm=AVANTGARDE+TILE+MARBLE+": "Indexed State corporate record L13000140439 for matching name and location shows inactive, dissolution notice 2018-01-04.",
        },
        "hold": "Both normalized billing EINs match inactive Sunbiz record L13000140439. No current operation, licensed status or successor assumed.",
    },
}


def check_scope(case, raw):
    from decimal import Decimal

    state = case["state"]
    npi = case["npi"]
    require(
        raw["state"] == state
        and raw["npi"] == npi == TARGETS[state]
        and raw["code"] == "S9083"
        and raw["source_items"] == 1,
        "Raw identity drift",
    )
    require(
        case["status"] == "one facility with urgent care name"
        and len(case["directory"]) == 1,
        "Directory mismatch",
    )
    record = case["directory"][0][2]
    (address,) = record["addresses"]
    require(
        [clean(address[k]) for k in ("address", "address_2", "city", "state", "zip")]
        == [clean(x) for x in PUBLIC[state]["address"]],
        "Street or unit mismatch",
    )
    require(
        all(
            {tier for pid, tier in record["tiers"] if pid == p} == {"PREFERRED"}
            for p in case["plans"]
        ),
        "Ambiguous tier",
    )
    members = raw["memberships"]
    require(
        {m["billing_key"] for group in members.values() for m in group} == {1}
        and all(
            m["typed_ein"]
            and not m["extra_fields"]
            and clean(m["business"]) == clean(case["registry"][4])
            for group in members.values()
            for m in group
        ),
        "Billing ambiguity",
    )
    require(
        sorted(t["group_id"] for t in raw["terms"]) == sorted(case["member_groups"]),
        "Other matching groups",
    )
    for t in raw["terms"]:
        require(
            t["system"] == "HCPCS"
            and t["arrangement"] == "ffs"
            and not t["extra_fields"]
            and len(t["prices"]) == 1,
            "Complex term",
        )
        p = t["prices"][0].copy()
        cents = Decimal(p.pop("negotiated_rate")) * 100
        require(
            cents == case["cents"]
            and p
            == {
                "billing_class": "professional",
                "expiration_date": "12/31/9999",
                "negotiated_type": "negotiated",
                "service_code": ["20"],
                "setting": "outpatient",
            },
            "Conflicting price or setting",
        )
        require(
            all(
                "Exchange " + state in m["labels"] for m in members[str(t["group_id"])]
            ),
            "Unverified network",
        )
    return {
        "case": case,
        "raw": raw,
        "organization_review": PUBLIC[state],
        "coverage_credit": 0,
    }


def proof():
    data = review()
    raw = loaded(RAW, RAW_SHA)
    pairs = {}
    for state, npi in TARGETS.items():
        (case,) = [c for c in data["cases"] if c["npi"] == npi and c["state"] == state]
        require(
            raw[state]["digest"] == data["source_panels"][state]["source"],
            "Digest mismatch",
        )
        pairs[state] = check_scope(case, raw[state])
    return {
        "cases": pairs,
        "directory_sha": DIR_SHA,
        "terms_sha": TERMS_SHA,
        "raw_projection_sha": RAW_SHA,
        "manual_review_date": "2026-12-25",
        "credit": 0,
        "scope": "Historical rates only. Multiple product labels. PREFERRED is directory evidence only. Accepting status, exact pricing tier, licensure and patient eligibility unconfirmed. Public pages checked manually, no external documents downloaded.",
    }


if __name__ == "__main__":
    result = proof()
    save(result, "urgent-proof")
