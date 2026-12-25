"""One retained Wilson County screen. No direct eligibility or pricing credit."""

import json

import duckdb

from scripts.discovery_centene_acute import OUT
from scripts.discovery_centene_urgent import inputs, run, screen
from scripts.discovery_rates import require
from scripts.discovery_tiger import locate


def review():
    data = run()
    panel = json.loads((OUT / "index.json").read_bytes())
    sites, _ = inputs()
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "110MB", "temp_directory": ""}
    ) as db:
        _, matched, _, _ = screen(db, "TN", sites, panel)
        p = OUT / "TN.parquet"
        entity = "1366644361"
        stats = db.execute(
            "select count(distinct billing_key),count(distinct business_name),bool_and(valid) from read_parquet(?) where npi=?",
            [str(p), entity],
        ).fetchone()
        require(stats == (1, 1, True), "Other payer group for NPI")
        peers = db.execute(
            """select count(distinct business_name),count(distinct provider_group_id),bool_and(valid) from read_parquet(?) where billing_key in (select billing_key from read_parquet(?) where npi=?)""",
            [str(p), str(p), entity],
        ).fetchone()
    data["all_npi_group_checks"] = stats
    data["all_ein_group_checks"] = peers
    search = {
        (s["postal"], s["street"])
        for s in matched
        if s["postal"] in {"37122", "37129", "37076"}
        and s["npi"] in {entity, "1073539607", "1114234523", "1477087658"}
    }
    search.add(("37122", "4024 N Mt Juliet Rd"))
    rows, files = locate(search)
    data["range_inputs"] = files
    data["range_checks"] = rows
    return data


if __name__ == "__main__":
    print(json.dumps(review(), sort_keys=True, indent=2))
