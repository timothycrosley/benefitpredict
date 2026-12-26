"""Compare undated 2027 OptumRx parent-plan feeds against retained UHC lists.

Read-only diagnostics. No variant, retail eligibility, cost or recency inference.
"""

import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import ijson

from scripts.marketplace_il_uhc_formulary import FLAGS, MEDICAL, TIERS
from scripts.national_verify import require

BASE = (
    "https://legacy.providerlookuponline.com/mrf/optumrx/drugs/2877216/JSON_Drugs_UHC"
)
PINS = {
    "IA": (
        "rx-9f65126e5b1b0a90",
        16699102,
        "22221b135b9a93b21e4c092e76b1186ddad7f880495f19fe3de1528d671e33b4",
    ),
    "KS": (
        "rx-70e3e74cc59b1e6a",
        17777925,
        "dc2b3c20e8e7dc83c9d46a4ad15796e8781b83f017ad07302feca6df9e67ef33",
    ),
    "AL": (
        "rx-ef2c0d8fac69b9d6",
        17745008,
        "db31fbf450d4a4e81bff55e02d4baab17735d15196f32c90aaae07898082db89",
    ),
    "IN": (
        "rx-0402b2202ffb8357",
        16668201,
        "163db005f85b161a290d9e65e9064281d5c25607ff971b21325a82c3484e2524",
    ),
    "LA": (
        "rx-bb8b0a5070aa54f0",
        16668201,
        "c6a9e74970b08e9d7012abcd2168d74e8bd95a03675937b01be176021259cb8b",
    ),
    "FL": (
        "rx-50020bd394a7898f",
        26210332,
        "da31ab267d54827599b73203f51a184e9af3fde75f5b1b251b168020162a2110",
    ),
    "MO": (
        "rx-a1709dc17980d68e",
        18821815,
        "c608a53fbd5ee13972726545a36b61d6dab62883e18677ca1d8a0c1dbbf537a3",
    ),
    "MS": (
        "rx-3a88b46a7995bc2d",
        16668201,
        "d2ba83199f4c72d9d7ffa5835a117ba1b7b89e6c59e492cf61eb36cd22704f2e",
    ),
    "OK": (
        "rx-6d8c7e16d3d3df4f",
        16668201,
        "e0a6647a3dda43028c340cc624ed72da319d4d484f3251ed349dd0688b2965a8",
    ),
    "OH": (
        "rx-6017824b6f6474e1",
        18821815,
        "553e3e9dd967e936fbd09237f479e170fc05603ffc7fbcc0567f5ec09e169a59",
    ),
    "SC": (
        "rx-42a2aeb0ff89edf4",
        18821815,
        "342e362f4b915720d8d17eb8906e54aac573db7c3e1bd90605bcf0080c2f3a49",
    ),
    "TN": (
        "rx-3b2abe31e66a7951",
        17745008,
        "dbc0e645f6f458d5185670de887956950869b6d00f2c07a858e54f6e21d6bdf4",
    ),
    "MI": (
        "rx-45b782a8f537418c",
        18821815,
        "6d9bdcdd34a68ac8c94e15390ddf25f2f405e6ca50b47caae392abeb766275dd",
    ),
    "TX": (
        "rx-b546ca15b1ce43b2",
        49063096,
        "9a367024bd7ad679fbc794de0a69d472addd2e0fe9a5fcaab3a8d517bc276bf3",
    ),
    "AZ": (
        "rx-7eeaed1bd3f05ad6",
        29589885,
        "43675027b06a908613b5c4600d6c4bbf5eea5ec76e5f018965552c0aefad1335",
    ),
    "WI": (
        "rx-7eab94e6552ba0be",
        17745008,
        "2cf73563ecad6fc4b9bae3b2cefca3777ae44cff6446cd65f4c80189fd9d0966",
    ),
    "NC": (
        "rx-1894b9519e9facb5",
        16699126,
        "b67f7b85f3a93604e9a908c9dd31b132a2927041891539ee5703b5e53913715e",
    ),
    "WY": (
        "rx-32f950a12e65633f",
        16668201,
        "61416d0a21d8a15f1014a4859a76482df123e3702ddf916d2ab8925f91beace1",
    ),
    "NE": (
        "rx-612eb65f936aa1ca",
        16668201,
        "f9cf49f9ce83251126d31ea7a7264a67939e984573bbacc1a14f811e0b65021b",
    ),
}


def compact_terms(data, url):
    require(
        data["year"] == 2027 and data["sources"] == [url],
        "Wrong compact year or source",
    )
    result = {}
    for name, index, rx in data["rows"]:
        require(
            type(index) is int
            and 0 <= index < len(data["rules"])
            and isinstance(name, str)
            and name.strip()
            and re.fullmatch(r"[1-9][0-9]*", rx)
            and rx not in result,
            "Invalid compact list",
        )
        tier, bits = data["rules"][index]
        require(tier in TIERS and re.fullmatch("[01]{3}", bits), "Unknown compact rule")
        result[rx] = (name, tier, bits)
    require(result, "Empty compact list")
    return result


def compare(rows, plans, old):
    expected = set(plans)
    require(
        expected and len(expected) == len(plans), "Missing or duplicate parent plan"
    )
    seen = set()
    result = defaultdict(dict)
    counter = Counter()
    for row in rows:
        require(
            set(row) == {"rxnorm_id", "drug_name", "plans"}, "Unexpected drug fields"
        )
        rx, name = row["rxnorm_id"], row["drug_name"]
        require(
            isinstance(name, str)
            and name.strip()
            and name.isprintable()
            and re.fullmatch("[1-9][0-9]*", rx)
            and rx not in seen,
            "Invalid or duplicate RxNorm",
        )
        seen.add(rx)
        terms = defaultdict(list)
        for link in row["plans"]:
            require(
                set(link) == {"plan_id", "plan_id_type", "years", "drug_tier", *FLAGS}
                and link["plan_id_type"] == "HIOS-PLAN-ID"
                and link["plan_id"] in expected
                and link["years"] == [2027]
                and type(link["years"][0]) is int
                and link["drug_tier"] in TIERS
                and all(type(link[k]) is bool for k in FLAGS),
                "Invalid plan, year, tier or restriction",
            )
            bits = "".join("1" if link[k] else "0" for k in FLAGS)
            terms[link["plan_id"]].append(
                (" ".join(name.split()), link["drug_tier"], bits)
            )
            counter["raw_links"] += 1
        values = {v for group in terms.values() for v in group}
        if (
            terms.keys() != expected
            or len(values) != 1
            or any(len(g) != 1 for g in terms.values())
        ):
            result["held"][rx] = {"compact": old.get(rx), "by_plan": dict(terms)}
            continue
        (value,) = values
        if value[1] == MEDICAL:
            result["medical"][rx] = {"compact": old.get(rx), "feed": value}
        elif rx not in old:
            result["feed_only"][rx] = value
        elif value != old[rx]:
            result["different"][rx] = {"compact": old[rx], "feed": value}
            for key, before, after in zip(
                ("name", "tier", *FLAGS),
                [*old[rx][:2], *old[rx][2]],
                [*value[:2], *value[2]],
                strict=True,
            ):
                if before != after:
                    counter[key] += 1
        else:
            counter["same"] += 1
    require(seen, "Empty issuer feed")
    result["compact_only"] = {rx: old[rx] for rx in sorted(old.keys() - seen)}
    counter.update({k: len(v) for k, v in result.items()})
    counter.update(feed=len(seen), compact=len(old), parents=len(expected))
    return {"counts": dict(counter), "differences": dict(result)}


def audit(
    db, state, raw=Path("/mnt/benefitpredict/raw/parity20"), site=Path("site/us/rx")
):
    filename, size, sha = PINS[state]
    url = f"{BASE}{state}EX_HIX.json"
    plans = [
        p
        for (p,) in db.execute(
            "select distinct plan from current_basket where state=? and carrier='UnitedHealthcare' order by plan",
            (state,),
        )
    ]
    require(
        plans
        and all(re.fullmatch(r"[0-9]{5}" + state + r"[0-9]{7}", p) for p in plans),
        "Bad state roster",
    )
    index = json.loads((site / f"{state}.json").read_bytes())
    (key,) = {index[p] for p in plans}
    require(re.fullmatch("[0-9a-f]{16}", key), "Unsafe list key")
    data = (site / f"{key}.json").read_bytes()
    old = compact_terms(json.loads(data), url)
    with (raw / filename).open("rb") as f:
        payload = f.read(size + 1)
    require(
        len(payload) == size and hashlib.sha256(payload).hexdigest() == sha,
        "Wrong retained feed",
    )
    result = compare(ijson.items(io.BytesIO(payload), "item"), plans, old)
    return {
        **result,
        "state": state,
        "plans": plans,
        "source": url,
        "year": 2027,
        "updated": None,
        "sha256": sha,
        "compact_sha256": hashlib.sha256(data).hexdigest(),
    }


def evidence(result):
    """Keep per-parent counts and both competing terms. Do not resolve differences."""
    data = result["differences"]
    return {
        **{k: v for k, v in result.items() if k != "differences"},
        "scope": "Conflict screen only. Neither publication order nor currency established.",
        "differences": data,
    }


def save(reports):
    """Write a private audit bundle only, under the project volume reservation."""
    import tempfile

    from scripts.wa_storage import ROOT, data_directory, reservation

    payload = json.dumps(reports, separators=(",", ":"), sort_keys=True).encode()
    require(len(payload) < 2_000_000, "Unexpected evidence size")
    with reservation(4_000_000):
        base = data_directory(ROOT / "staging/national-coverage")
        folder = Path(tempfile.mkdtemp(prefix="uhc-formulary-comparison-", dir=base))
        with (folder / "evidence.json").open("xb") as out:
            out.write(payload)
    return folder, hashlib.sha256(payload).hexdigest()


REPORT = Path(
    "/mnt/benefitpredict/staging/national-coverage/uhc-formulary-comparison-4efl8jeb/evidence.json"
)
REPORT_SHA = "f28d43750cc6e72451c4c824616494df7fc76196934293858d5b24b9e6620d1e"


def load(db):
    """Validate the pinned replay and each live plan roster and compact digest.

    Raw hashes were computed during the serial replay. Compare those to the
    source pins without reopening large raw disclosures during integration.
    Counts are parent HIOS x RxNorm. No affected row is granted new credit.
    """
    payload = REPORT.read_bytes()
    require(
        hashlib.sha256(payload).hexdigest() == REPORT_SHA, "UHC comparison cache drift"
    )
    reports = json.loads(payload)
    require(
        reports.keys() == PINS.keys() and len(reports) == 19,
        "Incomplete comparison cache",
    )
    totals = Counter()
    site = Path(__file__).resolve().parents[1] / "site/us/rx"
    for state, r in reports.items():
        roster = [
            p
            for (p,) in db.execute(
                "select distinct plan from current_basket where state=? and carrier='UnitedHealthcare' order by plan",
                (state,),
            )
        ]
        require(
            roster
            and roster == r["plans"]
            and r["state"] == state
            and r["year"] == 2027
            and r["sha256"] == PINS[state][2]
            and r["source"] == f"{BASE}{state}EX_HIX.json",
            f"{state} issuer evidence drift",
        )
        index = json.loads((site / f"{state}.json").read_bytes())
        key = r["compact_sha256"][:16]
        require(
            all(index.get(pid) == key for pid in roster)
            and hashlib.sha256((site / f"{key}.json").read_bytes()).hexdigest()
            == r["compact_sha256"],
            f"{state} compact evidence drift",
        )
        counts = r["counts"]
        n = len(roster)
        require(
            n == counts["parents"]
            and counts["feed"]
            == counts["same"]
            + counts["different"]
            + counts["feed_only"]
            + counts["held"]
            and counts["compact"]
            == counts["same"]
            + counts["different"]
            + counts["compact_only"]
            + counts["held"]
            and counts["different"] == counts["quantity_limit"] + counts.get("name", 0),
            "Reconciliation counts",
        )
        totals["plans"] += n
        for field in ("same", "quantity_limit", "held", "compact_only", "feed_only"):
            totals[field] += n * counts[field]
        totals["name_only"] += n * counts.get("name", 0)
    totals["unresolved_terms"] = totals["quantity_limit"] + totals["held"]
    totals["unresolved_total"] = (
        totals["unresolved_terms"]
        + totals["name_only"]
        + totals["feed_only"]
        + totals["compact_only"]
    )
    return {
        **totals,
        "states": len(reports),
        "sha256": REPORT_SHA,
        "credit": 0,
        "scope": "Undated parent HIOS and RxNorm comparison only. No ordering, prescription coverage or patient price inferred.",
    }
