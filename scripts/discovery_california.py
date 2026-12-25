"""2027 California exchange evidence and retained schedule controls, offline only."""

import hashlib
import json
import re
import struct
import zlib
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts.discovery_cdphp import ARCHIVE, MEMBERS, SITE
from scripts.discovery_continuity import historical, unique
from scripts.discovery_ky import rows
from scripts.discovery_rates import digest, require
from scripts.discovery_sc_tn import BASE, BASKET, LOCAL, PINS, RAW, SSD, csv_records

ROOT = Path("build/discovery-ca")
PAST = RAW / "californiasbpuf2026.zip"
PANELS = {
    "6f6e4d1345215b1d3afc": (
        "804",
        "6df84b973bab34c572322d9c6152fc57ca606ec5f66d05b61921b7f5373c80a5",
    ),
    "9dd5a8c91ce6b3c19d74": (
        "806",
        "fd14d0236a478d9d75d8a79925f160ff1b1bb6e3464d2a086e804f0b2e6cd4b0",
    ),
    "dbc2a0b27729d410ad24": (
        "805",
        "1df90f9e01c2ee21289cddf62ae1b978aef98392d2f7060df68bb1a20e65a27c",
    ),
}


def screen(db):
    # One sorted code at a time, so individual fees never leave memory.
    codes = [
        code
        for (code,) in db.execute(
            "select code from basket where regexp_full_match(code, '[0-9A-CE-Z][0-9]{4}')"
        ).fetchall()
    ]
    require(all(re.fullmatch("[A-Z0-9]+", code) for code in codes), "Basket")
    quoted = ",".join("'" + v + "'" for v in codes)
    panels = ",".join("'" + v + "'" for v in PANELS)
    query = db.execute(f"""select code,network,county,provider_id,role,basis,cents,scope,len(sources),sources[1]
        from prices where network in ({panels}) and modifier='' and code in ({quoted})""")
    result = defaultdict(dict)
    raw = Counter()
    by_key = {}
    last = None
    seen = set()

    def summarize(code, by_key):
        require(code not in seen, "Unsorted codes")
        seen.add(code)
        local = defaultdict(lambda: defaultdict(set))
        for (county, provider, role, basis, amount), mask in by_key.items():
            if mask == 7:
                local[county][basis, role].add(provider)
        for county, buckets in local.items():
            result[county][code] = {
                basis: max(len(v) for (b, r), v in buckets.items() if b == basis)
                for basis in {b for b, _ in buckets}
            }

    bit = {net: 1 << idx for idx, net in enumerate(PANELS)}
    while batch := query.fetchmany(1000):
        for (
            code,
            network,
            c,
            provider,
            role,
            basis,
            amounts,
            scope,
            parts,
            sha,
        ) in batch:
            require(
                parts == 1 and sha == PANELS[network][1] and scope == "single network",
                "Unexpected source",
            )
            raw[network] += 1
            if code != last:
                if last:
                    summarize(last, by_key)
                by_key = {}
                last = code
            if len(amounts) != 1 or amounts[0] <= 0:
                continue
            key = (c, provider, role, basis, amounts[0])
            by_key[key] = by_key.get(key, 0) | bit[network]
    if last:
        summarize(last, by_key)
    return raw, result


SOURCES = {
    "western": {
        "url": "https://www.westernhealth.com/mywha/price-transparency/",
        "sha256": "8c2623ea02a8d996236d3d00871b4895430b6eb2b05e7e14920631744870865d",
    },
    "iehp": {
        "url": "https://www.iehp.org/en/legal-and-privacy/transparency-in-coverage",
        "sha256": "bb62b12725cc275ac03f5ac442e787cf615b86d258453f3980d4e4154c223989",
    },
    "sharp": {
        "url": "https://www.sharphealthplan.com/find-your-portal/api-access-for-developers",
        "sha256": "757e711cedbcc355f8ee55e1f8975c3730a15652ac54d104714313bd251b0e6f",
    },
    "trio": {
        "url": "https://www.blueshieldca.com/en/home/shop-plans/trio-hmo-network",
        "sha256": "ad45532a22686a8a96b1043332b6b3277e672bf5782d3fd4fa10c82033159f4f",
    },
    "sharpidx": {
        "url": "https://www.sharphealthplan.com/docs/default-source/price-transparency/2026-12-tableofcontents.zip",
        "sha256": "64b2fa0e0ce4191a0ca679a862a4d15eb595d5027d5cb4fbeca510ea61412745",
    },
    "ieidx": {
        "url": "https://b2.iehp.org/cost-estimate-mrf/in-network/Index.json",
        "sha256": "78346f64206b032eb293f22d3fb8df08878a777d89ce95fcc52f93ad365148f4",
    },
}
FFS = "https://docs.sharphealthplan.com/shp-documents/doc/2026-12-IN_NETWORK_FFS.zip"
WHA = "8069e08cacab936cea803e619fb5bfbfb11661affbd13d8585761615e476fc13"
RATES = "e8388f09144c777ff0bf969f3fa38c472bbf1c59944c467aaa0c9cc06e7f65c1"
TARGETS = {"93689", "51396", "92499", "70285"}


def reference():
    hashes = {}
    with (
        ZipFile(ARCHIVE) as root,
        root.open("2026-10-20-RBIS.zip") as stream,
        ZipFile(stream) as rb,
    ):
        plans = unique(
            (
                r
                for r in rows(rb, "INSURANCE_PLAN", hashes)
                if r["HIOS Plan ID"][:5] in TARGETS
                and r["Market Coverage"] == "Individual"
                and r["Dental Only Plan"] == "No"
            ),
            lambda p: p["HIOS Plan ID"],
        )
        areas = defaultdict(set)
        names = {
            v[0].removesuffix(" County").upper(): k
            for k, v in json.loads((SITE / "CA.json").read_bytes()).items()
        }
        for r in rows(rb, "ISSUER_SERVICE_AREA", hashes):
            if (
                r["HIOS Issuer ID"] in TARGETS
                and r["Market"] == "Individual"
                and r["County Name"] in names
            ):
                areas[r["HIOS Issuer ID"], r["Service Area ID"]].add(
                    names[r["County Name"]]
                )
    require(hashes == MEMBERS, "CMS members")
    return plans, areas


def footprints():
    labels = {}
    hashes = {}
    for f in sorted((SITE / "CA27").glob("06*.json")):
        hashes[f.name] = digest(f)
        obj = json.loads(f.read_bytes())
        require(obj["year"] == 2027, "Catalog year")
        for row in obj["plans"]:
            pid = row["id"]
            if pid[:5] not in TARGETS or (
                pid.startswith("70285") and "Trio" not in row["name"]
            ):
                continue
            p = labels.setdefault(pid, {"name": row["name"], "counties": {}})
            require(
                row["name"] == p["name"]
                and f.stem not in p["counties"]
                and row["zips"]
                and all(re.fullmatch(r"\d{5}", s) for s in row["zips"]),
                "Listing",
            )
            p["counties"][f.stem] = sorted(row["zips"])
    return labels, hashes


def compare_catalog():
    plans, hashes = footprints()
    cms, areas = reference()
    past, networks, _ = historical(PAST, "CA", TARGETS)
    by_area = defaultdict(dict)
    for pid, p in plans.items():
        if pid in past:
            p["prior_network"] = past[pid]["NETWORK ID"]
            p["prior_network_name"] = networks[pid[:5], p["prior_network"]][
                "NETWORK NAME"
            ]
        if pid.startswith("70285CA775"):
            require(pid not in past, "Expected new product")
        if pid == "70285CA7750021":
            require(
                pid not in cms
                and set(p["counties"]) == {"06057"}
                and cms["70285CA7750001"]["Service Area ID"] == "CAS011",
                "Reconcile Nevada",
            )
            p.update(status="Nevada ID conflict", cms_alternative="70285CA7750001")
            continue
        if pid not in cms:
            require(pid.startswith("92499"), "Missing plan")
            p["status"] = "not in preliminary"
            continue
        r = cms[pid]
        p.update(
            cms_exchange=r[r"QHP\Non QHP"],
            cms_validation=r["Life Cycle Status Name"],
            cms_effective=r["Plan Effective Date"],
            cms_area=r["Service Area ID"],
            cms_network=r["Network ID"],
        )
        if pid.startswith(("51396", "92499")):
            p["status"] = "outside 2027 exchange reference"
            continue
        require(
            p["cms_validation"] == "Published"
            and r["Plan Published Indicator"] == "Yes"
            and p["cms_effective"] == "2027-01-01"
            and r["Plan Expiration Date"] == "2027-12-31"
            and p["cms_exchange"] == "Both"
            and p["name"] == r["Plan Marketing Name"]
            and r["Plan Type"] == "HMO",
            "CMS scope",
        )
        scope = areas[pid[:5], p["cms_area"]]
        if pid.startswith("93689"):
            require(
                p["cms_network"] == p["prior_network"] == "CAN001"
                and p["counties"].keys() <= scope,
                "WHA geography",
            )
            p["status"] = "capitation held"
            continue
        require(
            p["cms_network"] == "CAN011" and p["counties"].keys() == scope,
            "Trio geography",
        )
        by_area[p["cms_area"]][pid[7:10]] = pid
        if not pid.startswith("70285CA775"):
            require(
                p["prior_network"] == p["cms_network"]
                and past[pid]["SERVICE AREA ID"] == p["cms_area"],
                "Peer product drift",
            )
            p["status"] = "prior Trio peer"
    for area, ids in by_area.items():
        if area == "CAS011":
            continue
        require(set(ids) == {"775", "804", "805", "806"}, "Trio area incomplete")
        bronze = plans[ids["775"]]
        peers = [ids[prod] for prod in ["804", "805", "806"]]
        require(
            all(plans[x]["counties"] == bronze["counties"] for x in peers),
            "ZIP conflict",
        )
        bronze.update(status="peer only", peers=peers)
    return plans, hashes


def western(plans):
    def archived(h):
        return zstd.open(SSD / "archive/blobs" / h[:2] / (h + ".json.zst"))

    with archived(WHA) as fp:
        raw = fp.read()
        require(hashlib.sha256(raw).hexdigest() == WHA, "Index hash")
    toc = json.loads(raw)
    (group,) = [g for g in toc["reporting_structure"] if "in_network_files" in g]
    (target,) = group["in_network_files"]
    labels = {
        (p["plan_id"], p["plan_name"])
        for p in group["reporting_plans"]
        if p["plan_market_type"] == "individual" and p["plan_id_type"] == "hios"
    }
    for pid, p in plans.items():
        if pid.startswith("93689"):
            p["index_name_match"] = (pid[:10], "WHA " + p["name"].upper()) in labels
            require(
                p["index_name_match"] == (pid != "93689CA0160001"), "WHA plan label"
            )
    (asset,) = [
        r["source_without_query"]
        for r in csv_records("pricecheck19/sources.csv")
        if r["sha256"] == RATES and r["source_without_query"].startswith("https:")
    ]
    require(target["location"] == asset, "WHA source")
    with archived(RATES) as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == RATES, "Schedule hash")
    classes = Counter()
    total = 0
    with archived(RATES) as f:
        for row in ijson.items(f, "in_network.item"):
            require(
                row["negotiation_arrangement"] == "capitation", "Review WHA contract"
            )
            total += 1
            for g in row["negotiated_rates"]:
                for active in g["negotiated_prices"]:
                    require(
                        active["negotiated_type"] == "negotiated", "Review WHA basis"
                    )
                    classes[active["billing_class"]] += 1
    return {
        "index": "https://www.westernhealth.com/sites/wha/assets/File/2026-11-10_WHA_index.json",
        "index_sha256": WHA,
        "rate_file": asset,
        "sha256": RATES,
        "arrangement": "capitation",
        "items": total,
        "prices_by_class": classes,
    }


def inspect_part(segment, start, member):
    at = member.header_offset + 57037999 - 128000 - start
    require(
        at >= 0 and segment[at : at + 4] == b"PK\x03\x04" and member.compress_type == 8,
        "ZIP header",
    )
    size, extra = struct.unpack_from("<HH", segment, at + 26)
    require(
        segment[at + 30 : at + 30 + size].decode() == member.filename, "Member identity"
    )
    begin = at + 30 + size + extra
    contents = zlib.decompress(segment[begin : begin + member.compress_size], -15)
    require(
        len(contents) == member.file_size and zlib.crc32(contents) == member.CRC,
        "Invalid ZIP sample",
    )
    body = json.loads(contents)
    require(
        body["reporting_entity_name"] == "Sharp Health Plan"
        and body["last_updated_on"] == "2026-12-06",
        "Entity",
    )
    terms = Counter()
    for r in body["in_network"]:
        require(r["negotiation_arrangement"] == "ffs", "Arrangement")
        for g in r["negotiated_rates"]:
            for p in g["negotiated_prices"]:
                terms[p["expiration_date"]] += 1
    return {
        "name": member.filename,
        "sha256": hashlib.sha256(contents).hexdigest(),
        "expires": terms,
        "items": len(body["in_network"]),
    }


def sharp():
    tail = ROOT / "central.bin"
    prefix = ROOT / "first-two.bin"
    require(
        digest(tail)
        == "983d453ad50a1003ab1e5c1b423593f1a49173be40f89906781c2c51f1190937"
        and digest(prefix)
        == "1152f9b574b60b59b2dc6c101e3cd6deac8ec01618d9bd5c457ac5b0377cebf1"
        and FFS in (ROOT / "sharp").read_text(),
        "Range evidence",
    )
    with ZipFile(ROOT / "sharpidx") as z:
        (member,) = [k for k in z.namelist() if k.endswith("TableOfContents.json")]
        info = json.loads(z.read(member))
    require(info["last_updated_on"] == "2026-12-06", "Index")
    individual = [
        f["location"]
        for g in info["reporting_structure"]
        for f in g["in_network_files"]
        if "92499CA002" in f["location"]
    ]
    require(
        len(individual) == 27 and all("IN_NETWORK_CAP" in u for u in individual),
        "Review Sharp links",
    )
    table = defaultdict(dict)
    with ZipFile(tail) as z:
        for r in z.infolist():
            if r.is_dir():
                continue
            n, number = re.search(
                r"SharpHealth_(.+)_(\d+)_In_Network_FFS.json", r.filename
            ).groups()
            require(int(number) not in table[n], "Duplicate ZIP part")
            table[n][int(number)] = r
        require(
            len(table) == 17
            and all(set(d) == set(range(1, 26)) for d in table.values()),
            "ZIP coverage",
        )
        sets = {}
        for label, parts in table.items():
            if not label.startswith("Ind_"):
                continue
            sets[label] = [
                {
                    "offset": r.header_offset + 57037999 - 128000,
                    "compressed": r.compress_size,
                    "length": r.file_size,
                    "crc": r.CRC,
                }
                for k, r in sorted(parts.items())
            ]
        samples = [
            inspect_part(prefix.read_bytes(), 85, table["Ind_Platinum_Premier"][k])
            for k in (1, 2)
        ]
    return {
        "ffs": FFS,
        "snapshot": "2026-12-06",
        "total_size": 57037999,
        "cap_links": len(individual),
        "parts": sets,
        "samples": samples,
        "ranges": {"56909999-57037998": digest(tail), "85-242927": digest(prefix)},
    }


def iehp():
    info = json.loads((ROOT / "ieidx").read_bytes())
    (group,) = info["reporting_structure"]
    require(
        all(
            p["plan_market_type"] == "group" and p["plan_id_type"] == "EIN"
            for p in group["reporting_plans"]
        ),
        "IEHP scope",
    )
    (file,) = group["in_network_files"]
    require("2024-11-07" in file["location"], "Revisit IEHP")
    return {
        "plans": len(group["reporting_plans"]),
        "market": "group",
        "historical_file": file["location"],
    }


def trio(db, plans):
    db.read_parquet(str(BASE / "CA/plans.parquet")).create_view("listings")
    actual = {
        (pid, c): net
        for pid, c, net in db.execute("""select plan_id,county,network from listings where year=2027 and
            (starts_with(plan_id,'70285CA8') or starts_with(plan_id,'70285CA775'))""").fetchall()
    }
    expected = {
        (pid, c)
        for pid, p in plans.items()
        if pid.startswith("70285")
        for c in p["counties"]
    }
    require(set(actual) == expected and len(expected) == 116, "Trio shell")
    sources = {}
    checks = {
        r["sha256"]: r
        for r in csv_records("pricecheck19/rates.csv")
        if r["states"] == "CA"
    }
    found = {
        r["sha256"]: r["source_without_query"]
        for r in csv_records("pricecheck19/sources.csv")
    }
    for net, (product, h) in PANELS.items():
        for (pid, c), panel in actual.items():
            if panel == net:
                label = plans[pid]["name"].replace(" ", "-")
                require(product == pid[7:10] and label in found[h], "Trio product")
        require(
            checks[h]["header_dates"] == "2026-12-01" and checks[h]["checksum"] == "ok",
            "Prior schedule",
        )
        sources[net] = {
            "product": "70285CA" + product,
            "sha256": h,
            "url": found[h],
            "updated": "2026-12-01",
        }
    db.read_parquet(str(BASE / "CA/prices.parquet")).create_view("prices")
    db.read_parquet(str(BASKET)).create_view("basket")
    raw, counts = screen(db)
    results = []
    for pid, p in plans.items():
        if p["status"] != "peer only":
            continue
        for c, postals in p["counties"].items():
            require(
                not actual[pid, c] and all(actual[k, c] in PANELS for k in p["peers"]),
                "Prior route",
            )
            values = counts.get(c, {})
            results.append(
                {
                    "plan_id": pid,
                    "county": c,
                    "zip_count": len(postals),
                    "same_code": len(values),
                    "negotiated": sum("negotiated" in v for v in values.values()),
                    "three": sum(v.get("negotiated", 0) >= 3 for v in values.values()),
                }
            )
    return {"peers": sources, "checked_rows": raw, "same_code": counts, "held": results}


def main():
    for k, v in SOURCES.items():
        require(digest(ROOT / k) == v["sha256"], "Source changed")
    pins = {
        PAST: "8a6d606a6da66b6d61296416d720f0d6b7a2766b398f52757f6ebe3600c52225",
        SITE
        / "CA.json": "0946d63a5d0db5a810e29076207e6214fa8b38d955fad6167c9f6794fb6f3ebe",
        BASE
        / "CA/data.json": "331d22a68eb565cea751172d93c01c08e2cd1711c5d85b94f3dfe34b25917b6b",
        **{
            p: PINS[p]
            for p in [
                BASKET,
                LOCAL / "pricecheck19/rates.csv",
                LOCAL / "pricecheck19/sources.csv",
            ]
        },
    }
    for p, h in pins.items():
        require(digest(p) == h, "Prior cache")
    manifest = json.loads((BASE / "CA/data.json").read_bytes())["sha256"]
    require(
        digest(BASE / "CA/plans.parquet") == manifest["plans.parquet"],
        "Baseline listings",
    )
    plans, checks = compare_catalog()
    results = {
        "reviewed": "2026-12-25",
        "state": "CA",
        "year": 2027,
        "sources": SOURCES,
        "plans": plans,
        "listing_sha256": checks,
        "baseline_manifest": manifest,
        "preliminary": {
            "url": "https://downloads.cms.gov/files/2026-10-20-synthesis.zip",
            "members": MEMBERS,
            "sha256": "6852b4888639f26b078af712da05c22c9527eddc25dfe416fa5fbb13d1925887",
        },
        "prior_url": "https://www.cms.gov/files/zip/californiasbpuf2026.zip",
        "prior_hashes": {str(p): h for p, h in pins.items()},
        "western": western(plans),
        "sharp": sharp(),
        "iehp": iehp(),
        "verified_prices": 0,
    }
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "122MB", "max_temp_directory_size": "0GB"}
    ) as db:
        results["trio"] = trio(db, plans)
    print(json.dumps(results, sort_keys=True))


if __name__ == "__main__":
    main()
