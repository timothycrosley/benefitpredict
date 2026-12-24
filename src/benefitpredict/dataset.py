"""Offline, streaming access to the public Parquet tables."""

import json
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

Row = dict[str, Any]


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

    def counties(self) -> dict[str, str]:
        """Map county keys to names. Washington uses names as keys."""
        self._market()
        if self.state == "WA":
            return {
                row["county"]: row["county"]
                for row in self._rows(
                    "SELECT DISTINCT county FROM plans ORDER BY county", {}
                )
            }
        locations = json.loads((self.path / "counties.json").read_bytes())
        return {key: value[0] for key, value in locations["counties"].items()}

    def _county(self, county):
        self._market()
        if county is None:
            return None
        names = self.counties()
        if county in names:
            return county
        matches = [
            key
            for key, name in names.items()
            if name.casefold().removesuffix(" county")
            == str(county).casefold().removesuffix(" county")
        ]
        if len(matches) != 1:
            raise ValueError(
                f"Unknown or ambiguous county {county!r}. See counties() for valid keys."
            )
        return matches[0]

    def plans(
        self,
        county: str | None = None,
        *,
        year: int | None = None,
        plan_id: str | None = None,
        carrier: str | None = None,
    ) -> Iterator[Row]:
        """Yield offerings with decoded catalog terms, including unpriced plans."""
        source = "SELECT p.* FROM plans p"
        if self.state != "WA":
            source = """SELECT p.*, c.plan_json FROM plans p LEFT JOIN catalog c
                        USING (catalog, ordinal, year, plan_id)"""
        for row in self._rows(
            source,
            {
                "p.county": self._county(county),
                "p.year": year,
                "p.plan_id": plan_id,
                "p.carrier": carrier,
            },
        ):
            for key in ("plan_json", "benefits_json", "details_json"):
                if key in row:
                    raw = row.pop(key)
                    row[key.removesuffix("_json")] = json.loads(raw) if raw else None
            yield row

    def providers(
        self, county: str | None = None, *, city: str | None = None
    ) -> Iterator[Row]:
        """Yield practices, including the county-scoped provider identifier."""
        return self._rows(
            "SELECT * FROM providers", {"county": self._county(county), "city": city}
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
    ) -> Iterator[Row]:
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
            if evidence is not None:
                raise ValueError(
                    "Washington uses the link column instead of plan evidence"
                )
        if plan_id is not None or year is not None or evidence is not None:
            joins += " JOIN plans p USING (county, network)"
            columns += ", p.plan_id, p.year, p.carrier, p.name AS plan_name"
            filters.update({"p.plan_id": plan_id, "p.year": year})
            if self.state != "WA":
                columns += ", p.evidence, p.catalog, p.ordinal"
                filters["p.evidence"] = evidence
        for row in self._rows(f"SELECT {columns} FROM {joins}", filters):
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
