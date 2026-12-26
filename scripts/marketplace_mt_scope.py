"""Audit Montana Peak PPO variant-specific source limits without changing inventory."""

import hashlib
import json
import re
from collections import defaultdict
from compression import zstd
from contextlib import ExitStack

import duckdb

from scripts.marketplace_basket import basket
from scripts.marketplace_wellpoint_distance import pinned_view
from scripts.national_breadth import STAGE
from scripts.national_verify import require
from scripts.wa_storage import ROOT

PREFIX = "32225MT009"
NARROW = "10319088b1f4698b60fa"
BROAD = "ecce68bcdce82be55896"
INDEX = "20c2469fe43cfbe3d985394e4c6264d23a4afc1b7b70a89dec920fd33835bc10"
PRICES = "288e2fba1047a2a9796e5b288e0d39619aab5390c022f532e8f3de85cf8ae94e"
EXTRA = {
    10023,
    10024,
    10025,
    10026,
    10061,
    10078,
    10080,
    10081,
    10623,
    10688,
    10708,
    9840,
    9847,
    9852,
    9853,
    9941,
    9984,
}
PART = re.compile(
    r"https://mrf\.mmsanalytics\.com/talon-mrf-generation/mrfs/spyglass/mountain-health-co-op/2026/12/\d+/2026-12-01_mountain-health-co-op_(\d+)_in-network-rates\.json\.gz"
)
# Digit strings list the observed two-digit suffixes, including separate off-exchange 00.
VARIANTS = {
    "0001": "013",
    "0004": "0123",
    "0005": "01456",
    "0006": "01",
    "0010": "01",
    "0011": "0123456",
    "0012": "0123",
}
WIDE = {"0005": "456", "0010": "01", "0011": "01356", "0012": "013"}
MIXED = {PREFIX + x for x in ("0005", "0011", "0012")}


def index_routes(data):
    require(
        data["reporting_entity_name"] == "mountain-health-co-op"
        and data["last_updated_on"] == "2026-12-02",
        "Wrong CO-OP index",
    )
    routes = {}
    for row in data["reporting_structure"]:
        for plan in row["reporting_plans"]:
            pid = plan["plan_id"]
            if not pid.startswith(PREFIX):
                continue
            require(
                plan["plan_id_type"].lower() == "hios"
                and plan["plan_market_type"] == "individual"
                and plan["issuer_name"] == "Mountain Health",
                "Wrong Peak PPO plan market",
            )
            urls = frozenset(x["location"] for x in row["in_network_files"])
            require(
                urls and routes.setdefault(pid, urls) == urls,
                "Conflicting route for one variant",
            )
    return routes


def shared(routes):
    """Intersect indexed on-exchange variants only. Never pool across a base ID."""
    groups = defaultdict(list)
    for pid, urls in routes.items():
        require(re.fullmatch(PREFIX + r"\d{4}0[0-6]", pid), "Invalid Peak PPO variant")
        if not pid.endswith("00"):
            groups[pid[:14]].append(frozenset(urls))
    result = {}
    for plan, parts in groups.items():
        require(plan + "01" in routes, "Missing standard variant")
        result[plan] = frozenset.intersection(*parts)
        require(result[plan], "No common Peak PPO files")
    return result


def bounds(db):
    with zstd.open(ROOT / "archive/blobs/20" / (INDEX + ".json.zst"), "rb") as f:
        raw = f.read(600_000)
    require(hashlib.sha256(raw).hexdigest() == INDEX, "Montana index drift")
    routes = index_routes(json.loads(raw))
    groups = shared(routes)
    variants = {
        PREFIX + suffix + "0" + v: BROAD if v in WIDE.get(suffix, "") else NARROW
        for suffix, values in VARIANTS.items()
        for v in values
    }
    require(variants.keys() == routes.keys(), "Peak PPO variant roster changed")
    sets = {NARROW: routes[PREFIX + "000101"], BROAD: routes[PREFIX + "001001"]}
    require(
        len(sets[NARROW]) == 453
        and len(sets[BROAD]) == 470
        and sets[NARROW] < sets[BROAD]
        and all(routes[pid] == sets[tag] for pid, tag in variants.items()),
        "Unexpected variant scope",
    )
    networks = {
        pid: (BROAD if common == sets[BROAD] else NARROW)
        for pid, common in groups.items()
    }
    anchors = {PREFIX + "0001": NARROW, PREFIX + "0010": BROAD}
    pins = {}
    for plan, network in anchors.items():
        rows = db.execute(
            """select s.url,e.sha from evidence e join source s using(sha)
            where e.plan=? and e.basis='exact'""",
            (plan,),
        ).fetchall()
        require(
            len(rows) == len(sets[network]) and {u for u, _ in rows} == sets[network],
            "Missing anchor proof",
        )
        for url, sha in rows:
            require(
                PART.fullmatch(url)
                and re.fullmatch("[a-f0-9]{64}", sha)
                and pins.setdefault(url, sha) == sha,
                "Invalid route pin",
            )
    require(len(set(pins.values())) == 470, "Ambiguous part digest")
    extras = {int(PART.fullmatch(u)[1]): pins[u] for u in sets[BROAD] - sets[NARROW]}
    require(extras.keys() == EXTRA, "Unexpected variant differences")
    exclusions = {pid: sorted(extras.values()) for pid in sorted(MIXED)}
    for pid, tag in networks.items():
        prior = BROAD if pid in MIXED else tag
        actual = {
            sha
            for (sha,) in db.execute(
                "select sha from evidence where plan=? and basis='exact'", (pid,)
            )
        }
        listings = db.execute(
            "select network,count(*),sum(services) from offering where state='MT' and plan=? and basis='exact' group by network",
            (pid,),
        ).fetchall()
        require(
            any(
                actual == {pins[u] for u in sets[network]}
                and [tuple(x) for x in listings] == [(network, 56, 4257)]
                for network in (prior, tag)
            ),
            "Unexpected Peak PPO evidence or listing scope",
        )
    return {
        "networks": networks,
        "exclusions": exclusions,
        "variant_networks": variants,
        "restricted_parts": extras,
        "index_sha256": INDEX,
        "network_files": {
            network: sorted(pins[u] for u in urls) for network, urls in sets.items()
        },
    }


def diagnostics(d, info):
    """Confirm parity directly. Never drop a digest from a mixed-source price."""
    q = d.execute
    codes = [row[0] for row in basket()]
    for network, allowed in info["network_files"].items():
        require(
            not q(
                """select sha from (select distinct unnest(sources) sha from prices where network=?)
         where sha is null or sha not in (from unnest(?)) limit 1""",
                [network, allowed],
            ).fetchall(),
            "Out-of-scope source",
        )
    q(
        """create temp table basket_rows as from prices where network in (?,?)
      and code in (from unnest(?))""",
        [NARROW, BROAD, codes],
    )
    for a, b in ((NARROW, BROAD), (BROAD, NARROW)):
        require(
            not q(
                """(select * exclude(network) from basket_rows where network=?
        except all select * exclude(network) from basket_rows where network=?) limit 1""",
                [a, b],
            ).fetchall(),
            "Peak PPO basket mismatch",
        )
    totals = q(
        """select count(*),count(distinct(county,code)),count(distinct county),
      countif(sources is null or len(sources)=0) from basket_rows where network=?""",
        [NARROW],
    ).fetchall()
    require(totals == [(36512, 4257, 56, 0)], "Unexpected basket profile")
    outside = q(
        """select count(*),count(distinct(county,code)),countif(len(sources)=1)
      from prices where network=? and list_has_any(sources,?) and code not in (from unnest(?))""",
        [BROAD, list(info["restricted_parts"].values()), codes],
    ).fetchall()
    require(outside == [(4866, 4863, 0)], "Unexpected nonbasket dependencies")
    return {
        "basket_rows_per_plan": 36512,
        "basket_units_per_plan": 4257,
        "counties_per_plan": 56,
        "nonbasket_rows_touching_restricted_parts": 4866,
        "nonbasket_units_touching_restricted_parts": 4863,
        "basket_removals": 0,
    }


def audit(db):
    info = bounds(db)
    with (
        duckdb.connect(
            config={"threads": 1, "memory_limit": "280MB", "temp_directory": ""}
        ) as d,
        ExitStack() as stack,
    ):
        pinned_view(d, stack, "prices", STAGE / "MT/prices.parquet", PRICES)
        info["counts"] = diagnostics(d, info)
    info["prices_sha256"] = PRICES
    return info
