"""Validate v1 schemas, public examples, negative cases and actual JSONL responses."""

from __future__ import annotations

import argparse
import json
import subprocess
from copy import deepcopy
from pathlib import Path

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent
POLICIES = ENGINE / "policies"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validator(name):
    schema = load(HERE / (name + ".schema.json"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def check(schema, value, label, valid=True):
    # JSON Schema validates the data model, so also exercise the transport.
    encoded = json.dumps(value, allow_nan=False)
    if json.loads(encoded) != value:
        raise ValueError(f"{label} failed JSON round trip")
    error = next(schema.iter_errors(value), None)
    if valid and error:
        while error.context:
            error = max(error.context, key=lambda item: len(item.absolute_path))
        path = "/".join(map(str, error.absolute_path))
        raise ValueError(f"{label} failed {error.validator} at /{path}")
    if not valid and not error:
        raise ValueError(f"{label} should have failed validation")


def check_policies(engine):
    schema = validator("policy")
    for year in (2026, 2027):
        policy = load(POLICIES / f"{year}.json")
        check(schema, policy, year)
        check(schema, dict(policy, schema_version=2), "policy version", False)
        check(schema, dict(policy, year=2028), "policy year", False)
    for field, definition in [
        ("guidelines", "guidelines"),
        ("contributions", "bands"),
        ("screening", "screening"),
    ]:
        table = load(POLICIES / policy[field])
        shape = schema.evolve(schema={"$ref": f"#/$defs/{definition}"})
        check(shape, table, definition)
        check(shape, [], f"empty {field}", False)
        if field == "screening" and sorted(table) != sorted(
            engine.schema["$defs"]["state"]["enum"]
        ):
            raise ValueError("Different screening and engine geographies")
        if field == "contributions":
            boundary = 0
            for low, high, initial, final in table:
                if low != boundary or high <= low or initial > final:
                    raise ValueError("Invalid contribution interpolation")
                boundary = high
            if boundary != policy["federal_fpl"][1]:
                raise ValueError("Unexpected credit ceiling")
    check(schema, dict(policy, screening="screening-2026.json"), "mix", False)


def request(operation, **fields):
    return {"schema_version": 1, "operation": operation, "input": fields}


def examples():
    lines = (ENGINE / "conformance/golden.jsonl").read_text().splitlines()
    for line in lines:
        case = json.loads(line)
        code = case["expected"].get("error", {}).get("code")
        yield (
            case["id"],
            case["request"],
            code
            not in (
                "unsupported_version",
                "invalid_input",
            ),
            code,
        )
    plan = {
        "id": "0001",
        "name": "Sample",
        "metal": "Silver",
        "carrier": "Example",
        "premiums_cents": [31000] * 51,
        "provenance": {"rating_area": "01"},
        "benefits": {
            "deductible": 50,
            "oop_max": 500,
            "rules": {"pcp": {"ded": True, "coins": 0.2}},
        },
        "prices": {"pcp": {"allowed_cents": 10000}},
        "details": {"csr": "standard"},
    }
    market = {
        "state": "WA",
        "county": "53033",
        "year": 2027,
        "revision": "example-1",
        "plans": [plan, dict(plan, id="0002")],
        "care": [{"service": "pcp"}],
    }
    household = {"ages": [35, 8], "prior": [{"paid_cents": 500}, {}]}
    income = dict(household, income_cents=4000000)
    rank = request("rank_plans", **market, household=household)
    yield "ranking", rank, True, None
    yield (
        "estimate",
        request("estimate", **market, household=household, plan_id="0001"),
        True,
        None,
    )
    yield (
        "batch",
        request("simulate", **market, households=[household, income]),
        True,
        None,
    )
    yield "missing", request("rank_plans", **market, household=income), True, None
    for key, value in [
        ("ages", []),
        ("ages", [121]),
        ("income_cents", -1),
        ("income_cents", 2**53),
        ("zip_code", 1234),
        ("months", 13),
        ("unexpected", 0),
        ("no_federal", "false"),
        ("pregnancies", [{"age": 30, "ended": 1}]),
    ]:
        invalid = deepcopy(rank)
        invalid["input"]["household"][key] = value
        yield (
            f"invalid-{key}",
            invalid,
            False,
            "overflow" if value == 2**53 else "invalid_input",
        )
    for field, value, code in [
        ("year", 2028, "unsupported_year"),
        ("county", 53033, "invalid_input"),
        ("households", [], "invalid_input"),
        ("care", [{"service": "pcp", "count": 0}], "invalid_input"),
        ("plans", [dict(plan, premiums_cents=[1, 2])], "invalid_input"),
        ("plans", [dict(plan, details={"ehb": 1.1})], "invalid_input"),
    ]:
        invalid = deepcopy(rank)
        invalid["input"][field] = value
        yield f"invalid-{field}", invalid, False, code
    # Structurally valid, but these require checking between fields.
    for key, value in [
        ("county", "01001"),
        ("plans", [plan, plan]),
        ("care", [{"service": "pcp", "member": 2}]),
        ("household", {"ages": [40, 3], "size": 1}),
    ]:
        invalid = deepcopy(rank)
        invalid["input"][key] = value
        yield f"semantic-{key}", invalid, True, "invalid_input"


def catalogs():
    source = """
    import {markets} from './engine/conformance/catalogs.mjs';
    for (const {zip,...market} of markets()) {
      const household={ages:[28],zip_code:zip};
      const care=[{service:'pcp',allowed_cents:15000}];
      console.log(JSON.stringify({schema_version:1, operation:'rank_plans',
        input:{...market,household,care}}));
    }
    """
    with subprocess.Popen(
        ["node", "--input-type=module", "-e", source],
        cwd=ENGINE.parent,
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        for line in process.stdout:
            record = json.loads(line)
            market = record["input"]
            yield f"{market['state']}-{market['year']}", record, True, None
        if process.wait():
            raise ValueError("Failed to load local catalogs")


def verify(engine, runner, real):
    cases = list(examples())
    envelope = engine.evolve(schema={"$ref": "#/$defs/response"})
    inputs = engine.evolve(schema={"$ref": "#/$defs/request"})
    with subprocess.Popen(
        [runner], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as process:

        def run(label, record, valid, code):
            check(inputs, record, label, valid)
            process.stdin.write(json.dumps(record) + "\n")
            process.stdin.flush()
            answer = json.loads(process.stdout.readline())
            check(envelope, answer, label)
            if answer.get("error", {}).get("code") != code:
                raise ValueError(f"Unexpected status for {label}")
            if label == "estimate":
                check(engine, record, label)
                check(engine, answer, label)
                check(envelope, dict(answer, schema_version=2), "version", False)
                check(
                    envelope,
                    dict(answer, error={"code": "x", "message": "x"}),
                    "ambiguous",
                    False,
                )
                broken = deepcopy(answer)
                broken["result"]["annual_cost_cents"] = None
                check(envelope, broken, "missing total", False)
                invalid = deepcopy(answer)
                invalid["result"]["breakdown"][0]["payment"]["copay_cents"] = -1
                check(envelope, invalid, "negative payment", False)

        for sample in cases:
            run(*sample)
        print(
            f"Validated policy manifests and tables, {len(cases)} request/response cases and malformed results"
        )
        if real:
            markets = plans = 0
            for case in catalogs():
                run(*case)
                plans += len(case[1]["input"]["plans"])
                markets += 1
            if not markets:
                raise ValueError("No public catalogs validated")
            print(f"Validated {markets} local market years and {plans} plan inputs")
        process.stdin.close()
        if process.wait():
            raise ValueError("Engine runner failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner", required=True, help="Path to JSON Lines executable")
    parser.add_argument(
        "--real", action="store_true", help="Use hydrated public catalogs"
    )
    args = parser.parse_args()
    engine = validator("engine")
    check_policies(engine)
    verify(engine, args.runner, args.real)


if __name__ == "__main__":
    main()
