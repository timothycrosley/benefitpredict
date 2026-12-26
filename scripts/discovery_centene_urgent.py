"""Hold-only S9083 screen across five private Centene gap panels."""

import json
from collections import Counter

import duckdb

from scripts.discovery_centene_acute import CENTENE, FOLDERS, OUT, inputs, source
from scripts.discovery_ga_office import norm, read
from scripts.discovery_rates import digest, require
from scripts.national_address import street_keys


def screen(db, st, sites, index):
    root, h = source(st)
    f = OUT / (st + ".parquet")
    require(index[st]["sha256"] == digest(f), "Provider projection changed")
    for name in ("groups.json", "rates.parquet", "rate_providers.parquet"):
        require(digest(root / name) == h[name], "Changed terms")
    groups = json.loads((root / "groups.json").read_bytes())
    db.execute(
        """create or replace temp table terms as select * from read_parquet(?) x join read_parquet(?) y using(provider_group_id) join read_parquet(?) z using(rate_group_id) where billing_code='S9083'""",
        [str(f), str(root / "rate_providers.parquet"), str(root / "rates.parquet")],
    )
    raw = read(db, "select * from terms")
    cohort = {s["npi"] for s in sites if s["state"] == st}
    direct = [r for r in raw if r["npi"] in cohort]
    matched = [
        s
        for s in sites
        if s["state"] == st
        and any(
            norm(r["business_name"] or "") == norm(s["business"] or "")
            and r["npi"] == s["npi"]
            and r["valid"]
            and "Exchange " + st in groups[str(r["provider_group_id"])]
            and "20" in r["service_codes"].split(",")
            for r in direct
        )
    ]
    return (
        {
            "npi_links": len({r["npi"] for r in direct}),
            "name_sites": len(matched),
            "single_county": sum(len(s["zcta_counties"]) == 1 for s in matched),
            "roles": Counter(str(s["roles"]) for s in matched),
        },
        matched,
        raw,
        groups,
    )


def run():
    index = OUT / "index.json"
    require(
        digest(index)
        == "8972679024a26e1ed2c15bd22a2afe8df7c229784327918c17c63a3a0166ef52",
        "Index change",
    )
    data = json.loads(index.read_bytes())
    sites, _ = inputs()
    result = {
        "scope": "No new prices. Prior product only. No independent current urgent role, site-specific billing or plan assignment.",
        "states": {},
    }
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "112MB", "temp_directory": ""}
    ) as db:
        for st in FOLDERS:
            stats, matched, terms, groups = screen(db, st, sites, data)
            result["states"][st] = stats
            if st != "TN":
                continue
            org = "1366644361"
            plans = json.loads((CENTENE / "manifest.json").read_bytes())["targets"][st][
                "plans"
            ]
            selected = [s for s in matched if s["npi"] == org]
            require(
                len(selected) == 7
                and len(plans) == 19
                and all(
                    s["tier"] == "PREFERRED"
                    and sorted(s["plans"]) == sorted(plans)
                    and s["year"] == 2027
                    and s["as_of"] == "2026-12-11"
                    and s["kind"] == "GROUP"
                    for s in selected
                ),
                "Roster change",
            )
            (term,) = [r for r in terms if r["npi"] == org]
            peers = [r for r in terms if r["billing_key"] == term["billing_key"]]
            require(
                all(
                    r["valid"]
                    and r["negotiated_rate"] == term["negotiated_rate"] > 0
                    and [
                        r[k]
                        for k in (
                            "service_codes",
                            "setting",
                            "billing_class",
                            "billing_code_type",
                            "modifiers",
                            "negotiation_arrangement",
                            "negotiated_type",
                            "expiration_date",
                        )
                    ]
                    == [
                        "20",
                        "outpatient",
                        "professional",
                        "HCPCS",
                        "",
                        "ffs",
                        "negotiated",
                        "12/31/9999",
                    ]
                    for r in peers
                ),
                "Schedule change",
            )
            result["peer_labels"] = sorted({r["business_name"] for r in peers})
            result["provider_groups"] = len({r["provider_group_id"] for r in peers})
            result["network_labels"] = groups[str(term["provider_group_id"])]
            result["term"] = {
                k: v for k, v in term.items() if k not in ("billing_key", "tin_type")
            }
            for s in selected:
                s["same_rhc_site"] = [
                    v["npi"]
                    for v in sites
                    if v["postal"] == s["postal"]
                    and "RHC" in (v["roles"] or [])
                    and set(street_keys(v["street"])) & set(street_keys(s["street"]))
                    and norm(v["suite"] or "") == norm(s["suite"] or "")
                ]
            result["sites"] = selected
    return result


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
