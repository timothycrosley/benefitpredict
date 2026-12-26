"""Private unduplicated OptumRx directory replay. No price or geography admission."""

import gzip
import hashlib
import json
import re
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import ijson

from scripts.marketplace_ga_retail import (
    EXCLUDE,
    NOVEMBER,
    TAX,
    address_key,
    normalize,
    pin,
)
from scripts.national_registry import REG
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

NAME = "pharmacies-210a678be200fb77"
SHA = "e048ef22757bf3799071bc5c8b12dec12c6301f5be78480fe253a282df95ca76"
SOURCE = "https://legacy.providerlookuponline.com/mrf/optumrx/providers/2877216/JSON_Providers_UHCEX_HIX.json"
SIZE = 3265909029
UPDATED = "2026-12-17"


def roster(db):
    ids = {
        p
        for (p,) in db.execute(
            "select distinct plan from directory_lead where name=? and year=2027",
            (NAME,),
        )
    }
    by_state = defaultdict(set)
    for state, plan in db.execute(
        "select distinct state,plan from canonical_offering where plan in (select plan from directory_lead where name=? and year=2027)",
        (NAME,),
    ):
        require(plan[5:7] == state, "Plan state drift")
        by_state[state].add(plan)
    require(
        len(ids) == 415
        and len(by_state) == 23
        and sum(map(len, by_state.values())) == 399,
        "Roster drift",
    )
    return ids, dict(by_state)


def eligible(row, ids):
    if row.get("type") != "FACILITY" or row.get("facility_type") != ["PHARMACY"]:
        return "wrong facility type"
    if row.get("last_updated_on") != UPDATED:
        return "date mismatch"
    if len(row["addresses"]) != 1:
        return "multiple addresses"
    if not re.fullmatch(r"[12][0-9]{9}", str(row["npi"])):
        return "invalid NPI"
    links = row["plans"]
    if len(links) != len(ids) or {x["plan_id"] for x in links} != ids:
        return "roster mismatch"
    if any(
        x["plan_id_type"] != "HIOS-PLAN-ID"
        or x["network_tier"] != "NETWORK"
        or x["years"] != [2027]
        or type(x["years"][0]) is not int
        for x in links
    ):
        return "tier/year mismatch"
    return None


def stream(path):
    digest = hashlib.sha256()
    out = ijson.sendable_list()
    target = ijson.items_coro(out, "item")
    with path.open("rb") as f:
        require(path.stat().st_size == SIZE, "Optum size drift")
        while chunk := f.read(262144):
            digest.update(chunk)
            target.send(chunk)
            yield from out
            out.clear()
    target.close()
    require(digest.hexdigest() == SHA, "Optum hash drift")


def project(rows, ids, states):
    seen = Counter()
    occupied = Counter()
    reasons = Counter()
    sites = []
    count = 0
    for row in rows:
        count += 1
        npi = str(row["npi"])
        seen[npi] += 1
        for a in row["addresses"]:
            key = address_key(a["address"], a["city"], str(a["zip"]))
            occupied[(a["state"], key)] += 1
        reason = eligible(row, ids)
        if reason:
            reasons[reason] += 1
            continue
        a = row["addresses"][0]
        name = row["facility_name"]
        if a["state"] not in states:
            reasons["outside exact roster"] += 1
        elif not key or (a.get("address_2") or "").strip():
            reasons["invalid or split address"] += 1
        elif not normalize(name) or EXCLUDE.search(name):
            reasons["name exclusion"] += 1
        else:
            sites.append(
                (npi, a["state"], name, a["address"], a["city"], str(a["zip"]))
            )
    result = []
    for npi, state, name, street, city, postal in sites:
        if seen[npi] != 1 or occupied[(state, address_key(street, city, postal))] != 1:
            reasons["ambiguous site"] += 1
        else:
            result.append((npi, state, name, street, city, postal))
    require(count == len(result) + sum(reasons.values()), "Unbalanced screening")
    return {
        "rows": count,
        "held": dict(reasons),
        "sites": result,
        "source": SOURCE,
        "sha": SHA,
        "updated": UPDATED,
        "roster": sorted(ids),
    }


def save(report):
    payload = gzip.compress(
        json.dumps(report, separators=(",", ":"), sort_keys=True).encode(), mtime=0
    )
    require(len(payload) < 6_000_000, "Unexpected projection size")
    with reservation(8_000_000):
        root = data_directory(ROOT / "staging/national-coverage")
        out = (
            Path(tempfile.mkdtemp(prefix="uhc-pharmacy-", dir=root))
            / "evidence.json.gz"
        )
        with out.open("xb") as f:
            f.write(payload)
    return out, hashlib.sha256(payload).hexdigest()


def prepare(db):
    ids, by_state = roster(db)
    report = project(stream(ROOT / "raw/parity20" / NAME), ids, by_state)
    require(report["rows"] == 43236, "Unexpected provider count")
    return save(report), report["held"], len(report["sites"])


def read_cache(path, sha):
    payload = Path(path).read_bytes()
    require(hashlib.sha256(payload).hexdigest() == sha, "Pharmacy cache drift")
    return json.loads(gzip.decompress(payload))


def register(sites):
    import duckdb

    allowed = {npi for npi, *_ in sites}
    reg = defaultdict(list)
    streets = defaultdict(list)
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "125MB",
            "temp_directory": "",
            "max_temp_directory_size": "0GB",
        }
    ) as con:
        con.execute(
            """select npi,state,city,postal,organization from read_parquet(?)
            where kind='2' and list_contains(string_split(tax,' '),?)""",
            [str(REG / "registry.parquet"), TAX],
        )
        while batch := con.fetchmany(2048):
            for npi, state, city, postal, org in batch:
                if npi in allowed:
                    reg[npi].append((state, city, postal, org))
        if reg:
            con.execute(
                """select npi,state,address,city,postal from read_parquet(?) where npi in (from unnest(?))""",
                [str(NOVEMBER), list(reg)],
            )
            while batch := con.fetchmany(2048):
                for npi, state, address, city, postal in batch:
                    streets[npi].append((state, address, city, postal))
    return reg, streets


def screen(sites, reg, streets):
    blocked = Counter()
    result = []
    for item in sites:
        npi, state, name, street, city, postal = item
        rows = reg.get(npi, [])
        if len(rows) != 1:
            blocked["missing or multiple retail registry"] += 1
            continue
        st, place, zipcode, org = rows[0]
        if (
            state != st
            or normalize(city) != normalize(place or "")
            or postal != zipcode
        ):
            blocked["registry locality"] += 1
        elif normalize(name) != normalize(org or ""):
            blocked["organization mismatch"] += 1
        elif {
            (s, address_key(a or "", c or "", z or ""))
            for s, a, c, z in streets.get(npi, [])
        } != {(state, address_key(street, city, postal))}:
            blocked["registry address"] += 1
        else:
            result.append(item)
    return result, dict(blocked)


DIRECTORY = ROOT / "staging/national-coverage/uhc-pharmacy-qrt9898x/evidence.json.gz"
DIRECTORY_PIN = "7f35ab410ff60b7d7d1987fa8e9ad6dec524e3298ff4e7cff6db1645edbd7e02"


def validate_sites(db):
    ids, states = roster(db)
    projected = read_cache(DIRECTORY, DIRECTORY_PIN)
    require(
        set(projected["roster"]) == ids and projected["sha"] == SHA,
        "Provider roster change",
    )
    sites = projected["sites"]
    reg, streets = register(sites)
    result, held = screen(sites, reg, streets)
    details = {
        "directory_sha": DIRECTORY_PIN,
        "registry_sha": pin(sorted(reg.items())),
        "streets_sha": pin(sorted(streets.items())),
        "verified": result,
        "held": held,
        "roster": {k: sorted(v) for k, v in states.items()},
    }
    return save(details), held, len(result)


VERIFIED = ROOT / "staging/national-coverage/uhc-pharmacy-7bx5up1o/evidence.json.gz"
VERIFIED_PIN = "992d212b5313af714b8f607a29cf2b6c7b79010abe811988556a70756b34385e"


def offerings(db):
    return [
        tuple(row)
        for row in db.execute(
            """select state,county,plan,original from canonical_offering
      where plan in (select plan from directory_lead where name=? and year=2027)
      order by state,county,plan""",
            (NAME,),
        )
    ]


def baseline(db):
    verified = read_cache(VERIFIED, VERIFIED_PIN)
    rows = offerings(db)
    observed = defaultdict(set)
    areas = defaultdict(set)
    aliases = defaultdict(dict)
    for state, county, pid, original in rows:
        if original:
            aliases[county][original] = pid
        aliases[county][pid] = pid
    keys = {
        (st, address_key(street, city, postal))
        for _, st, _, street, city, postal in verified["verified"]
    }
    prior = hashlib.sha256()
    for county, ids in sorted(aliases.items()):
        path = Path("site/us/places") / f"{county}.json"
        raw = path.read_bytes()
        prior.update(hashlib.sha256(raw).digest())
        page = json.loads(raw)
        state = next(iter(ids.values()))[5:7]
        for row in page["sites"]:
            if row[0] != "Pharmacy":
                continue
            key = (state, address_key(*row[2:5]))
            if key not in keys:
                continue
            areas[key].update(ids.values())
            if type(row[6]) is int:
                for value in page["matches"][row[6]]:
                    pid = ids.get(value.removesuffix("@27"))
                    if pid:
                        observed[key].add(pid)
    counts = Counter()
    for _, st, _, street, city, postal in verified["verified"]:
        key = (st, address_key(street, city, postal))
        plans = set(verified["roster"][st])
        counts["historical_address_link"] += len(plans & observed[key])
        counts["historical_address_missing_link"] += len(
            (plans & areas[key]) - observed[key]
        )
        counts["outside_display_area" if areas[key] else "unmatched_address"] += len(
            plans - areas[key]
        )
    result = {
        "prior_sha": prior.hexdigest(),
        "verified_sha": VERIFIED_PIN,
        "supply_sha": pin(rows),
        "comparison": dict(counts),
    }
    return save(result), result


OVERLAP = ROOT / "staging/national-coverage/uhc-pharmacy-zusjlag8/evidence.json.gz"
OVERLAP_PIN = "a3ce3222887b7f359972328f826594a67c21b0483f581db72d30c8bf8088c361"


def load(db):
    """Read only the small pinned replays and current canonical plan roster."""
    verified = read_cache(VERIFIED, VERIFIED_PIN)
    prior = read_cache(OVERLAP, OVERLAP_PIN)
    _, by_state = roster(db)
    require(
        verified["directory_sha"] == DIRECTORY_PIN
        and prior["verified_sha"] == VERIFIED_PIN
        and prior["supply_sha"] == pin(offerings(db))
        and verified["roster"] == {k: sorted(v) for k, v in by_state.items()},
        "Optum pharmacy supply drift",
    )
    rows = verified["verified"]
    counts = Counter(r[1] for r in rows)
    links = sum(len(by_state[state]) * n for state, n in counts.items())
    require(
        len({r[0] for r in rows}) == len(rows) == 773
        and counts.keys() == by_state.keys()
        and links == sum(prior["comparison"].values()) == 14512,
        "Optum identity or overlap drift",
    )
    return {
        "states": len(counts),
        "sites": len(rows),
        "plans": sum(map(len, by_state.values())),
        "site_plan_links": links,
        "by_state": dict(counts),
        "link_comparison": prior["comparison"],
        "registry_held": verified["held"],
        "year": 2027,
        "updated": UPDATED,
        "retrieved": None,
        "tier": "NETWORK",
        "source": SOURCE,
        "sha": SHA,
        "cache_sha": VERIFIED_PIN,
        "coverage_credit": 0,
        "scope": "Same-state parent HIOS directory observations. NPPES community retail taxonomy and exact normalized legal name plus street, city and ZIP. NETWORK is not preferred status or a retail classification. Prior overlap is by address only. No county, price, enrollment, cost sharing or variant inference.",
    }


def by_market(db):
    """Return same-state NETWORK records using canonical plan IDs, including NJ.

    link_comparison and registry_held are nationwide audit diagnostics.
    site_plan_links, sites and plans correspond to this market.
    """
    report = load(db)
    verified = read_cache(VERIFIED, VERIFIED_PIN)
    result = {}
    for state, plans in verified["roster"].items():
        sites = {
            npi: [name, street, city, postal]
            for npi, st, name, street, city, postal in verified["verified"]
            if st == state
        }
        require(len(sites) == report["by_state"][state], "Optum state roster mismatch")
        result[state] = {
            "sites": sites,
            "report": {
                **report,
                "plans": plans,
                "sites": len(sites),
                "site_plan_links": len(sites) * len(plans),
            },
        }
    return result
