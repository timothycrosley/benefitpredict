"""Build local-only workplace objects from the compact national snapshot."""

import argparse
import gzip
import hashlib
import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

from scripts.rc_lookup import ROOT, STATES, catalog, payload
from scripts.rc_providers import check, connect

BASE = ROOT.parents[1] / "static-workplace"
WEB = BASE / "r2/us/workplace/data"
PAYERS = ["cigna", "uhc", "bcbs", "aetna"]


def save(path, value):
    path.write_bytes(
        gzip.compress(
            json.dumps(value, separators=(",", ":")).encode(), compresslevel=6, mtime=0
        )
    )


def export(k):
    check()
    src = ROOT / k
    out = WEB / "expanded" / k
    tmp = BASE / "work" / k
    tmp.mkdir(parents=True, exist_ok=False)
    out.mkdir(parents=True, exist_ok=False)
    codes, products = catalog(k)
    print("Export", k, len(codes), flush=True)
    (tmp / "codes").write_text("\n".join(codes) + "\n")
    (tmp / "states").write_text("\n".join(STATES) + "\n")
    with connect() as db:

        def rows(q):
            return db.execute(q).fetchall()

        def dump(name, q):
            print(k, name, flush=True)
            db.execute(
                f"""copy ({q}) to '{tmp / name}' (format csv,delimiter '\\t',header false)"""
            )

        terms = rows(
            f"select fmt,basis,cls,setting,mods,pos from '{src}/formats.parquet' order by fmt"
        )
        save(
            out / "index.json.gz",
            [list(codes), list(products), list(products.values()), terms],
        )
        for state in STATES:
            folder = out / state
            folder.mkdir(exist_ok=True)
            db.execute(f"""create or replace temp table offices as select
              dense_rank() over(order by provider,city,postal)::int-1 pid,
              provider,city,postal,roles,pgs from '{src}/providers-{state}.parquet' """)
            save(
                folder / "providers.json.gz",
                rows(
                    "select provider,city,postal from offices group by pid,provider,city,postal order by pid"
                ),
            )
            dump(state, "select unnest(pgs),pid,roles from offices")
        dump("lists", f"select lid,pg from '{src}/lists.parquet'")
        dump("sets", f"select sid,unnest(lids) from '{src}/sets-*.parquet'")
        dump(
            "members",
            f"""select nid,{"hex(mask)" if k == "aetna" else "net"} from '{src}/members.parquet'""",
        )
        db.execute(
            "create temp table labels as select unnest(?::varchar[]) code,generate_subscripts(?::varchar[],1)-1 idx",
            [list(codes)] * 2,
        )
        dump(
            "rates",
            f"""select idx,sid,nid,fmt,cents,roles from '{src}/part-*.parquet' left join labels using(code)""",
        )
    (tmp / "ready").touch()


def reference():
    # Independent DuckDB queries for the browser regression test.
    folder = BASE / "work" / "reference"
    folder.mkdir(parents=True, exist_ok=True)
    for payer, network, state in [
        ("cigna", "NATIONAL OAP", "WA"),
        ("bcbs", "Premera Blue Cross (BlueCard)", "WA"),
        ("aetna", "Aetna Choice POS II", "TX"),
        ("uhc", "UnitedHealthcare Choice Plus", "NY"),
    ]:
        _, products = catalog(payer)
        for code in ("99213", "80053", "MS-DRG-470", "J1100"):
            if code in catalog(payer)[0]:
                print(payer, state, code, flush=True)
                (folder / f"{payer}-{state}-{code}.json.gz").write_bytes(
                    payload(payer, state, code, list(products).index(network))
                )


def verify(k):
    folder = WEB / "expanded" / k

    counts = json.loads((ROOT / k / "report.json").read_bytes())["99213"]

    def audit(state):
        result = json.loads(
            subprocess.check_output(["node", "scripts/rc_verify.mjs", folder, state])
        )
        if result["matched"] != counts[state] or not counts[state]:
            raise ValueError(f"99213 office mismatch in {k} {state}")
        return result

    objects = {}
    rows = 0
    with ThreadPoolExecutor(10) as pool:
        for result in pool.map(audit, STATES):
            objects.update(result["objects"])
            rows += result["rows"]
    print(k, len(objects), rows, sum(o[0] for o in objects.values()), flush=True)
    (BASE / f"{k}.json").write_text(
        json.dumps({"objects": objects, "rows": rows}, sort_keys=True)
    )


def report():
    objects = {}
    actual = set()
    totals = {}
    counts = {}
    for k in PAYERS:
        obj = json.loads((BASE / f"{k}.json").read_text())["objects"]
        totals[k] = sum(o[0] for o in obj.values())
        objects.update({f"expanded/{k}/{p}": o for p, o in obj.items()})
        codes = set()
        for state in STATES:
            codes.update(
                json.loads(
                    gzip.decompress(
                        (WEB / "expanded" / k / state / "index.json.gz").read_bytes()
                    )
                )
            )
        if codes != set(catalog(k)[0]):
            raise ValueError(f"Code coverage mismatch for {k}")
        counts[k] = len(codes)
        actual.update(codes)
    pilot = BASE.parent / "us-workplace/candidate/web"
    totals["pilot"] = 0
    for file in pilot.rglob("*.json.gz"):
        rel = file.relative_to(pilot)
        raw = (WEB / rel).read_bytes()
        if raw != file.read_bytes():
            raise ValueError(rel)
        data = gzip.decompress(raw)
        json.loads(data)
        objects[str(rel)] = [len(raw), len(data), hashlib.sha256(raw).hexdigest()]
        totals["pilot"] += len(raw)
    if {str(p.relative_to(WEB)) for p in WEB.rglob("*") if p.is_file()} != set(objects):
        raise ValueError("Unexpected files in package")
    summary = json.loads((ROOT / "summary.json").read_bytes())
    stats = {
        "marketplace": summary["marketplace"],
        "overlap": len(actual - set(summary["extra"])),
        "objects": len(objects),
        "bytes": sum(totals.values()),
        "by_payer": totals,
        "uncompressed": sum(o[1] for o in objects.values()),
        "largest": max((o[0], name) for name, o in objects.items()),
        "codes": len(actual),
        "by_codes": counts,
    }
    print(json.dumps(stats, indent=2))
    (BASE / "report.json").write_text(json.dumps(stats, indent=2))
    (BASE / "SHA256SUMS").write_text(
        "".join(
            f"{o[2]}  r2/us/workplace/data/{name}\n"
            for name, o in sorted(objects.items())
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["export", "pack", "pilot", "reference", "verify", "report"]
    )
    parser.add_argument("payer", nargs="?", choices=PAYERS)
    args = parser.parse_args()
    check()
    if BASE.resolve() != BASE or WEB.resolve() != WEB:
        raise RuntimeError("Unexpected static build path")
    if args.action == "pilot":
        shutil.copytree(
            BASE.parent / "us-workplace/candidate/web", WEB, dirs_exist_ok=True
        )
    elif args.action == "reference":
        reference()
    elif args.action == "report":
        report()
    elif not args.payer:
        parser.error("Specify a payer")
    elif args.action == "verify":
        verify(args.payer)
    elif args.action == "export":
        export(args.payer)
    else:
        tmp = BASE / "work" / args.payer
        if not (tmp / "ready").exists():
            raise ValueError("Run export first")
        if any((WEB / "expanded" / args.payer).glob("*/part-*.json.gz")):
            raise ValueError("Use a fresh candidate directory")
        subprocess.run(
            [
                str(BASE / "pack"),
                str(tmp),
                str(WEB / "expanded" / args.payer),
                args.payer,
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
