"""Offline, streaming access to the public Parquet tables."""

import hashlib
import json
import re
from collections.abc import Iterator
from decimal import Decimal
from functools import cached_property
from pathlib import Path
from typing import Any, BinaryIO

from . import pricing
from ._inpatient import INPATIENT
from .records import Plan, Price, Provider

Row = dict[str, Any]


def _sha256(stream: BinaryIO) -> str:
    """Hash a binary stream in bounded memory on Python 3.10 and later."""
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


_ADDITION_COLUMNS = {
    "supplement.parquet": "state,year,county,plan_id,kind,record_json",
    "listings.parquet": "state,year,county,plan_id,carrier,name,metal,plan_json",
    "participation.parquet": (
        "state,year,county,plan_id,network,code,provider,city,basis,role,modifier,"
        "cents,snapshot,directory_date,source_sha,billing_class,setting,"
        "disclosure_level,expiration_date,service_codes"
    ),
}


def _addition_hashes(folder: Path, state: str) -> dict[str, str]:
    path = folder / "additions.json"
    if not path.exists():
        return {}
    manifest = json.loads(path.read_bytes())
    if (
        not isinstance(manifest, dict)
        or manifest.get("state") != state
        or type(manifest.get("schema")) is not int
        or manifest["schema"] != 1
        or not isinstance(hashes := manifest.get("sha256"), dict)
        or not hashes.keys() <= _ADDITION_COLUMNS.keys()
        or any(
            not isinstance(h, str) or not re.fullmatch("[0-9a-f]{64}", h)
            for h in hashes.values()
        )
    ):
        raise ValueError("Invalid additions manifest")
    return hashes


def _verify_addition(path: Path, expected: str) -> None:
    with path.open("rb") as f:
        if _sha256(f) != expected:
            raise ValueError(f"Additions checksum mismatch for {path.name}")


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


class Dataset(pricing.Market):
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
        """Yield practice prices. Plan filters return one result per matching offering.

        Outside Washington, ``basis`` describes the source rates. A practice
        estimate in ``cents`` or ``usd`` can summarize multiple rates, even
        when only one amount is returned. Confirm the allowed amount for
        the individual clinician with the insurer.
        """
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
            sources = set(row.get("sources") or ())
            mixed = bool(sources & INPATIENT)
            inpatient = mixed and sources <= INPATIENT
            row["setting"] = (
                "inpatient"
                if inpatient
                else "mixed inpatient evidence"
                if mixed
                else None
            )
            row["billing_class"] = "institutional" if inpatient else None
            row["usd"] = tuple(Decimal(cents).scaleb(-2) for cents in row["cents"])
            yield row

    def _additions(self, name, county, year, plan_id, *, code=None, kind=None):
        import duckdb

        self._market()
        if year is not None and type(year) is not int:
            raise ValueError("Pass an integer plan year")
        if plan_id is not None and (
            not isinstance(plan_id, str) or not plan_id.strip()
        ):
            raise ValueError("Pass a nonempty plan ID")
        digest = _addition_hashes(self.path, self.state).get(name)
        if digest is None:
            return
        path = self.path / name
        _verify_addition(path, digest)
        # New FIPS codes may not yet have a name in the original county book.
        if county is not None and not re.fullmatch("[0-9]{5}", str(county)):
            county = self._county_fips(county)
        if county is not None and not isinstance(county, str):
            raise ValueError("Pass a county name or five-digit FIPS string")
        query = f"select {_ADDITION_COLUMNS[name]} from read_parquet(?, hive_partitioning=false) where state=?"
        params = [str(path), self.state]
        counties = (
            self._names
            if self.state == "WA" or (self.path / "counties.json").is_file()
            else {}
        )
        for column, value in (
            ("county", county),
            ("year", year),
            ("plan_id", plan_id),
            ("code", code),
            ("kind", kind),
        ):
            if value is not None:
                query += f" and {column}=?"
                params.append(value)
        with duckdb.connect(
            config={
                "autoinstall_known_extensions": False,
                "autoload_known_extensions": False,
                "threads": 1,
            }
        ) as db:
            cur = db.execute(query, params)
            names = [c[0] for c in cur.description]
            while batch := cur.fetchmany(512):
                for values in batch:
                    row = dict(zip(names, values))
                    row["county_name"] = counties.get(row["county"])
                    yield row

    def additional_listings(
        self,
        county: str | None = None,
        *,
        year: int | None = None,
        plan_id: str | None = None,
    ) -> Iterator[Row]:
        """Yield supplemental listings separately from plans(), preserving original details."""
        for row in self._additions("listings.parquet", county, year, plan_id):
            details = json.loads(row["plan_json"])
            if not isinstance(details, dict):
                raise TypeError("Unexpected supplemental plan details")
            row["details"] = details
            yield row

    def additional_details(
        self,
        county: str | None = None,
        *,
        year: int | None = None,
        plan_id: str | None = None,
        kind: str | None = None,
    ) -> Iterator[Row]:
        """Yield supplemental references, benefit terms and premium schedules by kind."""
        if kind is not None and (not isinstance(kind, str) or not kind.strip()):
            raise ValueError("Pass a nonempty detail kind")
        for row in self._additions(
            "supplement.parquet", county, year, plan_id, kind=kind
        ):
            row["record"] = json.loads(row["record_json"])
            yield row

    def historical_prices(
        self,
        code: str | None = None,
        *,
        county: str | None = None,
        year: int | None = None,
        plan_id: str | None = None,
    ) -> Iterator[Row]:
        """Yield historical billing observations. Product links are inferred.

        These rows do not establish participation, service delivery, current
        contract terms or patient cost. No rows are merged into prices().
        """
        if code is not None:
            if not isinstance(code, str) or not code.strip():
                raise ValueError("Pass a nonempty billing code string")
            code = code.strip().upper()
        for row in self._additions(
            "participation.parquet", county, year, plan_id, code=code
        ):
            if (
                row["disclosure_level"] not in ("plan", "product")
                or type(row["cents"]) is not int
                or row["cents"] <= 0
                or not isinstance(row["source_sha"], str)
                or not re.fullmatch("[0-9a-f]{64}", row["source_sha"])
            ):
                raise ValueError("Unexpected historical price evidence")
            row.update(
                usd=Decimal(row["cents"]).scaleb(-2),
                evidence="direct plan"
                if row["disclosure_level"] == "plan"
                else "inferred product",
                time_scope="historical",
                participation_confirmed=False,
                patient_estimate=False,
            )
            yield row

    def family_premiums(self, *, county: str, year: int, tier: str) -> Iterator[Row]:
        """Read gross monthly premiums for a named household tier.

        Pass a tier listed in this package's manifest. The filed household
        premium is a total, with no age scaling or subsidy applied. Verify
        household and plan eligibility with the exchange.
        """
        import duckdb

        if (
            not isinstance(county, str)
            or not re.fullmatch("[0-9]{5}", county)
            or type(year) is not int
            or not isinstance(tier, str)
        ):
            raise ValueError("Expected county FIPS, year and household tier")
        file = self.path / "family.parquet"
        if not file.is_file():
            raise FileNotFoundError("No local family premium schedules")
        manifest = json.loads((self.path.parent / "manifest.json").read_bytes())
        tiers = manifest.get("tiers")
        if not isinstance(tiers, list) or tier not in tiers:
            raise ValueError("Unknown household tier for this package")
        with file.open("rb") as stream:
            if _sha256(stream) != manifest.get("family", {}).get(self.state):
                raise ValueError("Family premium schedule checksum mismatch")
        with duckdb.connect(
            config={
                "autoinstall_known_extensions": False,
                "autoload_known_extensions": False,
            }
        ) as db:
            result = db.execute(
                """select * exclude(monthly_cents), monthly_cents as gross_cents
                   from read_parquet(?)
                   where state=? and county=? and year=? and tier=?
                   order by gross_cents, plan_id""",
                [str(file), self.state, county, year, tier],
            )
            names = [col[0] for col in result.description]
            values = result.fetchall()
            ids = [record[names.index("plan_id")] for record in values]
            if len(set(ids)) != len(ids):
                raise ValueError("Duplicate plan for household tier")
            for record in values:
                row = dict(zip(names, record))
                if type(row["gross_cents"]) is not int or row["gross_cents"] <= 0:
                    raise ValueError("Invalid household premium")
                row["gross_usd"] = Decimal(row["gross_cents"]).scaleb(-2)
                yield row

    def individual_premiums(
        self,
        *,
        county: str,
        age: int,
        year: int,
        tobacco: bool = False,
        zip3: str | None = None,
        zip5: str | None = None,
    ) -> Iterator[Row]:
        """Gross monthly rates for one person from an explicit local schedule.

        Availability at an individual ZIP and eligibility for any plan or
        benefit variant must be checked separately. No subsidy is applied.
        Alaska requires a ZIP prefix and California a full ZIP. Missing
        tobacco rates yield no quote.
        """
        import duckdb

        if (
            not isinstance(county, str)
            or not re.fullmatch("[0-9]{5}", county)
            or type(age) is not int
            or age < 0
            or type(year) is not int
            or type(tobacco) is not bool
        ):
            raise ValueError(
                "Expected county FIPS, nonnegative age, year and tobacco flag"
            )
        file = self.path / "individual.parquet"
        if not file.is_file():
            raise FileNotFoundError("No local individual premium schedules")
        manifest = json.loads((self.path.parent / "manifest.json").read_bytes())
        with file.open("rb") as stream:
            if _sha256(stream) != manifest["individual"][self.state]:
                raise ValueError("Individual premium schedule checksum mismatch")
        exact = manifest.get("requires_zip5") is True
        if (exact and self.state not in {"CA", "MD"}) or (
            self.state == "CA" and not exact
        ):
            raise ValueError("Invalid ZIP-specific rating metadata")
        if exact and (not isinstance(zip5, str) or not re.fullmatch("[0-9]{5}", zip5)):
            raise ValueError("A five-digit ZIP code is required for this package")
        if not exact and zip5 is not None:
            raise ValueError("This schedule does not use a ZIP code filter")
        regional = manifest.get("requires_zip3") is True
        if regional != (self.state == "AK"):
            raise ValueError("Invalid Alaska rating metadata")
        if regional and (
            not isinstance(zip3, str) or not re.fullmatch("[0-9]{3}", zip3)
        ):
            raise ValueError("A three-digit ZIP prefix is required for Alaska")
        if not regional and zip3 is not None:
            raise ValueError("This schedule does not use a ZIP prefix")
        band = "0-14" if age < 15 else "64+" if age >= 64 else str(age)
        with duckdb.connect(
            config={
                "autoinstall_known_extensions": False,
                "autoload_known_extensions": False,
            }
        ) as db:
            result = db.execute(
                """select * exclude(monthly_cents,tobacco_monthly_cents),
                    case when ? then tobacco_monthly_cents else monthly_cents end gross_cents
                 from read_parquet(?) where state=? and year=? and county=? and age_band=?
                 """
                + (" and zip3=?" if regional else "")
                + (" and list_contains(zips,?)" if exact else "")
                + " order by gross_cents,plan_id",
                [tobacco, str(file), self.state, year, county, band]
                + ([zip3] if regional else [])
                + ([zip5] if exact else []),
            )
            names = [col[0] for col in result.description]
            for values in result.fetchall():
                row = dict(zip(names, values))
                if row["standard_terms"]:
                    row["standard_terms"] = json.loads(row["standard_terms"])
                if row["gross_cents"] is None:
                    continue
                row["preliminary"] = bool(manifest.get("preliminary", False))
                row["schedule_limitations"] = manifest.get(
                    "limitations", manifest.get("scope")
                )
                row["gross_usd"] = Decimal(row["gross_cents"]).scaleb(-2)
                yield row

    def corroborated_prices(
        self, code: str, *, county: str, plan_id: str, year: int
    ) -> Iterator[Row]:
        """Read directory-supported billing units from a local evidence supplement.

        Check disclosure_level. Product prices are inferred for the listed plan.
        County must be a five-digit FIPS code. Missing evidence is unknown.
        A facility amount excludes separate professional charges.
        """
        import duckdb

        if not (
            isinstance(county, str)
            and re.fullmatch(r"[0-9]{5}", county)
            and isinstance(year, int)
            and isinstance(plan_id, str)
            and plan_id.strip()
            and isinstance(code, str)
            and code.strip()
        ):
            raise ValueError(
                "Specify a county FIPS code, year, plan ID and billing code"
            )
        path = self.path / "participation.parquet"
        if not path.is_file():
            raise FileNotFoundError(
                "This dataset has no local participation supplement"
            )
        manifest = json.loads((self.path.parent / "manifest.json").read_bytes())
        with path.open("rb") as f:
            if _sha256(f) != manifest["states"][self.state]["sha256"]:
                raise ValueError("Participation supplement checksum mismatch")
        with duckdb.connect(
            config={
                "autoinstall_known_extensions": False,
                "autoload_known_extensions": False,
            }
        ) as db:
            result = db.execute(
                """select * from read_parquet(?) where state=? and county=? and year=? and plan_id=? and code=?
                order by cents,provider,city,basis,role,source_sha""",
                [str(path), self.state, county, year, plan_id, code.strip().upper()],
            )
            columns = [c[0] for c in result.description]
            for values in result.fetchall():
                row = dict(zip(columns, values))
                row["usd"] = Decimal(row["cents"]).scaleb(-2)
                yield row

    def service_evidence(
        self, *, county: str, plan_id: str, code: str | None = None
    ) -> Iterator[Row]:
        """Return supported basket codes for one local plan, including historical routes.

        A missing row means no matched price in the local basket. Billing matches
        do not establish the patient's benefit, visit cost or eligibility.
        Baseline-only records carry the evidence route and snapshot dates.
        """
        if not re.fullmatch("[0-9]{5}", county) or not plan_id:
            raise ValueError("Expected county FIPS and plan ID")
        manifest = json.loads((self.path.parent / "manifest.json").read_bytes())
        index = manifest["service_index"]
        file = self.path / "services.parquet"
        basket = self.path.parent / "basket.parquet"
        for path, expected in (
            (file, index["markets"][self.state]),
            (basket, index["codes"]),
        ):
            with path.open("rb") as stream:
                if _sha256(stream) != expected:
                    raise ValueError("Service evidence checksum mismatch")
        with self.connect() as db:
            cursor = db.execute(
                """select s.*, b.category from read_parquet(?, hive_partitioning=false) s
                join read_parquet(?, hive_partitioning=false) b using(code)
                where state=? and county=? and plan_id=? and (? is null or s.code=?)
                order by s.code""",
                [str(file), str(basket), self.state, county, plan_id, code, code],
            )
            names = [c[0] for c in cursor.description]
            for values in cursor.fetchall():
                yield dict(zip(names, values, strict=True))

    def pharmacy_categories(self, *, variant: str, county: str) -> Row | None:
        """Return verified issuer category labels for an exact variant and county, without assigning drugs."""
        manifest = json.loads((self.path.parent / "manifest.json").read_bytes())
        checksum = manifest.get("issuer_categories", {}).get(self.state)
        if not checksum:
            return None
        raw = (self.path / "issuer-categories.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != checksum:
            raise ValueError("Issuer category checksum mismatch")
        data = json.loads(raw)
        record = data["plans"].get(variant.partition("-")[0])
        if (
            not record
            or record["variant"] != variant
            or county not in record["counties"]
        ):
            return None
        return {**record, "scope": data["scope"]}

    def pharmacy_design(self, *, variant: str, county: str) -> Row | None:
        """Return verified issuer tier labels for an exact variant and county, without assigning drugs."""
        manifest = json.loads((self.path.parent / "manifest.json").read_bytes())
        checksum = manifest.get("tier_designs", {}).get(self.state)
        if not checksum:
            return None
        raw = (self.path / "tier-designs.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != checksum:
            raise ValueError("Pharmacy design checksum mismatch")
        data = json.loads(raw)
        record = data["plans"].get(variant.partition("-")[0])
        if (
            not record
            or record["variant"] != variant
            or county not in record["counties"]
        ):
            return None
        return {**record, "scope": data["scope"], "channels": data["channels"]}

    def retail_pharmacies(
        self, *, plan_id: str, postal: str | None = None
    ) -> Iterator[Row]:
        """List reviewed directory sites independently of shopping-area geography."""
        if postal is not None and not re.fullmatch("[0-9]{5}", postal):
            raise ValueError("Expected five-digit pharmacy ZIP")
        manifest = json.loads((self.path.parent / "manifest.json").read_bytes())
        checksum = manifest.get("retail", {}).get(self.state)
        if not checksum:
            return
        raw = (self.path / "retail.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != checksum:
            raise ValueError("Retail directory checksum mismatch")
        data = json.loads(raw)
        report = data["report"]
        if plan_id not in report["plans"]:
            return
        for npi, (name, address, city, zip_code) in data["sites"].items():
            if postal is None or postal == zip_code:
                yield {
                    "plan_id": plan_id,
                    "npi": npi,
                    "name": name,
                    "address": address,
                    "city": city,
                    "state": self.state,
                    "postal": zip_code,
                    **{
                        key: report[key]
                        for key in (
                            "year",
                            "tier",
                            "source",
                            "updated",
                            "retrieved",
                            "scope",
                            "sha",
                        )
                    },
                }

    def service_zip_distances(
        self, *, county: str, plan_id: str, code: str, origin_zip: str
    ) -> Iterator[Row]:
        """Return all ZIP-area comparisons for a supported service.

        This local pilot uses Census reference points, never individual addresses.
        Same-area comparisons have no mileage. Unsupported lookups yield no results.
        """
        if not all(re.fullmatch("[0-9]{5}", value) for value in (county, origin_zip)):
            raise ValueError("Expected county FIPS and a five-digit ZIP area")
        manifest = json.loads((self.path.parent / "manifest.json").read_bytes())
        digest = manifest["service_index"].get("zip_distance", {}).get(self.state)
        if digest is None:
            return
        raw = (self.path / "zip-distance.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("ZIP area comparison checksum mismatch")
        evidence = json.loads(raw)
        area = evidence["counties"].get(county)
        if (
            not area
            or code not in area["plans"].get(plan_id, ())
            or origin_zip not in area["origins"]
        ):
            return
        tag = evidence.get("plan_sources", {}).get(plan_id)
        source = evidence["sources"][tag] if tag else evidence
        origins = area["origins"][origin_zip]
        choices = (
            {area["destination"]: origins}
            if "destination" in area
            else {z: origins[z] for z in area["plans"][plan_id][code]}
        )
        for destination, miles in sorted(choices.items()):
            same = origin_zip == destination
            if same != (miles is None):
                raise ValueError("Invalid ZIP distance scope")
            yield {
                "state": self.state,
                "county": county,
                "plan_id": plan_id,
                "code": code,
                "origin_zip": origin_zip,
                "practice_zip": destination,
                "same_area": same,
                "component": area.get("components", {}).get(plan_id, {}).get(code),
                "reference_miles": miles,
                "method": evidence["method"],
                "scope": source["scope"],
                "panel": tag,
                "source_sha": source.get("source_sha"),
                "snapshot": source.get("snapshot"),
                "directory_date": source.get("directory_date"),
            }

    def service_gaps(
        self, *, code: str | None = None, area: str | None = None
    ) -> Iterator[Row]:
        """Inspect missing listing counts by code and county classification.

        The local review uses all listings before clinical applicability checks.
        Proxy weights describe enrollment exposure, not a count of patients.
        """
        if area is not None and area not in {"metro", "nonmetro", "unknown"}:
            raise ValueError("Expected metro, nonmetro or unknown")
        folder = self.path.parent
        manifest = json.loads((folder / "manifest.json").read_bytes())
        path = folder / "service-gaps.csv"
        with path.open("rb") as stream:
            if _sha256(stream) != manifest["service_index"]["gaps"]:
                raise ValueError("Service gap checksum mismatch")
        with self.connect() as db:
            cursor = db.execute(
                """select * from read_csv(?, types={'code':'VARCHAR'}, hive_partitioning=false)
                where state=? and (? is null or code=?) and (? is null or area=?)
                order by missing_proxy desc, missing desc, area, code""",
                [str(path), self.state, code, code, area, area],
            )
            names = [c[0] for c in cursor.description]
            for values in cursor.fetchall():
                yield dict(zip(names, values, strict=True))

    def service_coverage(
        self, *, county: str | None = None, plan_id: str | None = None
    ) -> Iterator[Row]:
        """Read a local coverage checkpoint by county FIPS and plan identifier.

        Priced services include historical and inferred routes. Direct matches
        include fee schedules. Counts do not assert participation, eligibility
        at a particular ZIP, or the patient's cost. The three-biller field includes
        legacy practice keys. It cannot establish independent ownership.
        """
        file = self.path / "coverage.parquet"
        if county is not None and not re.fullmatch("[0-9]{5}", county):
            raise ValueError("Expected five-digit county FIPS")
        manifest = json.loads((self.path.parent / "manifest.json").read_bytes())
        with file.open("rb") as stream:
            if _sha256(stream) != manifest.get("coverage", {}).get(self.state):
                raise ValueError("Coverage checksum mismatch")
        with self.connect() as db:
            cursor = db.execute(
                """select * from read_parquet(?, hive_partitioning=false)
                where (? is null or county=?) and (? is null or plan_id=?)
                order by county,plan_id""",
                [str(file), county, county, plan_id, plan_id],
            )
            names = [c[0] for c in cursor.description]
            while batch := cursor.fetchmany(512):
                for values in batch:
                    row = dict(zip(names, values, strict=True))
                    if row["state"] != self.state:
                        raise ValueError("Coverage market mismatch")
                    yield row

    def plan_benefits(
        self, *, plan_id: str, county: str | None = None, year: int = 2027
    ) -> Iterator[Row]:
        """Read issuer exchange SBC terms from a private comparison checkpoint.

        Currently limited to Colorado RMHP standard designs. Returns one row
        per matching county FIPS. A missing row means unknown benefits. Amount
        pairs are [individual, family] in cents. Use the designated deductible
        only for designated providers when that tier exists. Read the complete
        office terms, conditions and separate drug exceptions before comparing.
        No patient costs, provider participation or enrollment are inferred.
        """
        if not isinstance(plan_id, str) or not plan_id.strip() or type(year) is not int:
            raise ValueError("Select one plan ID and year")
        if county is not None and (
            not isinstance(county, str) or not re.fullmatch("[0-9]{5}", county)
        ):
            raise ValueError("Expected five-digit county FIPS")
        manifest = json.loads((self.path.parent / "manifest.json").read_bytes())
        file = self.path / "plan_benefits.parquet"
        with file.open("rb") as stream:
            if manifest.get("private") is not True or _sha256(stream) != manifest.get(
                "plan_benefits", {}
            ).get(self.state):
                raise ValueError("Private plan benefits checksum mismatch")
        with self.connect() as db:
            cursor = db.execute(
                """select * from read_parquet(?,hive_partitioning=false)
                where plan_id=? and year=? and (? is null or county=?) order by county""",
                [str(file), plan_id, year, county, county],
            )
            names = [col[0] for col in cursor.description]
            for values in cursor.fetchall():
                row = dict(zip(names, values, strict=True))
                if row["state"] != self.state or row["contract"] != plan_id + "-01":
                    raise ValueError("Plan benefit scope mismatch")
                yield row

    def formulary(
        self,
        *,
        plan_id: str,
        rxnorm_id: str | None = None,
        drug_name: str | None = None,
        year: int = 2027,
    ) -> Iterator[Row]:
        """Read one plan's drug tiers from a private offline comparison checkpoint.

        Pass an exact RxNorm ID or a case-insensitive fragment of the drug name.
        Only exact ID lookups return withheld entries, with a reason in the status
        field and unknown cost-sharing and restriction fields. An undated feed
        describes the parent plan only and may have changed. Missing records
        mean unknown coverage. Confirm the strength, form, restrictions and
        pharmacy with the insurer. This table does not estimate patient costs.
        """
        if not isinstance(plan_id, str) or not plan_id.strip() or type(year) is not int:
            raise ValueError("Select one plan ID and year")
        if rxnorm_id is not None and (
            not isinstance(rxnorm_id, str) or not re.fullmatch("[1-9][0-9]*", rxnorm_id)
        ):
            raise ValueError("Expected an exact numeric RxNorm identifier")
        if drug_name is not None:
            if (
                not isinstance(drug_name, str)
                or not drug_name.strip()
                or rxnorm_id is not None
            ):
                raise ValueError("Use either a drug name or an exact RxNorm identifier")
            drug_name = " ".join(drug_name.split())
        manifest = json.loads((self.path.parent / "manifest.json").read_bytes())
        file = self.path / "formulary.parquet"
        with file.open("rb") as stream:
            if not manifest.get("private") or _sha256(stream) != manifest.get(
                "formulary", {}
            ).get(self.state):
                raise ValueError("Private formulary checksum mismatch")
        with self.connect() as db:
            cursor = db.execute(
                """select * from read_parquet(?,hive_partitioning=false)
                where plan_id=? and year=?
                  and ((? is null and status='listed') or rxnorm_id=?)
                  and (? is null or contains(lower(drug_name),lower(?)))
                order by lower(drug_name),rxnorm_id""",
                [str(file), plan_id, year, rxnorm_id, rxnorm_id, drug_name, drug_name],
            )
            names = [c[0] for c in cursor.description]
            while batch := cursor.fetchmany(512):
                for values in batch:
                    row = dict(zip(names, values, strict=True))
                    if row["state"] != self.state:
                        raise ValueError("Formulary market mismatch")
                    yield row

    def price_availability(
        self,
        code: str,
        *,
        county: str,
        plan_id: str,
        year: int,
        zip_code: str | None = None,
    ) -> Row:
        """Summarize local prices for one offering. Counts never prove participation."""
        if not county or not plan_id or not isinstance(year, int):
            raise ValueError("Select one county, plan ID and year")
        plans = list(self.plans(county, year=year, plan_id=plan_id, zip_code=zip_code))
        if len(plans) != 1:
            raise ValueError("Expected one offering for this location and year")
        plan = plans[0]
        units: dict[tuple[str, str, str | None], set[int]] = {}
        providers = set()
        dates = set()
        undated = 0
        for row in self.prices(code, county=county, plan_id=plan_id, year=year):
            providers.add(row["provider_id"])
            if row["basis"] == "negotiated":
                key = (row["role"], row["modifier"], row["setting"])
                units.setdefault(key, set()).add(row["provider_id"])
            if row["snapshot"] is None:
                undated += 1
            else:
                dates.add(row["snapshot"])
        return {
            "code": code.strip().upper(),
            "county": plan["county"],
            "plan_id": plan_id,
            "year": year,
            "network": plan["network"],
            "evidence": plan["evidence"],
            "organizations": len(providers),
            "comparable_organizations": max(map(len, units.values()), default=0),
            "earliest": min(dates, default=None),
            "latest": max(dates, default=None),
            "undated_rows": undated,
        }

    def directory(self, state: str | None = None) -> Iterator[Row]:
        """Yield decoded Medicaid directory records for one or all covered states."""
        if self.state != "medicaid":
            raise ValueError("Download 'medicaid' to query the directory")
        for row in self._rows(
            "SELECT directory FROM directory",
            {"state": state.upper() if state else None},
        ):
            yield json.loads(row["directory"])

    def _offerings(
        self, county: str, zipcode: str | None, year: int, care: pricing.Care
    ) -> list[Row]:
        prices = pricing._prices(self, county, care)
        return [
            pricing._plan(row, prices)
            for row in self.plans(county, year=year, zip_code=zipcode)
        ]
