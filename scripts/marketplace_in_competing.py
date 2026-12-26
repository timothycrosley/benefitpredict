"""Read-only competition audit for the retained Indiana Anthem professional panel."""

import gzip
import hashlib
import json
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts import wa_lookup as wa
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

SHA = "9428fc73092113306b6082369bdec239af54076703c266e56a46fddb7bcd61c0"
PANEL = (
    ROOT
    / "normalized/national-coverage/panels/c9db40ae597588ba7e4acddb9c6f7dc638ed1cb3a172097b98cb3d17248de7f2"
    / SHA
)
REPORT = ROOT / "reports/national-discovery/panels-83nfd7us/IN"
PART = (
    ROOT / "staging/national-coverage/participation-2wwlxkg4/IN/participation.parquet"
)
PINS = {
    PANEL
    / "audit.json": "684a8dbd9942495a6680c3f08b363753216c0b8222a4900bca243d4525b8b3e2",
    REPORT
    / "evidence.json": "6398200edc4272cdbe598f860a042d9576eb79e3492f1b32be07570e54447839",
    PART: "467407f79b00a657e05f11889c5a08286642cde678cdba46ef202840a31e5b1f",
}
PROJECTED = "265b508cd32a72bd4fd841d036eff41c07915987bc21aeacb382eb0c34004693"
PROJECTION = """select distinct provider_group_id,npi,tin,tin_type,business_name
from read_parquet(?) where npi in (from unnest(?)) or tin in (from unnest(?))
order by all"""
CONFIG = {
    "threads": 1,
    "temp_directory": "",
    "memory_limit": "210MB",
    "preserve_insertion_order": False,
}


def classify(t, places, cents):
    """Preserve noncomparable alternatives separately. Unknown scope never certifies a match."""
    if t["billing_class"] == "institutional":
        return "institutional"
    if t["modifiers"]:
        return "modified"
    pos = set((t["service_codes"] or "").split(","))
    if not all(len(p) == 2 and p.isdigit() and p != "00" for p in pos):
        return "ambiguous"
    if pos.isdisjoint(places):
        return "other_pos"
    if (
        t["billing_class"] != "professional"
        or t["modifiers"] != ""
        or t["setting"] not in ("outpatient", "both")
        or t["negotiation_arrangement"] != "ffs"
        or t["negotiated_type"] != "fee schedule"
        or t["billing_code_type"] != ("CPT" if t["billing_code"].isdigit() else "HCPCS")
        or t["expiration_date"] != "9999-12-31"
    ):
        return "ambiguous"
    amount = Decimal(str(t["negotiated_rate"]))
    if (
        not amount.is_finite()
        or amount < Decimal("0.20")
        or amount * 100 != int(amount * 100)
    ):
        return "ambiguous"
    return "agrees" if int(amount * 100) == cents else "different"


def alternatives(terms, groups, places, cents):
    return Counter(classify(t, places, cents) for g in groups for t in terms.get(g, ()))


def status(result):
    if result["different"]:
        return "conflict"
    if result["ambiguous"] or not result["agrees"]:
        return "indeterminate"
    return "clear"


def project(db):
    # Read providers only once. Validate the complete relevant projection against a
    # separate ordered digest instead of rereading the entire file to hash it.
    rendering, billing = db.execute(
        "select list(distinct npi),list(distinct billing_npi) from s"
    ).fetchone()
    path = PANEL / "providers.parquet"
    require(path.stat().st_size == 209789040, "Provider input size")
    rows = db.execute(PROJECTION, [str(path), rendering, billing]).fetchall()
    require(
        hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()
        == PROJECTED,
        "Provider projection drift",
    )
    return rows


def groups_for(rows):
    by_npi = defaultdict(set)
    by_bill = defaultdict(set)
    exact = defaultdict(set)
    for g, n, b, kind, name in rows:
        by_npi[n].add(g)
        by_bill[b].add(g)
        if kind == "npi" and name == "":
            exact[n, b].add(g)
    return exact, by_npi, by_bill


def prepare(db):
    for file, pin in PINS.items():
        require(hashfile(file) == pin, "Metadata drift")
    audit = json.loads((PANEL / "audit.json").read_bytes())
    prior = json.loads((REPORT / "evidence.json").read_bytes())
    require(
        audit["route"] == prior["route"]
        and audit["route"]["digest"] == SHA
        and audit["route"]["network"] == "IN Pathways Essential-WGS Only"
        and audit["route"]["filter_network"]
        and audit["unresolved"] == [],
        "Panel scope",
    )
    for path, view in [
        (REPORT / "supported.parquet", "s"),
        (REPORT / "practices.parquet", "practices"),
        (PANEL / "rates.parquet", "terms"),
        (PANEL / "rate_providers.parquet", "refs"),
        (PART, "participation"),
    ]:
        if path != PART:
            digest = (
                prior["files"][path.name]
                if path.parent == REPORT
                else audit["hashes"][path.name]
            )
            require(hashfile(path) == digest, "Evidence drift")
        db.read_parquet(str(path)).create_view(view)
    db.execute("""create temp view witnesses as
        select s.*,p.provider,p.city from s join practices p using(county,org,provider_id)""")
    db.execute("""create temp view original as
        select distinct 'IN' as state,2027 as year,county,plan_id,network,code,provider,city,
        basis,role,modifier,cents,snapshot,last_updated_on as directory_date,source_sha,
        'professional' as billing_class,'outpatient' as setting,'plan' as disclosure_level,
        null as expiration_date,null as service_codes
        from witnesses where tier='PARTICIPATING' and basis='fee schedule' and modifier=''
        and snapshot=date '2026-12-01' and starts_with(plan_id,'17575IN')""")
    db.execute(
        "create temp table prior as select * from participation where starts_with(plan_id,'17575IN')"
    )
    require(
        not db.execute("""(from prior except all from original)
        union all (from original except all from prior)""").fetchone(),
        "Participation mismatch",
    )
    require(
        db.execute(
            """select count(*),count(distinct (plan_id,county,code)),count(distinct plan_id),
        count(distinct (plan_id,county)),bool_and(source_sha=?) from prior""",
            [SHA],
        ).fetchone()
        == (2626, 1742, 13, 65, True),
        "Unexpected IN scope",
    )
    require(
        db.execute(
            """select count(*),count(distinct rate_group_id) from terms join refs using(rate_group_id)"""
        ).fetchone()
        == (14396, 14396),
        "Changed term multiplicity",
    )
    require(
        db.execute("select count(*) from witnesses").fetchone() == (3523,),
        "Practice mismatch",
    )


def audit(db, rows):
    exact, by_npi, by_bill = groups_for(rows)
    terms = defaultdict(lambda: defaultdict(list))
    cur = db.execute("select * from terms join refs using(rate_group_id)")
    fields = [c[0] for c in cur.description]
    for item in cur.fetchall():
        t = dict(zip(fields, item))
        terms[t["billing_code"]][t["provider_group_id"]].append(t)
    conflicts = []
    decisions = {}
    excluded = Counter()
    by_scope = defaultdict(Counter)
    sources = Counter()
    for (
        n,
        b,
        g,
        code,
        role,
        cents,
    ) in db.execute("""select distinct npi,billing_npi,provider_group_id,code,role,cents
         from witnesses""").fetchall():
        require(g in exact[n, b], "Absent typed clinician/biller in claimed group")
        system = "CPT" if code.isdigit() else "HCPCS"
        places = {
            p
            for who, m, ps in wa.rules(system, code)
            if who == role and not m
            for p in ps
        }
        rates = terms[code]
        base = [
            t
            for t in rates[g]
            if classify(t, places, cents) == "agrees" and t["setting"] == "outpatient"
        ]
        require(len(base) == 1, "Missing or nonunique supporting fee")
        pos = base[0]["service_codes"]
        sources[pos] += 1
        overlap = places.intersection(pos.split(","))
        for t in exact_conflicts(rates, exact[n, b], overlap, cents):
            conflicts.append(
                (
                    n,
                    b,
                    g,
                    code,
                    role,
                    cents,
                    system,
                    base[0]["rate_group_id"],
                    pos,
                    base[0]["setting"],
                    t["provider_group_id"],
                    t["rate_group_id"],
                    t["service_codes"],
                    t["setting"],
                    int(Decimal(str(t["negotiated_rate"])) * 100),
                )
            )
        sets = {
            "same_group": {g},
            "same_pair": exact[n, b],
            "same_npi": by_npi[n],
            "same_biller": by_bill[b],
            "either": by_npi[n] | by_bill[b],
        }
        for label, groups in sets.items():
            result = alternatives(rates, groups, overlap, cents)
            by_scope[label][status(result)] += 1
        excluded.update(result)
        broad = alternatives(rates, sets["either"], places, cents)
        by_scope["any_role_pos"][status(broad)] += 1
        decisions[n, b, g, code, role, cents] = (status(result), status(broad), pos)
    links = defaultdict(list)
    for (
        plan,
        county,
        code,
        provider,
        city,
        role,
        cents,
        n,
        b,
        g,
    ) in db.execute("""select plan_id,county,code,provider,city,role,cents,
        npi,billing_npi,provider_group_id from witnesses""").fetchall():
        links[plan, county, code, provider, city, role, cents].append(
            decisions[n, b, g, code, role, cents]
        )
    require(len(links) == 2626, "Unexpected link grain")
    return {
        **resolve(db, conflicts),
        "witnesses": len(decisions),
        "scope": dict(by_scope),
        "alternatives": excluded,
        "source_pos": sources,
        "exact_pos": summarize(links, 0),
        "all_role_pos": summarize(links, 1),
    }


def summarize(links, index):
    kept = set()
    held = set()
    partial = 0
    reasons = Counter()
    codes = Counter()
    for key, entries in links.items():
        states = {e[index] for e in entries}
        if states == {"clear"}:
            kept.add(key)
        else:
            held.add(key)
            partial += int("clear" in states)
            reasons["conflict" if "conflict" in states else "indeterminate"] += 1
            codes[key[2]] += 1
    lost = {k[:3] for k in held} - {k[:3] for k in kept}
    return {
        "retained_links": len(kept),
        "held_links": len(held),
        "mixed_witnesses": partial,
        "held_reasons": reasons,
        "held_codes": codes,
        "lost_units": len(lost),
        "lost_codes": Counter(k[2] for k in lost),
        "retained_units": len({k[:3] for k in kept}),
    }


def exact_conflicts(rates, groups, places, cents):
    return [
        t
        for g in groups
        for t in rates.get(g, ())
        if classify(t, places, cents) == "different"
    ]


def resolve(db, conflicts):
    db.execute("""create temp table conflict(npi varchar,billing_npi varchar,
      provider_group_id bigint,code varchar,role varchar,cents bigint,
      billing_code_type varchar,rate_group_id bigint,service_codes varchar,setting varchar,
      other_group bigint,alternative_rate_group bigint,alternative_pos varchar,
      alternative_setting varchar,other_cents bigint)""")
    if conflicts:
        db.executemany(
            "insert into conflict values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", conflicts
        )
    db.execute("""create temp view flagged as select distinct w.county,w.plan_id,w.network,w.code,
      w.provider,w.city,w.role,w.cents from witnesses w semi join conflict
      using(npi,billing_npi,provider_group_id,code,role,cents)""")
    db.execute("""create temp view actual as select p.*,f.cents is not null disputed,
        count(distinct p.cents) over(partition by county,plan_id,network,code,provider,city,role)>1 collapsed
        from prior p left join flagged f using(county,plan_id,network,code,provider,city,role,cents)""")
    db.execute("""create temp view rejected as select * exclude(disputed,collapsed)
        from actual where disputed or collapsed""")
    return {
        "counts": db.execute("""select disputed,collapsed,count(*),count(distinct(plan_id,county,code)),
          count(distinct(plan_id,county)) from actual group by all order by 1,2""").fetchall(),
        "lost_units": db.execute("""select count(*) from (select plan_id,county,code from actual group by all
          having bool_and(disputed or collapsed))""").fetchone()[0],
        "conflicting_terms": len(conflicts),
        "rejected_links": db.execute("select count(*) from rejected").fetchone()[0],
    }


def save(db, rows, summary):
    # Keep an exact compact replay of the projection to avoid repeated 210 MB reads.
    packed = gzip.compress(json.dumps(rows, separators=(",", ":")).encode(), mtime=0)
    require(len(packed) < 1_000_000, "Unexpected projection size")
    with reservation(5_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="competing-IN-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        path = out / "projection.json.gz"
        path.write_bytes(packed)
        summary.update(
            state="IN",
            projection=hashfile(path),
            projected_sha=PROJECTED,
            source_sha=SHA,
            pins={str(k): v for k, v in PINS.items()},
            policy="Exclude only same typed billing and rendering NPIs, compatible unmodified professional fee terms with overlapping role POS and differing cents, or ambiguous display collapse. Single-identifier alternatives are diagnostics only.",
        )
        if summary["rejected_links"]:
            for view in ("conflict", "rejected"):
                file = out / (view + ".parquet")
                db.execute(
                    f"copy (select * from {view} order by all) to ? (format parquet,compression zstd)",
                    [str(file)],
                )
                summary[view] = hashfile(file)
                require(
                    not db.execute(
                        f"""(from read_parquet(?) except all from {view})
                    union all (from {view} except all from read_parquet(?))""",
                        [str(file), str(file)],
                    ).fetchone(),
                    "Export drift",
                )
        (out / "audit.json").write_text(json.dumps(summary, indent=2))
        require(sum(f.stat().st_size for f in out.iterdir()) < 5_000_000, "Output cap")
        return out


def review(*, export=False, cached=None):
    with duckdb.connect(config=CONFIG) as db:
        prepare(db)
        if cached is None:
            rows = project(db)
        else:
            with gzip.open(cached, "rb") as f:
                raw = f.read(6_000_000)
            require(
                hashlib.sha256(raw).hexdigest() == PROJECTED, "Cached projection drift"
            )
            rows = json.loads(raw)
        info = audit(db, rows)
        if export:
            print(save(db, rows, info))
        return info


if __name__ == "__main__":
    print(json.dumps(review(), sort_keys=True))
