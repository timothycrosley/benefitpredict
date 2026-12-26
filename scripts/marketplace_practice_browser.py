"""Export anonymous same-biller office terms for offline historical review."""

import tempfile
from pathlib import Path

import duckdb

from benefitpredict.practice_history import _tables
from scripts.marketplace_contract_browser import INDEX, PIN, packed
from scripts.marketplace_practice_history import (
    OUT,
    checked,
    data_directory,
    hashfile,
    require,
    reservation,
)

FOLDER = OUT / "group-history-8lfe6ecb"
DIGEST = "f4e99dffa1c33e15f6b98c8b576f8075a8a3e0c7ec0e16507b4566c1f5e28912"


def export(d, k, m, origin):
    _tables(d, FOLDER, k, m)
    q = d.execute
    require(
        origin["source"] == m["source"]
        and q("select distinct network from result").fetchall()
        == [(origin["network"],)],
        "Panel mismatch",
    )
    q("""create table targets as select distinct county,plan_id,code,org,system,role,provider_group_id,cents,
 dense_rank() over(order by code,org,system,role,provider_group_id,cents)-1 id
 from result where identity_status='exact'""")
    scopes = []
    for (
        i,
        role,
        gid,
        cents,
        peer,
        mods,
        amount,
        expiry,
        pos,
        setting,
        item,
        rate,
        price,
        reference,
        member,
        listed,
    ) in q("""with scopes as (select distinct * exclude(county,plan_id) from targets)
 select a.id,a.role,a.provider_group_id,a.cents,t.provider_group_id,
 coalesce(array_to_string(cast(t.terms->'billing_code_modifier' as varchar[]),','),''),
 t.cents,try_strptime(t.terms->>'expiration_date',['%m/%d/%Y','%Y-%m-%d'])::date::varchar,
 array_to_string(cast(t.terms->'service_code' as varchar[]),','),t.terms->>'setting',t.item,t.rate,t.price,t.reference,t.member,
 exists(select 1 from result w where w.org=a.org and w.code=a.code and w.system=a.system and w.role=a.role and w.provider_group_id=a.provider_group_id and t.provider_group_id=w.provider_group_id and t.cents=w.cents and w.cents=a.cents and t.version is not distinct from w.version and w.reference=t.reference and w.member=t.member and w.item=t.item and w.rate=t.rate and w.price=t.price)
 from scopes a join terms t using(org,code,system)
 where t.on_panel and t.status in ('unmodified','modified') order by all""").fetchall():
        if i == len(scopes):
            groups = {gid: 1}
            scopes.append(
                {"role": role, "pos": "11", "group": 1, "anchor": cents, "terms": []}
            )
        scopes[i]["terms"].append(
            [
                groups.setdefault(peer, len(groups) + 1),
                mods,
                amount,
                expiry,
                pos,
                setting,
                item,
                rate,
                price,
                reference,
                member,
                listed,
            ]
        )

    require(
        len(scopes) == q("select count(distinct id) from targets").fetchone()[0]
        and all(
            any(t[-1] and t[:3] == [1, "", s["anchor"]] for t in s["terms"])
            for s in scopes
        ),
        "Missing anchor",
    )
    listings = {}
    for c, p, code, ids in q(
        "select county,plan_id,code,list(distinct id order by id) from targets group by all order by all"
    ).fetchall():
        listings.setdefault(c, {}).setdefault(p, {})[code] = ids
    return {
        "panel": k,
        "state": k[:2],
        "network": origin["network"],
        "url": origin["url"],
        "snapshot": m["date"],
        "sha": m["source"],
        "data": packed({"listings": listings, "scopes": scopes}),
    }


def main():
    panels = []
    idx = checked(INDEX / "report.json", PIN)
    for k, m in sorted(checked(FOLDER / "report.json", DIGEST)["panels"].items()):
        with duckdb.connect(
            config={
                "threads": 1,
                "max_temp_directory_size": "0B",
                "memory_limit": "280MB",
            }
        ) as d:
            panels.append(export(d, k, m, idx[k]))
    html = Path(__file__).with_name("marketplace_contracts.html").read_text()
    require(
        html.count("__PAYLOAD__") == 1 and "Compare professional rates" in html,
        "Template drift",
    )
    html = (
        html.replace(
            "All plan and county links are inferred.",
            "Plan IDs identify past listings only.",
        )
        .replace("} else if(group===scope.group) {", "} else if(term[11]) {")
        .replace(
            "row.append(title,list);",
            "row.append(title,list);\n  row.append(entry('small','Source item '+term[6]+' · rate '+term[7]+' · price '+term[8]+' · reference '+term[9]+' · member '+term[10]+' (zero-based)'));",
        )
    )
    html = (
        html.replace("Historical contract terms", "Historical practice rates")
        .replace(
            "Compare professional rates reported for the same service.",
            "Each scope shows office rates for one billing organization. Its groups may include different clinicians and locations. The selected county comes from a historical practice listing.",
        )
        .replace("__PAYLOAD__", packed({"panels": panels}))
    )
    with reservation(10000000):
        dest = (
            Path(tempfile.mkdtemp(prefix="practice-browser-", dir=data_directory(OUT)))
            / "practices.html"
        )
        dest.write_text(html)
        print(dest, hashfile(dest))


if __name__ == "__main__":
    main()
