"""Build the WA estimator's rate inputs from the release's sources.

Usage (from the repository root):
  .venv/bin/python -B -m scripts.wa_estimator_inputs LATEST_DIR OUT_DIR

The estimator (King build and county_rates) reads kc_<network> folders in the
ingest layout: providers(provider_group_id,business_name,tin,npi),
rate_providers(rate_group_id,provider_group_id) and rates(rate_group_id,
billing_code,billing_code_type,billing_class,negotiated_type,negotiated_rate,
modifiers,service_codes). This writes that layout to OUT_DIR/parquet from the
same files the code-price release uses, limited to the estimator's codes:

- catalog networks: the release's verified offline lake partitions (rosters
  filtered as in scripts/wa_lookup.py, e.g. Kaiser CORE);
- the other networks: LATEST_DIR/cache from scripts/wa_latest_inputs.py
  (Kaiser NW filtered to KPNW NETWORK, Molina, UHC, Ambetter, CHPW);
- BlueCard and the registry: unchanged from the existing estimator cache,
  since the release does not use out-of-area files.

Then point BENEFITPREDICT_CACHE_DIR at OUT_DIR. Nothing is published.
"""

import json
import shutil
import sys
from pathlib import Path

import duckdb

from scripts import wa_lookup as wa
from benefitpredict.regions.wa.king.services import all_codes

OLD = Path.home() / ".cache/benefitpredict"
# Release network -> estimator folder(s). county_rates reads the wa_* names.
LAKE_NAMES = {
    "bridgespan": "kc_bridgespan",
    "kaiser": "kc_kaiser",
    "lifewise": "kc_lifewise",
    "premera": "kc_premera",
    "regence": "kc_regence",
    "wellpoint": "kc_wellpoint",
    "regence_or": "wa_regence_or",
    "regence_or_legacy": "wa_regence_or_legacy",
}
LATEST_NAMES = {
    "ambetter": "kc_ambetter",
    "ambetter-select": "kc_ambetter-select",
    "chpw": "kc_chpw",
    "molina": "kc_molina",
    "uhc": "kc_uhc",
    "kaiser_nw": "wa_kaiser_nw",
}
KEEP = ["kc_bluecard_1", "kc_bluecard_2", "kc_bluecard_3", "kc_bluecard_4", "registry.parquet"]


def lake(db, s, out, codes):
    src = wa.paths(s)
    out.mkdir(parents=True)
    db.execute(
        f"""copy (select substr(ref,2)::bigint provider_group_id,business_name,tin,npi
        from '{src}/providers.parquet' where ? is null or list_contains(cast(networks as varchar[]),?))
        to '{out}/providers.parquet' (format parquet)""",
        [s["roster"], s["roster"]],
    )
    db.execute(
        f"""copy (select distinct local_set rate_group_id,substr(ref,2)::bigint provider_group_id from '{src}/links.parquet'
        semi join (select 'r'||provider_group_id ref from '{out}/providers.parquet') using(ref))
        to '{out}/rate_providers.parquet' (format parquet)"""
    )
    db.execute(
        f"""copy (select local_set rate_group_id,billing_code,code_type billing_code_type,billing_class,rate_type negotiated_type,
        amount::double negotiated_rate,coalesce(array_to_string(from_json(modifiers,'["VARCHAR"]'),','),'') modifiers,
        coalesce(array_to_string(from_json(service_codes,'["VARCHAR"]'),','),'') service_codes
        from '{src}/prices.parquet' where billing_code in (select unnest(?::varchar[]))
        and local_set in (select rate_group_id from '{out}/rate_providers.parquet'))
        to '{out}/rates.parquet' (format parquet,compression zstd)""",
        [codes],
    )
    meta = {"last_updated_on": s["date"], "source": s["id"], "sha256": s["sha256"], "roster": s["roster"]}
    (out / "meta.json").write_text(json.dumps(meta, indent=1))


def latest(db, folder, out, codes):
    out.mkdir(parents=True)
    db.execute(
        f"""copy (from '{folder}/rates.parquet' where billing_code in (select unnest(?::varchar[])))
        to '{out}/rates.parquet' (format parquet,compression zstd)""",
        [codes],
    )
    db.execute(
        f"""copy (from '{folder}/rate_providers.parquet' semi join '{out}/rates.parquet' using(rate_group_id))
        to '{out}/rate_providers.parquet' (format parquet)"""
    )
    shutil.copyfile(folder / "providers.parquet", out / "providers.parquet")
    shutil.copyfile(folder / "meta.json", out / "meta.json")


def main():
    latest_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    parquet = out / "parquet"
    if parquet.exists():
        raise SystemExit(f"{parquet} exists")
    parquet.mkdir(parents=True)
    codes = all_codes()
    _plans, sources = wa.scope()
    if set(sources) != set(LAKE_NAMES):
        raise ValueError(f"catalog networks changed: {sorted(sources)}")
    db = duckdb.connect(config={"memory_limit": "40GB", "temp_directory": str(out / "spill")})
    for net, name in LAKE_NAMES.items():
        lake(db, sources[net], parquet / name, codes)
    for net, name in LATEST_NAMES.items():
        latest(db, latest_dir / "cache" / f"kc_{net}", parquet / name, codes)
    # county_rates checks every Kaiser NW plan against this list of confirmed plan IDs.
    shutil.copyfile(OLD / "parquet/wa_kaiser_nw/plans.json", parquet / "wa_kaiser_nw/plans.json")
    # county_rates prices Regence Oregon plans from ORCN plus the Washington Individual Connect file (WRCN),
    # which is the Regence file itself.
    (parquet / "wa_regence_or_wrcn").symlink_to("kc_regence")
    for name in KEEP:
        (parquet / name).symlink_to(OLD / "parquet" / name)
    (out / "raw").symlink_to(OLD / "raw")
    for d in sorted(parquet.iterdir()):
        if (d / "rates.parquet").exists():
            n = db.execute(f"select count(*),count(distinct billing_code) from '{d}/rates.parquet'").fetchone()
            print(d.name, n, flush=True)
    shutil.rmtree(out / "spill", ignore_errors=True)


if __name__ == "__main__":
    main()
