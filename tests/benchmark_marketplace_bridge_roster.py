"""Private directory matches at the level of clinician groups. No site inference."""

import json
import tempfile
from pathlib import Path

from tests.benchmark_marketplace_listing_evidence import h

B = h.OUT / "centene-bridge-i2u079bv"
PIN = "fd16737df22028a4e92ea0ea2a524894bebf362bf3c04b51a81e84c4ed6f2ec3"


def match(d, k, m, b, out):
    ref = m["evidence"]
    e = h.checked(Path(ref["folder"]) / "evidence.json", ref["sha256"])
    src = Path(e["source"])
    proof = h.checked(src / "evidence.json", b["projection"])
    directory = Path(e["directory"])
    meta = h.checked(directory / "evidence.json", e["directory_hash"])
    h.require(
        (meta["year"], meta["type"], meta["tier"]) == (2027, "INDIVIDUAL", "PREFERRED")
        and proof["inputs"]["digest"] == b["source"] == m["source"],
        "Mismatch",
    )
    for table, p, pin in [
        ("links", B / (k + ".parquet"), b["sha"]),
        ("people", src / "providers.parquet", proof["hashes"]["providers.parquet"]),
    ] + [
        (t, directory / (t + ".parquet"), meta["files"][t + ".parquet"])
        for t in ("memberships", "addresses")
    ]:
        h.require(h.hashfile(p) == pin, "Changed " + table)
        d.read_parquet(p).create_view(table)
    q = d.execute
    q("""create table groupset as select distinct provider_group_id,org,county,upper(trim(city)) city,provider_id
 from links where not in_alt""")
    q("""create table members as select distinct provider_group_id,'t'||replace(tin,'-','') as org,npi from people
 where tin_type='ein' and regexp_full_match(npi,'1[0-9]{9}')""")

    q(
        """create table local as select distinct m.provider_group_id,m.org,m.npi,g.county,g.provider_id,a.city,a.postal,a.street,a.suite,a.accepting,a.plan_set,a.as_of
 from addresses a join members m using(npi) join groupset g using(provider_group_id,org,city)
 where state=? and a.street<>'' and regexp_full_match(a.postal,'[0-9]{5}')""",
        [k[:2]],
    )
    path = out / (k + ".parquet")
    q(
        """copy (select distinct plan_id,county,provider_id,provider_group_id,org,npi,city,postal,street,suite,accepting,as_of
 from local join memberships using(plan_set)
 semi join (from links where not in_alt) using(plan_id,county,provider_id,provider_group_id,org)) to ? (format parquet,compression zstd)""",
        [str(path)],
    )
    return h.hashfile(path)


def main():
    panels = h.checked(h.BASE / "summary.json", h.PIN)
    data = h.checked(B / "review.json", PIN)
    with h.reservation(300_000_000):
        out = Path(
            tempfile.mkdtemp(prefix="bridge-roster-", dir=h.data_directory(h.OUT))
        )
        print(out, flush=True)
        pins = {}
        for k, b in data["panels"].items():
            if "skipped" in b:
                continue
            with h.duckdb.connect(config={**h.CONFIG, "memory_limit": "400MB"}) as d:
                pins[k] = match(d, k, panels[k], b, out)
        with h.duckdb.connect(config={**h.CONFIG, "memory_limit": "350MB"}) as d:
            totals = d.execute(
                """select count(*),count(distinct npi),count(distinct org),count(distinct(plan_id,county)),count(distinct(plan_id,county)) filter(accepting='accepting') from read_parquet(?)""",
                [str(out / "*.parquet")],
            ).fetchone()
        (out / "review.json").write_text(
            json.dumps(
                {"parent": PIN, "panels": pins, "totals": totals, "credit": 0}, indent=2
            )
        )
        print(totals)


if __name__ == "__main__":
    main()
