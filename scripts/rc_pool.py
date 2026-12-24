"""Build the homepage workplace supplement against the pinned Marketplace evidence."""

import gzip
import json
from pathlib import Path

from scripts.rc_lookup import ROOT
from scripts.rc_static import BASE, PAYERS, STATES, WEB, check, connect, save

STAGE = BASE.parent / "price-pool"
PUBLIC = STAGE / "public"
WORK = STAGE / "scratch"
KINDS = ["negotiated", "fee", "facility", "derived", "daily"]
CARE = Path("build/care-scoped")


def read(p):
    return json.loads(gzip.decompress(p.read_bytes()))


def prepare():
    check()
    WORK.mkdir(parents=True, exist_ok=False)
    PUBLIC.mkdir(exist_ok=False)
    codes = set(json.loads((CARE / "US/LABELS.json").read_bytes())["codes"])
    for k in PAYERS:
        cd, _, _, terms = read(WEB / "expanded" / k / "index.json.gz")
        codes.update(cd)
        with (WORK / k).open("w") as f:
            for fmt, basis, cls, *_ in terms:
                kind = {
                    "fee schedule": "fee",
                    "per diem": "daily",
                    "negotiated": "facility"
                    if cls == "institutional"
                    else "negotiated",
                }[basis]
                print(fmt, KINDS.index(kind), file=f)
    codes = ["all", *sorted(codes)]
    (WORK / "codes").write_text("\n".join(codes) + "\n")
    with connect() as db:
        db.execute(f"attach '{CARE.resolve()}/scratch.db' as prices (read_only)")
        pin = json.loads(Path("scripts/care_release.json").read_bytes())
        if (
            db.execute("select count(*) from prices.evidence").fetchone()[0]
            != pin["stats"]["total"]
        ):
            raise ValueError("Marketplace evidence changed")
        db.execute(
            "create temp table codes as select unnest(?::varchar[]) code, generate_subscripts(?::varchar[],1)-1 cid",
            [codes] * 2,
        )
        for state in STATES:
            print("Locations", state, flush=True)
            county = {}
            for k in PAYERS:
                folder = WEB / "expanded" / k / state
                rows = db.execute(f"""select provider,city,postal,min(county),count(distinct county)
                 from '{ROOT / k}/providers-{state}.parquet' group by provider,city,postal order by provider,city,postal""").fetchall()
                if [list(r[:3]) for r in rows] != read(
                    folder / "providers.json.gz"
                ) or any(r[4] != 1 for r in rows):
                    raise ValueError("Provider directory mismatch")
                county[k] = [r[3] for r in rows]
                (WORK / f"{state}-{k}").write_text("\n".join(county[k]) + "\n")
                # Store escaped display text separately from the numeric aggregation.
                (WORK / f"{state}-{k}.names").write_text(
                    "".join(
                        json.dumps(r[:3], separators=(",", ":")) + "\n" for r in rows
                    )
                )
            save(PUBLIC / f"{state}.json.gz", county)
        print("Marketplace", flush=True)
    export_market()
    metadata()


def export_market():
    codes = (WORK / "codes").read_text().splitlines()
    with connect() as db:
        db.execute(f"attach '{CARE.resolve()}/scratch.db' as prices (read_only)")
        db.execute(
            "create temp table codes as select unnest(?::varchar[]) code, generate_subscripts(?::varchar[],1)-1 cid",
            [codes] * 2,
        )
        for state in STATES:
            print("Market", state, flush=True)
            db.execute(f"""copy (select cid,list_position({KINDS},kind)-1 as typ,county,price
                from prices.evidence left join codes using(code) where state='{state}') to '{WORK}/{state}.tsv'
                (format csv,delimiter '\\t',header false)""")


def metadata():
    check()
    pilot = read(WEB / "index.json.gz")
    codes = {k: i for i, k in enumerate((WORK / "codes").read_text().splitlines())}
    (WORK / "states").write_text("\n".join(STATES) + "\n")
    for k in PAYERS:
        _, labels, files, _ = read(WEB / "expanded" / k / "index.json.gz")
        with (WORK / (k + ".labels")).open("w") as f:
            for label, group in zip(labels, files, strict=True):
                for file in group:
                    print(file[0], json.dumps(label), file=f)
    for state in STATES:
        dirs = read(WEB / state / "providers.json.gz")
        (WORK / f"{state}-pilot.names").write_text(
            "".join(json.dumps(r[:3], separators=(",", ":")) + "\n" for r in dirs)
        )
        with (WORK / f"{state}.pilot").open("w") as f:
            for path in sorted((WEB / state).glob("[0-9]*.json.gz")):
                cid = codes[path.name.split(".")[0]]
                for pid, mask, pos, cents in read(path):
                    print(
                        cid,
                        pid,
                        (mask & -mask).bit_length(),
                        int(dirs[pid][3]),
                        cents,
                        sep="\t",
                        file=f,
                    )
    (WORK / "pilot.labels").write_text(
        "".join(f"{i} {json.dumps(n)}\n" for i, n in enumerate(pilot["networks"], 1))
    )


if __name__ == "__main__":
    prepare()
