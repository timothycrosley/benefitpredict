"""Export a checked WA release to the Hugging Face tables, then verify them.

Usage (from the repository root):
  .venv/bin/python -B -m scripts.wa_hf RELEASE_DIR OUT_DIR

RELEASE_DIR holds WA.zip, WA.sha256 and audit.json from scripts/wa_simple.py.
OUT_DIR receives upload/WA/{plans,providers,prices}.parquet and the working
files. Write the dataset card to OUT_DIR/upload/README.md before running: the
card is scanned too. Nothing is uploaded.

Checks: codes are CPT, HCPCS Level II or MS-DRG keys (never CDT); no value,
column name or card text matches the descriptor deny list; zstd with dictionary
encoding; prices sorted by code, network, county; full-table fingerprints equal
the release; every price joins a provider and a plan network; per-network row
counts equal the release audit; the audit's spot checks round-trip.
"""

import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import bp  # noqa: E402

from scripts.wa_scan import BILLING, Scan, terms  # noqa: E402

PLAN_SCHEMA = dict(county="VARCHAR", year="INTEGER", plan_id="VARCHAR", name="VARCHAR", carrier="VARCHAR",
                   metal="VARCHAR", standard="BOOLEAN", network="VARCHAR", network_name="VARCHAR",
                   premiums="DECIMAL(10,2)[]", design="VARCHAR", drugs="VARCHAR", benefits_json="VARCHAR",
                   details_json="VARCHAR")
PROVIDER_SCHEMA = dict(county="VARCHAR", provider_id="INTEGER", provider="VARCHAR", city="VARCHAR",
                       offices="INTEGER", referral_networks="VARCHAR[]")
RAW = """read_csv('{tsv}',header=false,delim='\t',nullstr='\\N',columns={{'code':'VARCHAR','county':'VARCHAR',
  'provider_id':'INTEGER','network':'VARCHAR','basis':'VARCHAR','role':'VARCHAR','modifier':'VARCHAR','cents':'BIGINT[]'}})"""


def valid(code):
    if not BILLING.fullmatch(code) or code.upper().startswith("D"):
        raise ValueError(f"CDT or invalid code {code!r}")


def main(release, out):
    release, out = Path(release), Path(out)
    w = bp.download("WA", bundle=release / "WA.zip")
    audit = json.loads((release / "audit.json").read_bytes())
    up = out / "upload" / "WA"
    up.mkdir(parents=True, exist_ok=True)
    card = out / "upload" / "README.md"
    if not card.exists():
        sys.exit(f"write the dataset card to {card} first")
    db = duckdb.connect(config={"threads": 8, "memory_limit": "24GB", "temp_directory": str(out / "spill")})
    q = db.execute

    def export(name, sql, n):
        path = up / f"{name}.parquet"
        q(f"copy ({sql}) to '{path}' (format parquet, compression zstd, compression_level 9,"
          " row_group_size 122880, dictionary_size_limit 1048576)")
        actual = q(f"select count(*) from '{path}'").fetchone()[0]
        print(name, actual, path.stat().st_size, flush=True)
        if actual != n:
            raise ValueError(f"{name}: {actual} rows, expected {n}")

    def small(name, rows, schema):
        (out / f"{name}.json").write_text(json.dumps([dict(zip(schema, r, strict=True)) for r in rows]))
        export(name, f"from read_json('{out / name}.json',columns={schema})", len(rows))

    plans, providers = [], []
    for c in w.index["counties"]:
        for y in w.years(c):
            b = w.plans(c, y)
            for p in b["plans"]:
                r = p.copy()
                main_cols = [r.pop(k) for k in ["id", "name", "carrier", "metal", "standard", "network",
                                                "network_name", "premiums", "design", "drugs"]]
                plans.append([c, int(y), *main_cols, json.dumps(b["designs"].get(p["design"])), json.dumps(r)])
        names, referrals = w._providers(c)
        for i, (name, city, *rest) in enumerate(names):
            providers.append([c, i, name, city, rest[0] if rest else None, referrals.get(str(i), [])])
    for code in w.codes:
        valid(code)
    small("plans", plans, PLAN_SCHEMA)
    small("providers", providers, PROVIDER_SCHEMA)
    (out / "labels.json").write_text(json.dumps([dict(code=k, group_id=g) for k, g in w.codes.items()]))
    (out / "nets.json").write_text(json.dumps([
        dict(network=k, snapshot=v["date"] or None, coverage=v["coverage"], link=v["link"])
        for k, v in w.index["networks"].items()]))
    tsv = out / "rows.tsv"
    n = 0
    with open(tsv, "w") as f:
        write = csv.writer(f, delimiter="\t", lineterminator="\n").writerow
        for c in w.index["counties"]:
            for part in sorted({g["part"] for g in w.groups.values()}):
                for code, rows in w.read(bp.slug(c) + "/" + part).items():
                    if code not in w.codes:
                        raise ValueError(code)
                    valid(code)
                    n += len(rows)
                    for row in rows:
                        write([code, c, *row[:5], "[" + ",".join(map(str, row[5])) + "]"])
    if n != audit["rows"]:
        raise ValueError(f"{n} rows, audit says {audit['rows']}")
    q(f"create table raw as from {RAW.format(tsv=tsv)}")
    q("set threads=1")  # keeps the global sort order stable
    export("prices", f"""select code,network,county,provider_id,basis,role,modifier,cents,group_id,
        snapshot::date as snapshot,coverage,link from raw
        join read_json('{out}/labels.json',columns={{'code':'VARCHAR','group_id':'VARCHAR'}}) using(code)
        join '{out}/nets.json' using(network) order by code,network,county,provider_id,basis,role,modifier""", n)
    q("set threads=8")
    verify(w, audit, out, up, card, q)


def verify(w, audit, out, up, card, q):
    deny = out / "deny.json"
    if not deny.exists():
        deny.write_text(json.dumps(sorted(terms(duckdb.connect()))))
    scan = Scan(set(json.loads(deny.read_bytes())))
    scan.words.difference_update({"gold", "lab"})  # metal tier and benefit category enums
    if len(scan.words) != audit["terms"]:
        raise ValueError(f"deny list has {len(scan.words)} terms, release scanned {audit['terms']}")
    for f in sorted(up.glob("*.parquet")):
        t = f.stem
        q(f"create or replace view {t} as from '{f}'")
        if q(f"select bool_and(compression='ZSTD'),bool_or(contains(encodings,'DICTIONARY')) "
             f"from parquet_metadata('{f}')").fetchone() != (True, True):
            raise ValueError(f"{t}: encoding")
        for col, typ, *_ in q("describe " + t).fetchall():
            scan.string(col)
            if "VARCHAR" in typ:
                for (v,) in q(f'select distinct "{col}" from {t}').fetchall():
                    if v is None:
                        continue
                    if col == "code":
                        valid(v)
                    if col.endswith("_json"):
                        scan.walk(json.loads(v))
                    else:
                        scan.walk(v)
        print("scanned", t, flush=True)

    def fingerprint(table):
        return q("select count(*),sum(hash(code,county,provider_id,network,basis,role,modifier,cents)),"
                 "bit_xor(hash(code,county,provider_id,network,basis,role,modifier,cents)) from " + table).fetchone()

    if fingerprint("raw") != fingerprint("prices"):
        raise ValueError("price fingerprints differ")
    checks = {
        "providers": q("select count(*) from providers").fetchone()[0]
        == sum(len(w._providers(c)[0]) for c in w.index["counties"]),
        "plans": q("select count(*) from plans").fetchone()[0]
        == sum(len(w.plans(c, y)["plans"]) for c in w.index["counties"] for y in w.years(c)),
        "price providers": q("select count(*) from prices anti join providers using(county,provider_id)").fetchone()[0] == 0,
        "price networks": q("select count(*) from prices anti join plans using(county,network)").fetchone()[0] == 0,
        "network counts": dict(q("select network,count(*) from prices group by network").fetchall()) == dict(audit["networks"]),
    }
    q("set threads=1")
    checks["sorted"] = q("""select count(*) from (select (code,network,county) k,lag((code,network,county)) over () prev
        from prices) where prev>k""").fetchone()[0] == 0
    q("set threads=8")
    if not all(checks.values()):
        raise ValueError(checks)
    for code, net, c, *_ in audit["examples"]:
        latest = {p["network"] for p in w.plans(c)["plans"]}
        expected = Counter((r["network"], r["provider"], r["city"], r["basis"], r["role"], r["modifier"],
                            tuple(round(x * 100) for x in r["prices"]), r["referral"]) for r in w.lookup(c, codes=code))
        actual = Counter((*r[:6], tuple(r[6]), r[7]) for r in q(
            """select network,provider,city,basis,role,modifier,cents,list_contains(referral_networks,network)
               from prices join providers using(county,provider_id) where county=? and code=?""", [c, code]).fetchall()
            if r[0] in latest)
        if not expected or expected != actual:
            raise ValueError(f"spot check {c} {code}")
    scan.file("README.md", card.read_bytes())
    def digest(path):
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    summary = dict(
        archive=digest(release / "WA.zip"),
        tables={f.name: digest(f) for f in up.glob("*.parquet")},
        plans=q("select year,count(*),count(distinct plan_id) from plans group by year order by year").fetchall(),
        prices=q("select count(*),sum(len(cents)),count(distinct code),count(distinct network) from prices").fetchone(),
        providers=q("select count(*) from providers").fetchone()[0],
        bytes={f.name: f.stat().st_size for f in sorted(up.glob("*.parquet"))},
        checks="passed", terms=len(scan.words))
    (out / "verify.json").write_text(json.dumps(summary, indent=1, default=str))
    print("PASS", json.dumps(summary, default=str), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:3])
