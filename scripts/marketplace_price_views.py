"""Private panel-local source and eligibility views for forensic rate review.

Keep the original files as the authoritative record. No consumer price claims.
"""

import hashlib
import json
from contextlib import contextmanager
from pathlib import Path

import duckdb

from scripts.marketplace_ambetter_ky_expand import panel_label
from scripts.marketplace_observations import EVIDENCE, PIN
from scripts.marketplace_pos_overlay import checked
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, reservation

MANIFESTS = "06480767367fc6fae4ac65c2498489e83e23a6e1d7f583beda5fe3301ff1ea9e"


def manifest_pin(panels):
    pins = {}
    for name, info in panels.items():
        ref = info["evidence"]
        e = checked(Path(ref["folder"]) / "evidence.json", ref["sha256"])
        pins[name] = hashfile(Path(e["source"]) / "evidence.json")
    return pins


@contextmanager
def views(panel):
    """Open one reviewed panel, preserving unlinked, modified and dated source terms."""
    with (
        reservation(0),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1GB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        panels = checked(EVIDENCE / "report.json", PIN)["panels"]
        pins = manifest_pin(panels)
        require(
            hashlib.sha256(json.dumps(pins, sort_keys=True).encode()).hexdigest()
            == MANIFESTS,
            "Manifest drift",
        )
        panel_info = panels[panel]
        ref = panel_info["evidence"]
        e = checked(Path(ref["folder"]) / "evidence.json", ref["sha256"])
        digest = panel_info["digest"]
        require(
            e["state"] == panel[:2]
            and e["inputs"][2] == e["sha256"] == digest
            and (
                e["network"] == panel_info["network"]
                or panel_info["network"]
                == {"IL-dac": "27833", "NJ": "17970", "NV": "45142", "PA": "15983"}.get(
                    panel, ""
                )
                + ":"
                + e["network"]
                + ":2027"
            ),
            "Evidence drift",
        )
        raw = ROOT / "archive/blobs" / digest[:2] / (digest + ".json.zst")
        norm = Path(e["source"])
        meta = checked(norm / "evidence.json", pins[panel])
        require(meta["inputs"]["digest"] == digest and raw.is_file(), "Missing source")
        for name in ("providers", "rates", "rate_providers"):
            path = norm / (name + ".parquet")
            require(hashfile(path) == meta["hashes"][path.name], "Extraction drift")
            d.read_parquet(str(path)).create_view(name)
        groups = checked(norm / "groups.json", meta["hashes"]["groups.json"])
        label = panel_label(panel.removesuffix("-sites").removesuffix("-dac"))
        matched = [
            int(k) for k, v in groups.items() if isinstance(v, list) and label in v
        ]
        require(matched, "Panel missing")
        path = Path(panel_info["observations"])
        require(hashfile(path) == panel_info["proof"], "Screen drift")
        d.read_parquet(str(path)).create_view("place_decisions")
        d.execute(
            "create table selected as select unnest(?::bigint[]) provider_group_id",
            [matched],
        )
        d.execute(
            """create table origin as select ? panel,? network,? source_sha,
              ? archive, ? disclosure, ?::date snapshot, ? panel_label""",
            [
                panel,
                panel_info["network"],
                digest,
                str(raw),
                e["url"],
                e["inputs"][1],
                label,
            ],
        )

        define_views(d)
        yield d


def define_views(d):
    """Origin identifies a reference panel, never eligibility of an entire file.

    Witnesses include competing and disjoint contracts. Use raw source records
    for adjudication, including details outside this typed extract. Bounds
    describe observed amounts only, without interpolating missing prices.
    """
    d.execute("""
        create view source_terms as
        select o.*, r.*, case
          when expiry is null then 'unknown'
          when expiry < snapshot then 'expired at disclosure'
          when expiry < date '2027-01-01' then 'historical only'
          else 'check effective dates' end as expiry_scope
        from rates r cross join origin o,
        lateral (select try_strptime(r.expiration_date::varchar,
                 ['%m/%d/%Y','%Y-%m-%d'])::date expiry);
        create view scoped as
        with decisions as (
          select *,len(amounts)>0 and
            len(list_filter(amounts,lambda x: x>0 and isfinite(x)))=len(amounts) valid
          from place_decisions)
        select o.*, p.* exclude(valid),
            case when valid then list_min(amounts) end low_usd,
            case when valid then list_max(amounts) end high_usd,
            'historical disclosure' time_scope,'product inference' plan_scope,
            'unverified' service_site,false patient_estimate
        from decisions p cross join origin o;
        create view witness_terms as
        with members as (
          select distinct npi,'t'||replace(tin,'-','') org,provider_group_id
          from providers semi join selected using(provider_group_id)
          where tin_type='ein')
        select s.*,m.provider_group_id,r.*
        from scoped s join members m using(npi,org)
        join (select distinct provider_group_id,rate_group_id from rate_providers) rp using(provider_group_id)
        join rates r on rp.rate_group_id=r.rate_group_id and s.code=r.billing_code;
    """).fetchall()
