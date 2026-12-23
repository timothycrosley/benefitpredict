"""Local evidence for common-service coverage. Never establishes a plan's network."""

import json
import re
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from scripts import wa_lookup as wa
from scripts.national_batch import OUT, queue, read
from scripts.national_registry import REG
from scripts.wa_storage import ROOT, data_directory, reservation

BASE = ROOT / "compact/national-screen-20261220"


def screen(db, state, source, dest):
    codes = sorted(c for c in wa.ALLCAT if re.fullmatch("[0-9]{5}|[A-CE-Z][0-9]{4}", c))
    db.execute(
        """create or replace temp table prices as
      select rate_group_id,billing_code code, billing_class, modifiers, service_codes,
             round(negotiated_rate*100)::bigint as cents
      from read_parquet(?) where billing_code in (from unnest(?))
      and upper(billing_code_type) in ('CPT','HCPCS','HCPCS/CPT','CPT/HCPCS')
      and lower(negotiated_type)='negotiated' and isfinite(negotiated_rate)
      and negotiated_rate between 0.20 and 10000000
      and billing_class in ('professional','institutional')""",
        [str(source / "rates.parquet"), codes],
    )
    choices = []
    for code, mods, pos in db.execute(
        "select distinct code, modifiers, service_codes from prices"
    ).fetchall():
        for who, mode, places in wa.rules("CPT" if code.isdigit() else "HCPCS", code):
            score = wa.web._modifier_rank(mods or "", mode)
            if score is not None and wa.web._pos_ok(pos or "", places):
                choices.append((code, mods, pos, who, mode, score))
    db.execute(
        "create or replace temp table choices(code varchar, modifiers varchar, service_codes varchar, specialty varchar, mode varchar, rank integer)"
    )
    if choices:
        db.executemany("insert into choices values (?,?,?,?,?,?)", choices)
    db.execute(
        """create or replace temp table eligible as
       select distinct provider_group_id,code,specialty,mode,rank,billing_class,cents
       from prices join choices using(code,modifiers,service_codes)
       join read_parquet(?) using(rate_group_id)""",
        [str(source / "rate_providers.parquet")],
    )
    db.execute(
        """create or replace temp table local_providers as
       select distinct provider_group_id,npi,county,city,tax,kind,
              nullif(trim(business_name),'') as practice
       from read_parquet(?) p join read_parquet(?) r using(npi)
       semi join eligible using(provider_group_id)
       where r.state=? and county is not null and tax is not null""",
        [str(source / "providers.parquet"), str(REG / "registry.parquet"), state],
    )
    db.execute("""create or replace temp table matches(
       provider_group_id bigint, specialty varchar, county varchar, city varchar,
       practice varchar, weight integer)""")
    for (who,) in db.execute("select distinct specialty from eligible").fetchall():
        taxonomy = wa.web._taxonomy_sql(who, "tax")
        db.execute(
            f"""insert into matches
           select provider_group_id,?,county,city,practice,
                  least(50,count(distinct npi) filter(where {taxonomy}))
           from local_providers where practice is not null
           group by all having count(distinct npi) filter(where {taxonomy}) >= 3
           or (count(distinct npi) filter(where {taxonomy}) >= 0.20*count(distinct npi)
              and (? not in ('imaging','mammo') or bool_or(kind='2' and {taxonomy})))""",
            [who, who],
        )
    # Retain group-level evidence and every distinct amount for review.
    # A group is scoped to this source only and cannot identify a plan.
    db.execute(
        """copy (select distinct code,county,city,practice,provider_group_id,
           specialty,mode,billing_class,rank,cents,weight
           from eligible join matches using(provider_group_id,specialty)
           order by code,county,provider_group_id)
           to ? (format parquet, compression zstd)""",
        [str(dest)],
    )
    return db.execute(
        "select count(*),count(distinct code),count(distinct county) from read_parquet(?)",
        [str(dest)],
    ).fetchone()


def main():
    with reservation(120_000_000_000, packaging=True):
        data_directory(BASE)
        if not (REG / "registry.parquet").exists():
            raise FileNotFoundError(REG)
        available = {h for _, h, _, _ in queue() if (OUT / h / "meta.json").exists()}
        by_state = {}
        for v in json.loads(Path("build/pricecheck19/meta.json").read_bytes()).values():
            by_state.setdefault(v[0], set()).update(available.intersection(v[6]))
        for row in read("expansion/route-files"):
            if row["sha256"] in available:
                by_state.setdefault(row["hios_id"][5:7], set()).add(row["sha256"])
        with (
            TemporaryDirectory(dir=BASE) as tmp,
            duckdb.connect(
                config={
                    "threads": 4,
                    "memory_limit": "10GB",
                    "temp_directory": tmp,
                    "max_temp_directory_size": "50GB",
                }
            ) as db,
        ):
            weights = Counter()
            for row in read("parity20/filings-2027"):
                weights[row["state"]] += int(row["projected_member_months"])
            for state, _ in weights.most_common():
                for h in sorted(by_state.get(state, ())):
                    dest = BASE / state / (h + ".parquet")
                    if dest.exists():
                        continue
                    dest.parent.mkdir(exist_ok=True)
                    part = Path(tmp) / (h + ".parquet")
                    counts = screen(db, state, OUT / h, part)
                    part.replace(dest)
                    print(state, h, *counts, flush=True)


if __name__ == "__main__":
    main()
