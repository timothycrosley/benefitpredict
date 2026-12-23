"""Local December packages. Each bit identifies a specific file and its content."""

import argparse
import gzip
import hashlib
import json
from collections import defaultdict

from scripts.rc_december import BLUE, LABELS, ROOT, check, direct, read
from scripts.rc_employers import employer_id, group_record
from scripts.rc_providers import OPTIONS, connect, emit, obj
from scripts.rc_verify import verify

OUT = ROOT / "candidate"
HF = OUT / "hf"
WEB = OUT / "web"
PAYERS = ("bcbs", "anthem", "uhc")


def product(name):
    if name in BLUE:
        return (
            "Regence BlueShield BlueCard PPO"
            if name == BLUE[-1]
            else f"Premera Washington BlueCard PPO · part {BLUE.index(name) + 1}/4"
        )
    if name.startswith("2026-12-02"):
        return LABELS[name.split("_")[1]]
    return " ".join(
        name.split("Administrator_")[-1]
        .split("_in-network")[0]
        .replace("_", " ")
        .replace("-", " ")
        .split()
    )


def pack(key):
    check()
    payer = key + "-dec"
    folder = OUT / payer
    hf = HF / payer
    for path in (folder, hf):
        path.mkdir(exist_ok=True, parents=True)
    (folder / "verified").unlink(missing_ok=True)
    names = (
        BLUE
        if key == "anthem"
        else sorted({url.split("/")[-1] for k, url, *_ in direct() if k == key})
    )
    paths = []
    nets = []
    size = 0
    for i, name in enumerate(names):
        work = ROOT / "screen" / name
        if not (work / "done").exists():
            raise ValueError(name)
        audit = read(ROOT / "norm" / name / "audit.json")
        size += audit["bytes"]
        if not (work / "keep.parquet").exists():
            continue
        paths.append(str(work / "keep.parquet"))
        sid = hashlib.sha256((name + " " + audit["sha256"]).encode()).digest()
        nets.append((i, sid, product(name) + " · " + audit["last_updated_on"], [name]))
    with connect() as db:
        db.execute(
            "create table networks(net int, network_id blob,product varchar,file_names varchar[])"
        )
        db.executemany("insert into networks values (?,?,?,?)", nets)
        db.execute(
            """create table screened as select code,county,label,city,locations,typ as basis,who as role,
            coalesce(nullif(mode,''),'-') as modifier,cents,n.net as bit_id from read_parquet(?,filename=true) k
            join networks n on split_part(filename,'/',-2)=n.file_names[1]""",
            [paths],
        )
        expected = db.execute("select count(*) from screened").fetchone()[0]
        db.execute(f"""create table directory as select row_number() over(order by county,label,city)::int pid,*
            from (select county,label,city,max(locations) offices from screened group by all);
            create table priced as select code,pid,basis,role,modifier,cents,lower(hex(bit_or(1::bigint << bit_id))) mask
            from screened join directory using(county,label,city) group by all;
            drop table screened;
            create table routes as select row_number() over(order by mask)::int as route, mask
            from (select distinct mask from priced);
            copy (select pid provider_id,county,label provider,city,offices from directory order by pid)
            to '{hf}/providers.parquet' {OPTIONS};
            copy (select code,route,county,pid provider_id,basis,role,modifier,cents from priced
            join routes using(mask) join directory using(pid) order by code,route,county,pid,basis,role,modifier)
            to '{hf}/prices.parquet' {OPTIONS};
            copy (from routes order by route) to '{hf}/routes.parquet' {OPTIONS}""")
        emit(db, folder, hf, WEB / payer, size, True)
        report, _ = verify(db, payer, OUT, HF, WEB)
        if expected != report["logical"]:
            raise ValueError((expected, report))
        (folder / "verified").write_text(str(expected))


def blue_files(mirrors, verified):
    linked = set()
    for host, names in mirrors.items():
        confirmed = set(verified.get(host, ())).intersection(names)
        if set(BLUE[:4]) <= confirmed:
            linked.update(BLUE[:4])
        if BLUE[-1] in confirmed:
            linked.add(BLUE[-1])
    return sorted(linked)


def blue_plans():
    verified = read(ROOT / "verified.json")
    with gzip.open(ROOT / "blue.jsonl.gz") as f:
        for sponsor, label, ein, mirrors in map(json.loads, f):
            yield sponsor, label, ein, blue_files(mirrors, verified)


def direct_plans(key):
    metadata = {
        (r["fileName"], employer_id(p["planId"]), p["planName"])
        for r in read(ROOT / "premera.json")["files"]
        if "_ffs_" in r["fileName"]
        for p in r["reportingPlans"]
        if p["planIdType"] == "ein" and p["planMarketType"] == "group"
    }
    records = defaultdict(set)
    for k, url, size, plans, index, date in direct():
        if key != k:
            continue
        if date != {"bcbs": "2026-12-02", "uhc": "2027-01-01"}[key]:
            raise ValueError(index)
        name = url.split("/")[-1]
        for plan in plans:
            for sponsor, label, ein, _ in group_record(plan, {}):
                if not sponsor or not label or not ein:
                    continue
                if k == "bcbs" and (name, ein, label) not in metadata:
                    raise ValueError(index)
                records[index, sponsor, label, ein].add(name)
    for (_, sponsor, label, ein), names in records.items():
        yield sponsor, label, ein, sorted(names)


def link(records, networks):
    ids = [row[1] for row in networks]
    by_name = {row[3]: i for i, row in enumerate(networks)}
    if len(by_name) != len(ids) or len(set(ids)) != len(ids):
        raise ValueError("Source collision")
    result = set()
    for sponsor, label, ein, names in records:
        sources = tuple(sorted({by_name[name] for name in names if name in by_name}))
        if sources and sponsor and label and employer_id(ein):
            result.add(
                (
                    " ".join(sponsor.split()),
                    " ".join(label.split()),
                    employer_id(ein)[-4:],
                    sources,
                )
            )
    if not result:
        raise ValueError("No linked records")
    return [ids, [[s, n, e, list(indices)] for s, n, e, indices in sorted(result)]]


def catalog():
    check()
    data = read(ROOT.parent / "employers/plans.json.gz")
    for key in PAYERS:
        payer = key + "-dec"
        if not (OUT / payer / "verified").exists():
            raise ValueError(payer)
        nets = read(WEB / payer / "networks.json.gz")
        for _, sid, _, name in nets:
            audit = read(ROOT / "norm" / name / "audit.json")
            expected = hashlib.sha256(
                (name + " " + audit["sha256"]).encode()
            ).hexdigest()
            if sid.lower() != expected:
                raise ValueError(f"Stale file mapping for {name}")
        records = blue_plans() if key == "anthem" else direct_plans(key)
        ids, rows = data[payer] = link(records, nets)
        print(
            payer,
            len(rows),
            len({r[0] for r in rows}),
            len({idx for r in rows for idx in r[3]}),
            len(ids),
        )
    obj(OUT / "pending.gz", data)
    (OUT / "pending.gz").replace(OUT / "plans.json.gz")
    print("Merged index bytes", (OUT / "plans.json.gz").stat().st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=(*PAYERS, "catalog"))
    action = parser.parse_args().action
    if action == "catalog":
        catalog()
    else:
        pack(action)
