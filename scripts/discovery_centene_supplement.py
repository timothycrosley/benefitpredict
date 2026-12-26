"""Verify the additional targeted Kentucky and Georgia schedules."""

import json

import duckdb

from scripts.discovery_centene_compare import agrees
from scripts.discovery_centene_ranges import (
    ADDRESSES,
    DIR,
    PROOF,
    digest,
    load,
    require,
    run,
)
from scripts.discovery_centene_raw import scan


def build():
    geo = run({"41101", "42071", "30058", "40906", "30012"}, abbreviations=True)
    data = load(DIR / "dac.json.gz", PROOF)
    ads = load(DIR / "addresses.json.gz", ADDRESSES)
    selected = {
        x["primary_index"]: data["primary"][x["primary_index"]]
        for x in geo["links"]
        if x["service_review"] != "hold" and x["primary_index"] != 270
    }
    require(set(selected) == {16, 21, 152}, "Recheck address and suite")
    require(
        all(
            x["county"] == "21089"
            for x in geo["geo"]
            if x["street"] == "1180 Saint Christopher Dr"
        ),
        "Boundary",
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "135MB", "temp_directory": ""}
    ) as db:
        raw = {}
        for panel in ["KYN001", "Premier"]:
            part = {i: r for i, r in selected.items() if r["panel"] == panel}
            raw[panel] = scan(db, ads["panels"][panel], part)
    for i, r in selected.items():
        require(
            agrees(raw[r["panel"]]["proof"][i], r["term"]),
            "Competing or incomplete terms",
        )
    return {
        "ranges": geo,
        "disclosure": raw,
        "limits": "USPS Suite/Ste aliases. Index 270 repeats original. Hold imaging capability and facility billing. Boyd label conflicts with Greenup street range at 1180 Saint Christopher Dr. No assignment there or at inpatient psychiatric address.",
    }


if __name__ == "__main__":
    result = build()
    p = DIR / "supplement.json"
    with p.open("x") as f:
        json.dump(result, f, indent=2, sort_keys=True)
    print(digest(p))
