"""Offline, streaming access to the public Parquet tables."""

import json
import re
from collections.abc import Iterable, Iterator
from decimal import Decimal
from functools import cached_property
from pathlib import Path
from typing import Any

from . import pricing
from .records import Plan, Price, Provider

Row = dict[str, Any]


# The WA release keys all three tables by bare name. Keep the mapping
# independent of which counties happen to have plans in a particular release.
_WA_FIPS = {
    "Adams": "53001",
    "Asotin": "53003",
    "Benton": "53005",
    "Chelan": "53007",
    "Clallam": "53009",
    "Clark": "53011",
    "Columbia": "53013",
    "Cowlitz": "53015",
    "Douglas": "53017",
    "Ferry": "53019",
    "Franklin": "53021",
    "Garfield": "53023",
    "Grant": "53025",
    "Grays Harbor": "53027",
    "Island": "53029",
    "Jefferson": "53031",
    "King": "53033",
    "Kitsap": "53035",
    "Kittitas": "53037",
    "Klickitat": "53039",
    "Lewis": "53041",
    "Lincoln": "53043",
    "Mason": "53045",
    "Okanogan": "53047",
    "Pacific": "53049",
    "Pend Oreille": "53051",
    "Pierce": "53053",
    "San Juan": "53055",
    "Skagit": "53057",
    "Skamania": "53059",
    "Snohomish": "53061",
    "Spokane": "53063",
    "Stevens": "53065",
    "Thurston": "53067",
    "Wahkiakum": "53069",
    "Walla Walla": "53071",
    "Whatcom": "53073",
    "Whitman": "53075",
    "Yakima": "53077",
}


def _premiums(row, book, rates, zip_code):
    """Resolve a catalog's rating area without guessing between ZIP-specific bands."""
    bands = {
        key: tuple(Decimal(n).scaleb(-2) if n is not None else None for n in band)
        for key, band in rates.items()
    }
    areas = book.get("catalogs", {}).get(row["catalog"], {}).get("areas")
    if not areas:
        location = book["counties"][row["county"]]
        areas = location[1] if len(location) > 1 else None
    if isinstance(areas, dict):
        area = areas.get(zip_code) or areas.get(zip_code[:3]) if zip_code else None
    else:
        area = areas
    row["rating_area"] = area
    row["premiums_by_area"] = bands
    row["premiums"] = bands.get(area)


class Dataset:
    """One downloaded market or the national Medicaid document directory."""

    def __init__(self, path: Path):
        self.path = path
        self.state = path.name
        self.revision = path.parent.name

    def connect(self):
        """Return a fresh DuckDB connection with local views for custom SQL."""
        import duckdb

        db = duckdb.connect(
            config={
                "autoinstall_known_extensions": False,
                "autoload_known_extensions": False,
            }
        )
        for name in ("plans", "providers", "prices", "catalog", "directory"):
            file = self.path / f"{name}.parquet"
            if file.is_file():
                db.read_parquet(str(file)).create_view(name)
        return db

    def _rows(self, source, filters):
        clauses = [
            f"{column} = ?" for column, value in filters.items() if value is not None
        ]
        values = [value for value in filters.values() if value is not None]
        sql = source + (" WHERE " + " AND ".join(clauses) if clauses else "")
        with self.connect() as db:
            cursor = db.execute(sql, values)
            names = [column[0] for column in cursor.description]
            while batch := cursor.fetchmany(512):
                for record in batch:
                    yield dict(zip(names, record))

    def _market(self):
        if self.state == "medicaid":
            raise ValueError("Use directory() on the Medicaid dataset")

    def metadata(self) -> Row:
        """Read release metadata, including rating areas and catalog references where available."""
        names = ("counties", "snapshot", "directory")
        data = {"state": self.state, "revision": self.revision}
        for name in names:
            file = self.path / f"{name}.json"
            if file.is_file():
                data[name] = json.loads(file.read_bytes())
        return data

    def codes(self, county: str | None = None) -> list[str]:
        """List distinct priced billing keys, optionally restricted to one county."""
        rows = self._rows(
            "SELECT DISTINCT code FROM prices", {"county": self._county(county)}
        )
        return sorted(row["code"] for row in rows)

    @cached_property
    def _book(self):
        return json.loads((self.path / "counties.json").read_bytes())

    @cached_property
    def _names(self):
        if self.state == "WA":
            # A county can have provider prices without any plan offerings.
            return {fips: f"{name} County" for name, fips in _WA_FIPS.items()}
        return {key: value[0] for key, value in self._book["counties"].items()}

    def counties(self) -> dict[str, str]:
        """Map five-digit FIPS strings to county names in every market."""
        self._market()
        return self._names.copy()

    def _county_fips(self, county):
        self._market()
        if county is None:
            return None
        if county not in self._names:
            matches = [
                key
                for key, name in self._names.items()
                if name.casefold().removesuffix(" county")
                == str(county).casefold().removesuffix(" county")
            ]
            if len(matches) != 1:
                raise ValueError(
                    f"Unknown or ambiguous county {county!r}. See counties() for valid keys."
                )
            county = matches[0]
        return county

    def _county(self, county):
        county = self._county_fips(county)
        if county is None:
            return None
        return (
            self._names[county].removesuffix(" County")
            if self.state == "WA"
            else county
        )

    def _market_rows(self, source, filters, optional=()):
        for row in self._rows(source, filters):
            if self.state == "WA":
                row["county"] = _WA_FIPS[row["county"]]
            row["state"] = self.state
            row["county_name"] = self._names[row["county"]]
            for key in optional:
                row.setdefault(key, None)
            yield row

    def plans(
        self,
        county: str | None = None,
        *,
        year: int | None = None,
        plan_id: str | None = None,
        carrier: str | None = None,
        zip_code: str | None = None,
    ) -> Iterator[Plan]:
        """Yield offerings with decoded catalog terms, including unpriced plans."""
        if zip_code is not None and (
            county is None or not re.fullmatch("[0-9]{5}", zip_code)
        ):
            raise ValueError("Supply a county and a five-digit ZIP string")
        source = "SELECT p.* FROM plans p"
        if self.state != "WA":
            source = """SELECT p.*, c.plan_json FROM plans p LEFT JOIN catalog c
                        USING (catalog, ordinal, year, plan_id)"""
        for row in self._market_rows(
            source,
            {
                "p.county": self._county(county),
                "p.year": year,
                "p.plan_id": plan_id,
                "p.carrier": carrier,
            },
            (
                "standard",
                "design",
                "drugs",
                "catalog",
                "ordinal",
                "evidence",
                "premiums_by_area",
                "rating_area",
                "metal",
                "network_name",
            ),
        ):
            if self.state == "WA":
                row["benefits"] = json.loads(row.pop("benefits_json") or "null")
                details = json.loads(row.pop("details_json") or "{}") or {}
                band = row.get("premiums")
                row["premiums"] = (
                    tuple(
                        n if n is None or isinstance(n, Decimal) else Decimal(str(n))
                        for n in band
                    )
                    if band
                    else None
                )
            else:
                details = json.loads(row.pop("plan_json") or "{}") or {}
                row["benefits"] = details.pop("benefits", None)
                _premiums(row, self._book, details.pop("rates", {}), zip_code)
            row["zips"] = details.pop("zips", None)
            if zip_code and row["zips"] is not None and zip_code not in row["zips"]:
                continue
            row["details"] = details
            yield row

    def providers(
        self, county: str | None = None, *, city: str | None = None
    ) -> Iterator[Provider]:
        """Yield practices, including the county-scoped provider identifier."""
        return self._market_rows(
            "SELECT * FROM providers",
            {"county": self._county(county), "city": city},
            ("offices", "referral_networks"),
        )

    def prices(
        self,
        code: str,
        *,
        county: str | None = None,
        plan_id: str | None = None,
        year: int | None = None,
        network: str | None = None,
        basis: str | None = None,
        provider_id: int | None = None,
        evidence: str | None = None,
    ) -> Iterator[Price]:
        """Yield practice prices. Plan filters return one result per matching offering."""
        if not isinstance(code, str) or not code.strip():
            raise ValueError(
                "Pass a billing code as a nonempty string to preserve leading zeros"
            )
        filters = {
            "r.code": code.strip().upper(),
            "r.county": self._county(county),
            "r.network": network,
            "r.basis": basis,
            "r.provider_id": provider_id,
        }
        columns = "r.*, v.* EXCLUDE (county, provider_id)"
        joins = "prices r JOIN providers v USING (county, provider_id)"
        if self.state == "WA":
            columns += ", list_contains(v.referral_networks, r.network) AS referral"
            columns += ", r.link AS evidence"
            filters["r.link"] = evidence
        plan_evidence = self.state != "WA" and evidence is not None
        if plan_id is not None or year is not None or plan_evidence:
            joins += " JOIN plans p USING (county, network)"
            columns += ", p.plan_id, p.year, p.carrier, p.name AS plan_name"
            filters.update({"p.plan_id": plan_id, "p.year": year})
            if self.state != "WA":
                columns += ", p.evidence, p.catalog, p.ordinal"
                filters["p.evidence"] = evidence
        for row in self._market_rows(
            f"SELECT {columns} FROM {joins}",
            filters,
            (
                "group_id",
                "coverage",
                "link",
                "scope",
                "sources",
                "offices",
                "referral_networks",
                "referral",
                "evidence",
                "catalog",
                "ordinal",
                "year",
                "plan_id",
                "carrier",
                "plan_name",
            ),
        ):
            row["usd"] = tuple(Decimal(cents).scaleb(-2) for cents in row["cents"])
            yield row

    def directory(self, state: str | None = None) -> Iterator[Row]:
        """Yield decoded Medicaid directory records for one or all covered states."""
        if self.state != "medicaid":
            raise ValueError("Download 'medicaid' to query the directory")
        for row in self._rows(
            "SELECT directory FROM directory",
            {"state": state.upper() if state else None},
        ):
            yield json.loads(row["directory"])

    def rank_plans(
        self,
        household: pricing.Household,
        care: pricing.Care | None = None,
        *,
        year: int,
    ) -> list[pricing.Estimate]:
        """Rank all offerings locally, keeping incomplete quotes visible."""
        req = pricing.request(self, household, care, year=year)
        return pricing._ranked(pricing.execute(req), req["input"])

    def estimate(
        self,
        plan_id: str,
        household: pricing.Household,
        care: pricing.Care | None = None,
        *,
        year: int,
    ) -> pricing.Estimate:
        """Estimate one plan using the entire county for benchmark selection."""
        if not isinstance(plan_id, str) or not plan_id:
            raise ValueError("Supply a nonempty plan ID")
        req = pricing.request(self, household, care, year=year, plan_id=plan_id)
        quote = pricing._quote(pricing.execute(req), req["input"])
        if quote.id != plan_id:
            raise pricing.EngineError("invalid_response", "Mismatched plan ID")
        return quote

    def simulate(
        self,
        households: Iterable[pricing.Household],
        care: pricing.Care | None = None,
        *,
        year: int,
        batch_size: int = 32,
        workers: int = 1,
    ) -> pricing.Simulation:
        """Lazily compare households sharing one billing sequence."""
        return pricing.Simulation(self, households, care, year, batch_size, workers)
