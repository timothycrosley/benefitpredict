"""Small offline cases for the preliminary CMS plan and service-area reader."""

import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts import discovery_ky as d


def plan(pid="36239KY1210069", **extra):
    return {
        "HIOS Plan ID": pid,
        "HIOS Product ID": pid[:10],
        "Market Coverage": "Individual",
        "Dental Only Plan": "No",
        r"QHP\Non QHP": "Both",
        "Network ID": pid[5:7] + "N007",
        "Service Area ID": pid[5:7] + "S006",
        "Plan Marketing Name": "Sample",
        "Level of Coverage": "Gold",
        "Plan Type": "HMO",
        "Life Cycle Status Name": "System Validated",
        "Plan Published Indicator": "Yes",
        "Plan Effective Date": "2027-01-01",
        "Plan Expiration Date": "2027-12-31",
        **extra,
    }


def area(name, partial="No", zips="", statewide="No"):
    return {
        "County Name": name,
        "State": statewide,
        "Partial County": partial,
        d.ZIP_FIELD: zips,
    }


def subzip(name, payload):
    stream = io.BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr(name, payload)
    return stream.getvalue()


def table(name, data):
    text = io.StringIO()
    writer = csv.DictWriter(text, list(data[0]), delimiter="|", quoting=csv.QUOTE_NONE)
    writer.writeheader()
    writer.writerows(data)
    name = "RBIS." + name + "_20261020163407"
    return name + ".zip", subzip(name + ".dat", text.getvalue())


class TestPreliminaryRBIS(unittest.TestCase):
    def test_exclusions(self):
        relevant = [
            plan(),
            plan("33653ME0560006"),
            plan("91762NJ0070093", **{"Plan Published Indicator": "No"}),
            plan(**{"Plan Effective Date": "2027-11-01"}),
            plan(**{"Life Cycle Status Name": "Submitted "}),
        ]
        unrelated = [
            plan(**{k: v})
            for k, v in {
                "Market Coverage": "Small Group",
                "Dental Only Plan": "Yes",
                r"QHP\Non QHP": "Off the Exchange",
                "Plan Effective Date": "2026-01-01",
            }.items()
        ]
        selected, held = d.plans(relevant + unrelated, d.SCOPE)
        self.assertEqual(list(selected), ["36239KY1210069"])
        self.assertEqual(
            [r["reason"] for r in held],
            [
                "Community Health Options withdrawal",
                "unpublished",
                "nonannual",
                "unreviewed lifecycle",
            ],
        )

    def test_ambiguous_plan(self):
        for records in (
            [plan(), plan()],
            [plan(**{"Network ID": "ILN001"})],
            [plan(**{"HIOS Product ID": "36239KY122"})],
        ):
            with self.assertRaises(ValueError):
                d.plans(records, d.SCOPE)

    def test_separate_counties_and_cities(self):
        local = {
            "VA": {
                "51059": ["Fairfax County", "10"],
                "51600": ["Fairfax city", "10"],
                "51775": ["Salem city", "8"],
            }
        }
        ratings = [
            {
                "State": "Virginia",
                "Market": "Individual",
                "FIPS": f,
                "County": name,
                "Rating Area ID": n,
            }
            for f, name, n in [
                ("51059", "FAIRFAX", "10"),
                ("51600", "FAIRFAX CITY", "10"),
                ("51775", "SALEM", "8"),
                ("51515", "BEDFORD CITY", "6"),
            ]
        ]
        names, rates, _ = d.geography(ratings, local)
        self.assertEqual(names["VA"]["FAIRFAX"], "51059")
        self.assertEqual(names["VA"]["FAIRFAXCITY"], "51600")
        self.assertEqual(names["VA"]["SALEM"], "51775")
        self.assertNotIn("51515", rates)
        with self.assertRaises(ValueError):
            d.geography(ratings[1:], local)

    def test_zip3_only_rating(self):
        ratings = [
            {
                "State": "Massachusetts",
                "Market": "Individual",
                "FIPS": "",
                "Three Digit Zip": "010",
                "Rating Area ID": "1",
            }
        ]
        _, rates, prefixes = d.geography(
            ratings, {"MA": {"25001": ["Barnstable County", {"010": "1"}]}}
        )
        self.assertEqual(rates["25001"], "")
        self.assertEqual(prefixes, {"010": "1"})

    def test_partial_not_applied_to_whole_counties(self):
        sample = {
            "42027": area("CENTRE", "Yes", "16801,16802"),
            "42001": area("ADAMS", "No", "16801,16802"),
        }
        self.assertEqual(
            d.partial_zips("33709", sample, {}), {"42027": ["16801", "16802"]}
        )
        sample["42001"]["Partial County"] = "Yes"
        with self.assertRaises(ValueError):
            d.partial_zips("33709", sample, {})

    def test_zip_multiset_must_match(self):
        raw = "23015,23024,23024"
        entries = {
            "51085": area("HANOVER", "Yes", raw),
            "51109": area("LOUISA", "Yes", raw),
        }

        def carrier(zips):
            return {
                "carriers": [
                    {
                        "name": "Kaiser Foundation Health Plan of the Mid-Atlantic States",
                        "zips": zips,
                    }
                ]
            }

        guide = {"51085": carrier(["23015", "23024"]), "51109": carrier(["23024"])}
        self.assertEqual(
            d.partial_zips("95185", entries, guide),
            {"51085": ["23015", "23024"], "51109": ["23024"]},
        )
        guide["51085"] = carrier(["23015"])
        with self.assertRaises(ValueError):
            d.partial_zips("95185", entries, guide)

    def test_statewide_no_overlap(self):
        records = [area("", statewide="Yes")]
        self.assertEqual(
            d.resolve(
                "36239", "KY", records, {"KY": {"21001": [], "21003": []}}, {}, {}
            ),
            {"21001": [], "21003": []},
        )
        with self.assertRaises(ValueError):
            d.resolve("36239", "KY", records + [area("Adair")], {}, {}, {})

    def test_pinned_nested_zip_issuer_scope(self):
        # Two issuers can use the same local service area and network codes.
        rbis = io.BytesIO()
        with ZipFile(rbis, "w") as z:
            z.writestr(*table("INSURANCE_PLAN", [plan(), plan("72001KY0020002")]))
            z.writestr(
                *table(
                    "ISSUER_SERVICE_AREA",
                    [
                        {
                            **area("ADAIR"),
                            "Market": "Individual",
                            "HIOS Issuer ID": "36239",
                            "Service Area ID": "KYS006",
                        },
                        {
                            **area("ALLEN"),
                            "Market": "Individual",
                            "HIOS Issuer ID": "72001",
                            "Service Area ID": "KYS006",
                        },
                    ],
                )
            )
            z.writestr(
                *table(
                    "STATE_RATING_AREA",
                    [
                        {
                            "State": "Kentucky",
                            "Market": "Individual",
                            "FIPS": f,
                            "County": c,
                            "Rating Area ID": "4",
                        }
                        for f, c in (("21001", "ADAIR"), ("21003", "ALLEN"))
                    ],
                )
            )
        Path("build").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=Path("build")) as folder:
            dest = Path(folder)
            (dest / "data").mkdir()
            (dest / "data/KY.json").write_text(
                json.dumps(
                    {"21001": ["Adair County", "4"], "21003": ["Allen County", "4"]}
                )
            )
            archive = dest / "input.zip"
            archive.write_bytes(subzip("2026-10-20-RBIS.zip", rbis.getvalue()))
            with self.assertRaises(ValueError):
                d.review(archive, dest / "out", ["KY"])
            with (
                patch.object(d, "SHA", d.digest(archive)),
                patch.object(d, "SITE", dest),
            ):
                counts = d.review(archive, dest / "out", ["KY"])
                self.assertEqual(counts["KY"]["networks"], 2)
                with (dest / "out/offerings.csv").open() as f:
                    self.assertEqual(
                        [(r["issuer"], r["county"]) for r in csv.DictReader(f)],
                        [("36239", "21001"), ("72001", "21003")],
                    )
