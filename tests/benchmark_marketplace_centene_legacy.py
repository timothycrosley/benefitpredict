"""Locate prior price evidence by name and cents, without assigning a billing identity."""

import json
import tempfile
from pathlib import Path

from scripts.marketplace_admission_originals import LOSS, PINS
from tests.benchmark_marketplace_listing_evidence import h
from tests.benchmark_marketplace_production import BROAD, RECEIPTS, WEB, verify


def panel(d, k, m, states):
    st = k[:2]
    q = d.execute
    ref = m["evidence"]
    e = h.checked(Path(ref["folder"]) / "evidence.json", ref["sha256"])
    src = Path(e["source"])
    parent = src / "evidence.json"
    raw = json.loads(parent.read_bytes())
    h.require(
        raw["inputs"]["digest"] == m["source"] == src.name == e["sha256"]
        and (
            e["network"] == m["network"]
            or (
                k in ("IL-dac", "NJ", "NV", "PA")
                and m["network"].endswith(":" + e["network"] + ":2027")
            )
        ),
        "Source mismatch",
    )
    entry, digest = json.loads((RECEIPTS / "audit" / st).read_bytes())
    h.require(entry == states[st], "Receipt drift")
    pins = h.checked(BROAD / "public" / st / "snapshot.json", digest)["sha256"]
    for name in ["prices", "providers", "plans"]:
        f = name + ".parquet"
        d.read_parquet(verify(BROAD / "release" / st / f, pins[f])).create_view(
            "pub_" + name
        )
    for name in ("rates", "providers", "rate_providers"):
        f = name + ".parquet"
        d.read_parquet(verify(src / f, raw["hashes"][f])).create_view(name)
    alt = k + ".parquet"
    idx = h.checked(h.INDEX / "report.json", h.INDEX_PIN)[k]
    d.read_parquet(verify(h.INDEX / alt, idx["sha"])).create_view("alt")
    q(
        """create table target as select distinct plan_id,county,network from pub_plans
 semi join (select plan plan_id,county from read_csv(?,all_varchar=true) where reason='centene') using(plan_id,county)
 where year=2027 and network=?""",
        [str(LOSS), m["network"]],
    )
    q("""create macro norm(s) as regexp_replace(upper(s),'[^A-Z0-9]','','g')""")

    q(
        """create temp table old as select distinct county,code,norm(provider) labelname,p.cents[1] cents
 from pub_prices p join pub_providers using(provider_id,county) semi join target using(network,county)
 where sources=[?] and basis='negotiated' and scope='single network' and modifier='' and len(p.cents)=1
 and p.snapshot=cast(? as date)""",
        [m["source"], raw["inputs"]["date"]],
    )
    q("""create temp table typed as
 select distinct billing_code code,round(negotiated_rate*100)::bigint cents, provider_group_id
 from rates join rate_providers using(rate_group_id)
 where setting in ('outpatient','both') and billing_class='professional'
 and modifiers='' and negotiated_type='negotiated' and negotiation_arrangement='ffs'
 and billing_code_type in ('CPT','HCPCS') and negotiated_rate>0 and isfinite(negotiated_rate)
 and abs(negotiated_rate*100-round(negotiated_rate*100))<0.000001
 and list_contains(string_split(service_codes,','),'11') and try_strptime(expiration_date,['%m/%d/%Y','%Y-%m-%d'])>=date '2027-01-01'""")
    h.require(
        q("select count(*) from typed").fetchone()[0] > 0,
        "Empty office projection " + k,
    )
    q("""create temp table bill as
 select distinct provider_group_id,norm(business_name) labelname from providers
 where tin_type='ein' and length(norm(business_name))>3""")
    return {
        "parent": h.hashfile(parent),
        "source": m["source"],
        "rows": q("""with matches as
 (select distinct code,cents,labelname from typed join bill using(provider_group_id) semi join old using(code,cents,labelname)),
 checks as (select county,count(*) n,countif(t.code is not null) priced,countif(b.code is not null) named
 from old left join (select distinct code,cents from typed) t using(code,cents)
 left join matches b using(code,cents,labelname) group by county)
 select plan_id,county,n,priced,named,a.plan_id is not null
 from target left join checks using(county) left join (select distinct plan_id,county from alt) a using(plan_id,county)
 order by all""").fetchall(),
    }


def main():
    states = h.checked(RECEIPTS / "r2/bundle.json", WEB)["states"]
    verify(LOSS, PINS[0])
    panels = h.checked(h.BASE / "summary.json", h.PIN)
    data = {}
    with h.reservation(10_000_000):
        for k, m in sorted(panels.items()):
            with h.duckdb.connect(config={**h.CONFIG, "memory_limit": "420MB"}) as d:
                data[k] = panel(d, k, m, states)
        rows = [r for val in data.values() for r in val["rows"]]
        h.require(len(rows) == len({tuple(r[:2]) for r in rows}), "Duplicate listing")
        totals = {}
        for name, items in [("all", rows), ("no_alt", [r for r in rows if not r[-1]])]:
            totals[name] = [
                len(items),
                *[sum(bool(r[i]) for r in items) for i in range(2, 5)],
            ]
        out = Path(
            tempfile.mkdtemp(prefix="centene-legacy-", dir=h.data_directory(h.OUT))
        )
        report = {
            "columns": [
                "plan",
                "county",
                "released",
                "same_code_cents",
                "same_code_cents_label",
                "alternative_index",
            ],
            "panels": data,
            "listing_totals": totals,
            "credit": 0,
        }
        (out / "review.json").write_text(json.dumps(report, indent=2))
        print(out, totals)


if __name__ == "__main__":
    main()
