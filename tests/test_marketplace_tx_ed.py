import io

import duckdb
import pytest

from scripts import marketplace_tx_ed as m


def test_term():
    r = {
        "code": "99282",
        "gid": "10",
        "cents": "12000",
        "places": "23",
        "kind": "negotiated",
        "setting": "outpatient",
        "arrangement": "ffs",
        "expires": "12/31/9999",
        "conditions": "False",
        "multiplicity": "1",
        "exact": "True",
    }
    labels = {"10": ["Exchange TX", "Exchange Solutions"]}
    assert m.term(r, labels)
    assert not m.term(r, {"10": ["Exchange Value"]})
    for field, value in [
        ("places", "11,23"),
        ("places", ""),
        ("code", "99281"),
        ("cents", "0"),
        ("conditions", "True"),
        ("exact", "False"),
        ("expires", "12/31/2026"),
        ("multiplicity", "2"),
        ("kind", "fee schedule"),
        ("setting", "both"),
    ]:
        assert not m.term(r | {field: value}, labels)


def test_dac():
    data = "NPI,pri_spec,Facility Name,org_pac_id,adr_ln_1,adr_ln_2,ln_2_sprs,City/Town,State,ZIP Code,adrs_id\n10,Emergency Medicine,A Medical,100,16 OAK ST,,,Austin,TX,765431234,X\n"
    hits = m.emergency_practices(io.StringIO(data), {"10"})["10", "76543", "AUSTIN"]
    assert m.eligible_site(hits, "16 Oak Street", "AMEDICAL") == ("100", "X")
    assert not m.eligible_site(hits, "16 Oak Street", "BMEDICAL")
    assert not m.eligible_site(hits, "16 Oak Street Suite 1", "AMEDICAL")
    one = next(iter(hits))
    for col, value in [
        (1, "STE 5"),
        (2, "Y"),
        (3, "FAMILY MEDICINE"),
        (5, ""),
        (6, ""),
    ]:
        changed = {one[:col] + (value,) + one[col + 1 :]}
        assert not m.eligible_site(changed, "16 Oak Street", "AMEDICAL")
        assert not m.eligible_site(changed | hits, "16 Oak Street", "AMEDICAL")


@pytest.mark.parametrize(
    "competing", ("none", "same_npi", "same_ein", "different", "other_pos")
)
def test_hold(competing):
    with duckdb.connect(config={"threads": 1}) as db:
        db.execute("""create table rates as select 1 rate_group_id,'99282' billing_code,'CPT' billing_code_type,'professional' billing_class,'outpatient' setting,'negotiated' negotiated_type,'ffs' negotiation_arrangement,'12/31/9999' expiration_date,'23' service_codes,'' modifiers,30.0 negotiated_rate;
   create table links as select 1 rate_group_id,11 provider_group_id;
   create table providers as select 11 provider_group_id,'A Medical' business_name,'123456789' tin,'ein' tin_type,'55' npi""")
        if competing != "none":
            db.execute(
                "insert into rates select 2,'99282','CPT','professional','outpatient','negotiated','ffs','12/31/9999',?,'',50",
                ["11" if competing == "other_pos" else ""],
            )
            db.execute("insert into links values(2,12)")
            db.execute(
                "insert into providers values (12,'B Medical',?,'ein',?)",
                [
                    "123456789" if competing == "same_ein" else "999999999",
                    "55" if competing in ("same_npi", "other_pos") else "56",
                ],
            )
        result = m.evaluate(
            db,
            {"A": {"48111"}, "B": {"48111"}},
            {"55": {("76543", "AUSTIN", "16 OAK ST", "48111", "123456")}},
            {(11, "99282", 3000)},
            {("55", "76543", "AUSTIN"): {("16 OAK STREET", "AMEDICAL")}},
        )
        assert result["credit"] == 0
        assert result["leads"]["services"] == (
            0 if competing in ("same_npi", "same_ein") else 2
        )
        assert result["leads"] == result["prior_office_dac_matches"]
