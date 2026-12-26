"""Private historical negotiated office diagnostics, no participant or coverage edits."""

import json
import tempfile
from contextlib import ExitStack
from pathlib import Path

import duckdb

from scripts import marketplace_bcbstx_distance as bc
from scripts import marketplace_tx_taxonomy_hold as hold
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation
from tests import benchmark_marketplace_prediction as prediction

SCORER = "4e10a05eba139de0f79ae9cc87067dc1bfebfe86187343d39d78f45272fd7959"
CONFIG = {
    "threads": 1,
    "memory_limit": "315MB",
    "max_temp_directory_size": "0GB",
    "temp_directory": "",
    "preserve_insertion_order": False,
}
KEY = bc.choices.KEY
NETWORK, SOURCE = bc.PANELS["BAV"][-2:]


def setup(d, stack):
    def receipt(path, pin):
        require(hashfile(path) == pin, "Receipt drift")
        return json.loads(path.read_bytes())

    require(
        hashfile(Path(prediction.__file__)) == SCORER and prediction.MIN_GROUPS == 5,
        "Scorer drift",
    )
    info = receipt(bc.META / "BAV-evidence.json", bc.PANELS_SHA["BAV"])
    taxonomy = receipt(hold.AUDIT / "audit.json", hold.PIN)["BAV"]
    dac = bc.load(bc.PROJECTED)
    require(dac["source"] == bc.DAC_SHA and dac["panels"] == bc.PANELS_SHA, "DAC drift")
    for name, path, pin in [
        ("idmap", bc.choices.IDENTITY, info["identity"]),
        (
            "directory",
            Path(info["directory"]) / "directory.parquet",
            info["directory_sha256"],
        ),
        ("screen", bc.PART / "TX/participation.parquet", bc.choices.PARENT),
        ("flags", hold.AUDIT / "BAV-deltas.parquet", taxonomy["pins"]["deltas"]),
    ]:
        bc.pinned_view(d, stack, name, path, pin)
    d.execute(
        "create temp table dac(npi varchar,practice varchar,postal varchar,city varchar,address varchar)"
    )
    d.executemany("insert into dac values (?,?,?,?,?)", dac["rows"])
    replay = bc.panel(d, stack, "BAV")
    cache = bc.load(bc.CACHE)
    require([list(r) for r in replay] == cache["rows"]["BAV"], "Location parity")
    # Build transitive components on all role-compatible witnesses, before any holds.
    # The org field is the source EIN identity, not a billing NPI. Namespace it
    # separately from the rendering NPI for the existing connected-component code.
    d.execute("alter table witnesses rename to all_office")
    d.execute("""create temp view witnesses as select 'ein:'||org billing_npi,
        npi::varchar npi,org,provider from all_office""")
    ids = prediction.groups(d)
    d.execute(
        "drop view witnesses; drop table all_office; drop table dac; drop table locations"
    )
    d.execute(
        f"""create temp view base as select plan_id,{KEY}
        from screen where state='TX' and year=2027 and network='{NETWORK}' and source_sha='{SOURCE}'
        and disclosure_level='product' and basis='negotiated' and modifier=''
        and billing_class='professional' and setting='outpatient' and expiration_date>=date '2027-01-01'
        and snapshot=date '{bc.SNAPSHOT}' and directory_date=date '{bc.DIRECTORY}'""",
    )
    require(
        d.execute(f"select count(*) from base semi join flags using({KEY})").fetchone()[
            0
        ]
        == taxonomy["all_holds"][0],
        "Missing holds",
    )
    d.execute(f"""create temp table matched as
      select distinct b.*,e.postal,'ein:'||c.org bill
      from base b join eligible e using({KEY}) join clean c using({KEY},postal)
      semi join catalog using(plan_id,county)""")
    d.execute("""create temp view dated as from matched
        where not (county='48201' and code='J1756')""")
    d.execute(
        f"""create temp view assessed as from dated anti join flags using({KEY})"""
    )
    require(
        d.execute(
            "select count(distinct (county,plan_id,code,postal)) from dated"
        ).fetchone()[0]
        == 3888,
        "Changed ZIP universe",
    )
    return ids


def assess(d, ids):
    counts = {"base": {"links": d.execute("select count(*) from base").fetchone()[0]}}
    for stage in ["matched", "dated", "assessed"]:
        links, units, practices = (
            d.execute(f"""select count(*),count(distinct (plan_id,county,code)),
            count(distinct (provider,city,county,role,code,cents)) from {stage}""").fetchone()
        )
        counts[stage] = {
            "links": links,
            "plan_county_codes": units,
            "observations": practices,
        }
    rows = d.execute(
        """select ? as network,role,code,? as source_sha,county,upper(trim(city)) city,
         postal,bill,provider,cents,count(distinct plan_id) mult
         from assessed group by all order by all""",
        [NETWORK, SOURCE],
    ).fetchall()
    require(
        len(rows) == counts["assessed"]["observations"]
        and sum(r[-1] for r in rows) == counts["assessed"]["links"],
        "Ambiguous association",
    )
    results, misses, n = prediction.evaluate(ids, rows)
    scored = results["same_county"] + results["other_counties"]
    require(
        len(scored) + misses["no_peer_observations"] == len(rows)
        and sum(r[-1] for r in scored) + misses["no_peer_plan_links"]
        == counts["assessed"]["links"],
        "Prediction drift",
    )
    return {
        "stages": counts,
        "components": n,
        "misses": dict(misses),
        "combined": prediction.metrics(scored),
        "by_scope": {k: prediction.metrics(v) for k, v in results.items()},
        "distinct_codes": len({r[2] for r in rows}),
        "distinct_counties": len({r[4] for r in rows}),
        "distinct_zips": len({r[6] for r in rows}),
    }


def main():
    with (
        reservation(1_000_000) as root,
        duckdb.connect(config=CONFIG) as d,
        ExitStack() as stack,
    ):
        report = assess(d, setup(d, stack))
        report.update(
            private=True,
            credit=0,
            network=NETWORK,
            source=SOURCE,
            snapshot=bc.SNAPSHOT,
            directory_date=bc.DIRECTORY,
            scope="TX Blue Advantage historical product inference. Negotiated FFS professional outpatient, office POS 11 compatible, unmodified. No direct plan price, patient estimate, claim payment, exact venue or service capability claim.",
            method="Exclude all plan repetitions together. Components join source billing EIN, rendering NPI and normalized practice name across all office witnesses. Reject shared city or ZIP across components. At least five other components per network, price digest, role and code. Same county first, else other counties excluding local peers. One median per component and county. No ownership claim.",
            pins={
                "script": hashfile(Path(__file__)),
                "scorer": SCORER,
                "participation": bc.choices.PARENT,
                "evidence": bc.PANELS_SHA["BAV"],
                "taxonomy": hold.PIN,
                "conflicts": bc.choices.REPORTS["BAV"][1],
                "locations": bc.CACHE[1],
                "dac": bc.PROJECTED[1],
            },
        )
        out = Path(
            tempfile.mkdtemp(
                prefix="bav-holdout-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        dest = out / "evaluation.json"
        dest.write_text(json.dumps(report, indent=2) + "\n")
        print(dest, hashfile(dest), report)


if __name__ == "__main__":
    main()
