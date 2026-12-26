"""Bounded review of already withheld Indiana service keys. Never admits prices."""

import gzip
import hashlib
import json
import os
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.marketplace_alternative_coverage import INDEX, PIN
from scripts.marketplace_alternative_index import OUT, RAW, RAW_PIN, checked
from scripts.marketplace_ambetter_distance import PROJECTED
from scripts.marketplace_bcbstx_distance import name
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

LOSS = OUT / "alternative-losses-ovvbg3m6"
LOSS_PIN = "39caec41a94a0db756049fc7bfb0d70817d8ca38a87d2cb1eb37d78c39d64e90"


def scopes(path, pin):
    signatures = defaultdict(lambda: defaultdict(set))
    counts = Counter()
    digest = hashlib.sha256()
    require(path.stat().st_size == 47679221, "Proof size drift")
    with path.open("rb") as stream:
        for line in stream:
            digest.update(line)
            w = json.loads(line)
            counts[w["status"]] += 1
            if w["status"] != "active":
                continue
            panel, code, npi, org, place = w["scope"]
            p = w["terms"]
            require(
                panel == "IN"
                and place in p["service_code"]
                and p["billing_class"] == "professional"
                and not p.get("billing_code_modifier")
                and not p.get("additional_information")
                and not w["rate_extensions"]
                and p["negotiated_type"] == "negotiated"
                and w["arrangement"] == "ffs",
                "Scope drift",
            )
            value = Decimal(str(p["negotiated_rate"])) * 100
            require(value == int(value) and value > 0, "Non-cent amount")
            sig = (
                w["type"],
                str(w["version"]),
                p["setting"],
                p["expiration_date"],
                tuple(sorted(p["service_code"])),
            )
            signatures[code, npi, org, place][sig].add(int(value))
    require(digest.hexdigest() == pin, "Untrusted proof")
    return counts, signatures


def run():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with (
        reservation(2_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "125MB",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        panel = checked(INDEX / "report.json", PIN)["IN"]
        loss = checked(LOSS / "summary.json", LOSS_PIN)
        proof = checked(RAW / "summary.json", RAW_PIN)[panel["source"]]
        require(proof["proof"] == panel["raw"], "Unmatched proof")
        for view, path, pin in (
            ("held", INDEX / "IN.parquet", panel["sha"]),
            ("loss", LOSS / "crosswalk.parquet", loss["sha256"]),
        ):
            require(
                path.stat().st_size < 600_000 and hashfile(path) == pin,
                "Projection drift",
            )
            d.read_parquet(str(path)).create_view(view)
        path = root / "reports/national-discovery" / PROJECTED[0] / "data.json.gz"
        require(
            path.stat().st_size < 550_000 and hashfile(path) == PROJECTED[1],
            "DAC projection drift",
        )
        dac = defaultdict(set)
        for n, org, state, postal, city, addr, suite in json.loads(
            gzip.decompress(path.read_bytes())
        )["rows"]:
            if state == "IN":
                dac[n, city].add(org)
        counts, sig = scopes(RAW / (panel["source"] + ".jsonl"), panel["raw"])
        q = d.execute
        q(
            """create temp table detail(code varchar,npi varchar,org varchar,pos varchar,all_cents bigint[],same_terms bool,scope_types int,scopes varchar)"""
        )
        rows = []
        for key, groups in sig.items():
            amounts = set().union(*groups.values())
            details = [[list(k), sorted(v)] for k, v in sorted(groups.items())]
            rows.append(
                (
                    *key,
                    sorted(amounts),
                    any(len(v) > 1 for v in groups.values()),
                    len(groups),
                    json.dumps(details),
                )
            )
        d.executemany("insert into detail values (?,?,?,?,?,?,?,?)", rows)
        q("""create temp table checks as
            select distinct h.plan_id,h.county,h.provider,h.city,h.code,h.role,h.npi,h.org,h.pos,h.raw_cents,
             h.status,h.role_place,h.network_labels,x.all_cents,x.same_terms,x.scope_types,x.scopes,
             l.narrow,l.new_units,l.was_lost
             from held h left join detail x using(code,npi,org,pos)
             left join loss l on h.plan_id=l.plan and h.county=l.county and h.code=l.code and h.network=l.network and l.panel='Centene'
             where h.snapshot is not null and h.unknown=0""")
        require(
            not q(
                "select 1 from checks where all_cents is distinct from raw_cents limit 1"
            ).fetchone(),
            "Raw mismatch",
        )
        d.execute(
            "create temp table addresses(npi varchar,provider varchar,city varchar,dac_name_city bool,dac_city bool)"
        )
        d.executemany(
            "insert into addresses values(?,?,?,?,?)",
            [
                (n, provider, city, name(provider) in dac[n, city], bool(dac[n, city]))
                for n, provider, city in q(
                    "select distinct npi,provider,city from checks"
                ).fetchall()
            ],
        )
        q("""create temp table scoped as select * from checks join addresses using(npi,provider,city)
             where was_lost and role_place and status='multiple observed amounts'""")
        q("""create temp table results as select plan_id,county,code,narrow,new_units,
               bool_and(same_terms) all_same_conflict,bool_or(same_terms) any_same_conflict,
               bool_or(dac_name_city) dac_name_city,bool_or(dac_city) dac_city,
               bool_or(not same_terms and dac_name_city) different_dac
             from scoped group by all""")
        require(
            q(
                "select count(*),count(distinct(plan_id,county,code)) from results"
            ).fetchone()
            == (4086, 4086),
            "Missing production loss",
        )
        summary = {
            "source": panel,
            "index": PIN,
            "loss": LOSS_PIN,
            "proof": RAW_PIN,
            "dac": PROJECTED[1],
            "terms": dict(counts),
            "credit": 0,
            "scope": "Names and city are diagnostic only. Competing rates sharing all observed office terms remain unresolved. No price or site inference.",
        }
        for tag, predicate in {
            "total": "true",
            "same_terms_all": "all_same_conflict",
            "different_option": "not all_same_conflict",
            "different_dac": "different_dac",
            "any_dac": "dac_city",
            "name_and_city": "dac_name_city",
            "narrow": "narrow",
            "empty": "new_units=0",
        }.items():
            summary[tag] = q(
                "select count(*),count(distinct(plan_id,county)),count(distinct county),countif(code='99213') from results where "
                + predicate
            ).fetchone()
        summary["identity"] = q(
            "select distinct county,code,dac_city,dac_name_city,was_lost from checks join addresses using(npi,provider,city) where status='billing identity only'"
        ).fetchall()
        summary["split"] = q(
            "select pos,role,same_terms,count(distinct (code,npi,org,pos)),count(distinct(plan_id,county,code)) from scoped group by all order by 5 desc"
        ).fetchall()
        out = Path(
            tempfile.mkdtemp(prefix="in-centene-terms-", dir=data_directory(OUT))
        )
        for table in ["detail", "results"]:
            path = out / (table + ".parquet")
            q("copy " + table + " to ? (format parquet,compression zstd)", [str(path)])
            summary[table] = hashfile(path)
        path = out / "review.json"
        path.write_text(json.dumps(summary, indent=2) + "\n")
        print(path, hashfile(path), summary)


if __name__ == "__main__":
    run()
