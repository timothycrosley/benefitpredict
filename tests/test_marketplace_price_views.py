"""Private source views preserve evidence without granting patient-price credit."""

import duckdb
import pytest

from scripts.marketplace_price_views import define_views


@pytest.fixture
def db():
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "128MB",
            "max_temp_directory_size": "0GB",
            "enable_external_access": False,
        }
    ) as d:
        d.execute("""
        create table origin as select 'MO-sites' panel,'mock-network' network,
          repeat('a',64) source_sha,'offline' archive,'mock' disclosure,
          date '2026-12-01' snapshot,'Exchange MO' panel_label;
        create table rates as select i rate_group_id,
          if(i=6,'99214','99213') billing_code,'CPT' billing_code_type,
          'professional' billing_class,'negotiated' negotiated_type,
          (70+i)::double negotiated_rate,if(i=2,'25','') modifiers,
          'outpatient' setting,'ffs' negotiation_arrangement,
          if(i=3,'2026-12-31','9999-12-31') expiration_date,
          if(i=4,'22','11') service_codes from range(1,11) r(i);
        create table providers(provider_group_id bigint,business_name varchar,
          tin varchar,npi varchar,tin_type varchar);
        insert into providers values
          (1,'clinic','12-345','a','ein'),(1,'clinic','12-345','a','ein'),
          (2,'clinic','12345','a','ein'),(3,'clinic','12345','b','ein'),
          (4,'clinic','12346','a','ein'),(5,'clinic','12345','a','npi'),
          (6,'clinic','12345','a','ein');
        create table selected as select i provider_group_id from range(1,6) r(i);
        create table rate_providers(rate_group_id bigint,provider_group_id bigint);
        insert into rate_providers values
          (1,1),(1,1),(2,2),(3,2),(4,2),(5,6),(6,1),(7,3),(8,4),(9,5);
        create table place_decisions as select 'P1' plan_id,'29001' county,
          'clinic' provider,'town' city,'primary' as role,'99213' code,
          7100::bigint cents,'11,22' original_places,'t12345' org,'a' npi,
          '11' pos,[95,71,82.5]::double[] amounts,false agrees,false shared_label,
          true different_prices,true unresolved,false displayable,'conflict' reason;
        """)
        define_views(d)
        yield d


def test_source_terms_preserve_unselected_or_orphan_rates(db):
    assert db.execute("select count(*) from source_terms").fetchone() == (10,)
    fields = ",".join(db.table("origin").columns + db.table("rates").columns)
    assert (
        db.execute(f"""select origin.*,rates.* from origin cross join rates
        except all select {fields} from source_terms""").fetchall()
        == []
    )


@pytest.mark.parametrize("view", ["scoped", "witness_terms"])
def test_provenance_and_decision_fields_preserved(db, view):
    fields = ",".join(db.table("origin").columns + db.table("place_decisions").columns)
    assert (
        db.execute(f"""select origin.*,p.* from origin cross join place_decisions p
        except select {fields} from {view}""").fetchall()
        == []
    )


def test_scoped_preserves_discrete_dollars_and_does_not_promote_conflict(db):
    assert (
        db.execute("""select plan_id,county,role,original_places,pos,cents,amounts,
        low_usd,high_usd,reason,displayable,patient_estimate from scoped""").fetchall()
        == [
            (
                "P1",
                "29001",
                "primary",
                "11,22",
                "11",
                7100,
                [95, 71, 82.5],
                71,
                95,
                "conflict",
                False,
                False,
            )
        ]
    )


@pytest.mark.parametrize(
    "values",
    [
        None,
        [],
        [0],
        [-1],
        [None],
        [70, 0],
        [70, None],
        [70, -1],
        [70, float("nan")],
        [70, float("inf")],
        [70, float("-inf")],
    ],
)
def test_incomplete_amounts_do_not_create_partial_bounds(db, values):
    db.execute("update place_decisions set amounts=?::double[]", [values])
    assert db.execute(
        "select low_usd,high_usd,patient_estimate from scoped"
    ).fetchall() == [(None, None, False)]


def test_singleton_preserves_precision_without_estimate(db):
    db.execute(
        "update place_decisions set amounts=[71.25],agrees=true,unresolved=false,different_prices=false,displayable=true,reason='clear'"
    )
    assert db.execute(
        "select low_usd,high_usd,patient_estimate from scoped"
    ).fetchall() == [(71.25, 71.25, False)]


def test_witness_requires_exact_selected_membership_but_keeps_competing_terms(db):
    assert (
        db.execute("""select rate_group_id,provider_group_id,modifiers,
        service_codes,expiration_date,patient_estimate from witness_terms order by 1""").fetchall()
        == [
            (1, 1, "", "11", "9999-12-31", False),
            (2, 2, "25", "11", "9999-12-31", False),
            (3, 2, "", "11", "2026-12-31", False),
            (4, 2, "", "22", "9999-12-31", False),
        ]
    )


def test_identical_provider_name_does_not_merge_billing_scopes(db):
    db.execute("""insert into place_decisions select * replace ('t12346' as org, 'P2' as plan_id)
          from place_decisions""")
    assert db.execute(
        """select plan_id,org,rate_group_id from witness_terms order by 1,3"""
    ).fetchall() == [
        ("P1", "t12345", 1),
        ("P1", "t12345", 2),
        ("P1", "t12345", 3),
        ("P1", "t12345", 4),
        ("P2", "t12346", 8),
    ]


@pytest.mark.parametrize(
    ("expiry", "classification"),
    [
        (None, "unknown"),
        ("2026-02-30", "unknown"),
        ("11/30/2026", "expired at disclosure"),
        ("12/01/2026", "historical only"),
        ("2026-12-31", "historical only"),
        ("2027-01-01", "check effective dates"),
        ("12/31/9999", "check effective dates"),
    ],
)
def test_expiration_compared_with_disclosure_and_plan_year(db, expiry, classification):
    db.execute("update rates set expiration_date=? where rate_group_id=1", [expiry])
    assert db.execute(
        "select expiration_date,expiry_scope from source_terms where rate_group_id=1"
    ).fetchall() == [(expiry, classification)]


def test_duplicate_links_do_not_erase_repeated_source_observations(db):
    db.execute("insert into rates select * from rates where rate_group_id=1")
    for view in ("source_terms", "witness_terms"):
        assert db.execute(
            f"select count(*) from {view} where rate_group_id=1"
        ).fetchone() == (2,)


@pytest.mark.parametrize("view", ["scoped", "witness_terms"])
def test_even_displayable_rows_remain_unverified_site_observations(db, view):
    db.execute(
        "update place_decisions set amounts=[71],agrees=true,unresolved=false,different_prices=false,displayable=true,reason='clear'"
    )
    assert db.execute(f"""select distinct time_scope,plan_scope,service_site,patient_estimate
        from {view}""").fetchall() == [
        ("historical disclosure", "product inference", "unverified", False)
    ]
