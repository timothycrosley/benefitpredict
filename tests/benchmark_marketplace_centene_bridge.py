"""Keep historical biller evidence for lost listings separate from eligibility."""

import json
import tempfile
from pathlib import Path

from scripts.marketplace_ambetter_ky_expand import network_match
from scripts.wa_storage import ROOT
from tests.benchmark_marketplace_centene_legacy import (
    LOSS,
    PINS,
    RECEIPTS,
    WEB,
    h,
    panel,
    verify,
)


def audit(d, k, m, states, out):
    legacy = panel(d, k, m, states)
    if not legacy["rows"]:
        return {"skipped": "no common listings"}
    ref = m["evidence"]
    folder = Path(ref["folder"])
    e = h.checked(folder / "evidence.json", ref["sha256"])
    src = Path(e["source"])
    raw = h.checked(src / "evidence.json", legacy["parent"])
    name = k.removesuffix("-sites").removesuffix("-dac")
    labels = h.checked(src / "groups.json", raw["hashes"]["groups.json"])
    ids = [int(i) for i, v in labels.items() if network_match(name, v)]
    h.require(ids, "No network " + k)
    d.read_parquet(
        verify(folder / "identity_map.parquet", e["files"]["identity_map.parquet"])
    ).create_view("imap")
    broad = ROOT / "compact/broad-20261223/prices" / m["source"]
    files = [broad / "providers.jsonl", broad / "rates.tsv.gz"]
    pins = [h.hashfile(p) for p in files]
    q = d.execute
    q(
        """create table broad as select county,city,org,practice,id,code,role,cents
 from read_json(?,format='newline_delimited',columns={id:'INTEGER',county:'VARCHAR',org:'VARCHAR',practice:'VARCHAR',city:'VARCHAR'})
 join read_csv(?,auto_detect=false,header=false,delim='\t',quote='',escape='',columns={'id':'INTEGER','code':'VARCHAR','role':'VARCHAR','modifier':'VARCHAR','basis':'VARCHAR','cents':'BIGINT'}) using(id)
 semi join target using(county)
 where basis='negotiated' and modifier is null""",
        [str(f) for f in files],
    )
    h.require(pins == [h.hashfile(p) for p in files], "Broad drift")

    q(
        """create table released as with prior as (
 select distinct p.provider_id,county,provider,city,role,code,p.cents[1] cents
 from pub_prices p join pub_providers using(county,provider_id) semi join target using(network,county)
 where sources=[?] and basis='negotiated' and scope='single network' and modifier='' and len(p.cents)=1 and p.snapshot=cast(? as date))
 select distinct prior.*,org,id from prior join (from imap qualify count(distinct org) over(partition by county,city,provider)=1) using(county,city,provider) join broad using(county,city,org,code,role,cents)
 where norm(practice)=norm(provider)""",
        [m["source"], raw["inputs"]["date"]],
    )
    q(
        """create table linked as select r.*,t.provider_group_id,count(distinct p.npi) as members
 from released r join typed t using(code,cents)
 join providers p on t.provider_group_id=p.provider_group_id and r.org='t'||replace(p.tin,'-','')
 where p.tin_type='ein' and regexp_full_match(r.org,'t[0-9]{9}') and r.org!='t000000000'
 and norm(r.provider)=norm(p.business_name) and length(norm(r.provider))>3
 and t.provider_group_id in (select unnest(?)) group by all""",
        [ids],
    )
    rules = [
        (c, r)
        for (c,) in q("select distinct code from linked").fetchall()
        for r, mod, places in h.wa.rules("CPT" if c.isdigit() else "HCPCS", c)
        if not mod and "11" in places
    ]
    q("create table rules(code varchar,role varchar)")
    if rules:
        d.executemany("insert into rules values(?,?)", rules)

    p = out / (k + ".parquet")
    q(
        """copy (select l.*,t.plan_id,t.network,a.plan_id is not null in_alt from linked l
 semi join rules using(code,role) join target t using(county)
 left join (select distinct plan_id,county from alt) a using(plan_id,county))
 to ? (format parquet,compression zstd)""",
        [str(p)],
    )
    return {
        "source": m["source"],
        "compact": pins,
        "projection": legacy["parent"],
        "sha": h.hashfile(p),
    }


def main():
    states = h.checked(RECEIPTS / "r2/bundle.json", WEB)["states"]
    verify(LOSS, PINS[0])
    panels = h.checked(h.BASE / "summary.json", h.PIN)
    data = {}
    with h.reservation(400_000_000):
        out = Path(
            tempfile.mkdtemp(prefix="centene-bridge-", dir=h.data_directory(h.OUT))
        )
        print(out, flush=True)
        for k, m in sorted(panels.items()):
            with h.duckdb.connect(config={**h.CONFIG, "memory_limit": "520MB"}) as d:
                data[k] = audit(d, k, m, states, out)
        with h.duckdb.connect(config={**h.CONFIG, "memory_limit": "350MB"}) as d:
            totals = d.execute(
                """select in_alt,count(distinct(plan_id,county)),count(distinct(plan_id,county,code)),count(distinct org) from read_parquet(?) group by all""",
                [str(out / "*.parquet")],
            ).fetchall()
        (out / "review.json").write_text(
            json.dumps({"panels": data, "totals": totals, "credit": 0}, indent=2)
        )
        print(totals)


if __name__ == "__main__":
    main()
