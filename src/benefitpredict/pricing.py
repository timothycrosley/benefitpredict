"""Local pricing inputs and contract v1 transport. Calculations live in Rust."""

from __future__ import annotations

import json
import os
import re
import shutil
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any

from .records import Assistance, Charge, Plan, Price

if TYPE_CHECKING:
    from .dataset import Dataset

Money = int | float | Decimal
Record = dict[str, Any]
_VERSION = "0.2.0"
_MAX = 2**53 - 1


class EngineError(RuntimeError):
    """A calculation, version or native binding error. Inspect code for details."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def _cents(dollars: Money | None) -> int | None:
    if dollars is None:
        return None
    if type(dollars) is bool or not isinstance(dollars, (int, float, Decimal)):
        raise ValueError("Pass a dollar amount as an int, float or Decimal")
    amount = Decimal(str(dollars))
    if not amount.is_finite() or amount < 0 or amount.adjusted() > 13:
        raise ValueError("Expected finite nonnegative dollars in the supported range")
    if amount.is_zero():
        return 0
    if amount.adjusted() < -2:
        raise ValueError("Amounts must be exact to a cent")
    n, d = amount.as_integer_ratio()
    value, remainder = divmod(n * 100, d)
    if remainder or value > _MAX:
        raise ValueError("Amounts must be exact to a cent within the supported range")
    return value


def _dollars(cents: int | None) -> Decimal | None:
    if cents is None:
        return None
    if type(cents) is not int or not 0 <= cents <= _MAX:
        raise EngineError("invalid_response", "Expected nonnegative integer cents")
    return Decimal(f"{cents}e-2")


def _present(**values: Any) -> Record:
    return {k: v for k, v in values.items() if v is not None}


@dataclass(frozen=True)
class PriorSpending:
    """Year-to-date member payments and credited deductible amounts in dollars."""

    paid: Money = 0
    deductible: Money = 0
    rx_deductible: Money = 0
    rx_paid: Money = 0


@dataclass(frozen=True)
class Pregnancy:
    age: int
    ended: bool = False


@dataclass(frozen=True)
class Household:
    """Covered ages in claim member order. Income is annual household dollars."""

    county: str
    ages: Sequence[int]
    income: Money | None = None
    months: int = 12
    size: int | None = None
    zip_code: str | None = None
    no_federal: bool = False
    employer: bool = False
    medicare_clear: bool = False
    pregnancies: Sequence[Pregnancy] = ()
    prior: Sequence[PriorSpending] = ()

    def _wire(self) -> Record:
        if self.months is None or any(
            flag is None
            for flag in (self.employer, self.no_federal, self.medicare_clear)
        ):
            raise ValueError("Months and eligibility flags cannot be null")
        return _present(
            ages=list(self.ages),
            income_cents=_cents(self.income),
            months=self.months,
            size=self.size,
            zip_code=self.zip_code,
            no_federal=self.no_federal,
            employer=self.employer,
            medicare_clear=self.medicare_clear,
            pregnancies=[{"age": p.age, "ended": p.ended} for p in self.pregnancies],
            prior=[
                {
                    "paid_cents": _cents(p.paid),
                    "deductible_cents": _cents(p.deductible),
                    "rx_deductible_cents": _cents(p.rx_deductible),
                    "rx_paid_cents": _cents(p.rx_paid),
                }
                for p in self.prior
            ]
            or None,
        )


@dataclass(frozen=True)
class Claim:
    """One service in billing order. Supply dollars per occurrence or a practice key."""

    service: str
    allowed: Money | None = None
    member: int = 0
    count: int = 1
    days: int = 1
    code: str | None = None
    provider_id: int | None = None
    basis: str | None = None
    role: str | None = None
    modifier: str | None = None
    insulin: bool = False
    uncovered: bool = False
    cash: Money | None = None
    facility: Money | None = None

    def _wire(self) -> Record:
        if (
            self.service is None
            or self.member is None
            or self.days is None
            or self.count is None
        ):
            raise ValueError("Supply service, member, days and count")
        if type(self.uncovered) is not bool:
            raise ValueError("Use a boolean to confirm uncovered care")
        if type(self.insulin) is not bool:
            raise ValueError("Use a boolean to confirm insulin coverage")
        if self.code is not None and (
            not isinstance(self.code, str) or not re.fullmatch("[A-Z0-9]+", self.code)
        ):
            raise ValueError(
                "Supply a billing code as an uppercase alphanumeric string"
            )
        if self.code and re.fullmatch("D[0-9]{4}", self.code):
            raise ValueError(
                "Dental billing codes are outside the supported vocabulary"
            )
        if self.provider_id is not None:
            if (
                type(self.provider_id) is not int
                or self.provider_id < 0
                or not self.code
                or self.allowed is not None
            ):
                raise ValueError(
                    "Practice prices require a code, county-scoped provider ID and no allowed override"
                )
        elif any(x is not None for x in (self.basis, self.role, self.modifier)):
            raise ValueError("Practice price filters require a provider ID")
        return _present(
            service=self.service,
            member=self.member,
            count=self.count,
            days=self.days,
            code=self.code,
            insulin=self.insulin or None,
            uncovered=self.uncovered or None,
            cash_cents=_cents(self.cash),
            facility_cents=_cents(self.facility),
            allowed_cents=_cents(self.allowed),
            provenance=_present(
                provider_id=self.provider_id,
                basis=self.basis,
                role=self.role,
                modifier=self.modifier,
            )
            or None,
        )


@dataclass(frozen=True)
class Care:
    """Visit counts for member zero, then unresolved labels, then ordered claims."""

    primary_care: int = 0
    specialist: int = 0
    prescriptions: Sequence[str] = ()
    procedures: Sequence[str] = ()
    events: Sequence[Claim] = ()

    def _wire(self) -> list[Record]:
        result = []
        for service, count in (
            ("pcp", self.primary_care),
            ("specialist", self.specialist),
        ):
            if type(count) is not int or count < 0:
                raise ValueError("Visit counts must be nonnegative integers")
            if count:
                result.append(Claim(service, count=count)._wire())
        for labels in (self.procedures, self.prescriptions):
            if (
                not isinstance(labels, Sequence)
                or isinstance(labels, str)
                or any(not isinstance(s, str) or not s.strip() for s in labels)
            ):
                raise ValueError("Supply a sequence of nonempty strings")
        for name in self.prescriptions:
            result.append({"service": "prescription", "provenance": {"label": name}})
        result.extend(Claim("procedure", code=code)._wire() for code in self.procedures)
        if not isinstance(self.events, Sequence) or any(
            not isinstance(e, Claim) for e in self.events
        ):
            raise ValueError("Provide an ordered sequence of Claim objects")
        selected = {
            event.code for event in self.events if event.provider_id is not None
        }
        if any(code in selected for code in self.procedures) or any(
            event.code in selected
            and event.provider_id is None
            and event.allowed is None
            for event in self.events
        ):
            raise ValueError(
                "Do not mix practice-priced and unresolved uses of the same code"
            )
        result.extend(event._wire() for event in self.events)
        return result


@dataclass(frozen=True)
class Issue:
    code: str
    message: str


_AMOUNTS = (
    "gross_monthly",
    "monthly_premium",
    "subsidy",
    "premiums",
    "care",
    "annual_cost",
    "worst_case",
)
_KEYS = (
    "id",
    "name",
    "carrier",
    "metal",
    "network",
    "evidence",
    "year",
    "state",
    "county",
    "revision",
    "policy_version",
    "status",
    "estimated_limits",
)


@dataclass(frozen=True)
class Estimate:
    """One offering. Top-level money uses dollars. Nested wire fields retain units."""

    id: str
    name: str
    carrier: str
    metal: str
    network: str | None
    evidence: str | None
    year: int
    state: str
    county: str
    revision: str
    policy_version: str
    status: str
    estimated_limits: bool
    gross_monthly: Decimal | None
    monthly_premium: Decimal | None
    subsidy: Decimal | None
    premiums: Decimal | None
    care: Decimal | None
    annual_cost: Decimal | None
    worst_case: Decimal | None
    issues: tuple[Issue, ...]
    breakdown: list[Charge]
    assistance: Assistance
    provenance: Record
    engine_version: str = _VERSION

    def explain(self) -> str:
        def money(value: Decimal | None) -> str:
            return "unknown" if value is None else f"${value:,.2f}"

        lines = [
            f"{self.name} ({self.id}), {self.state} {self.county}, {self.year} — {self.status}",
            f"Monthly premium {money(self.gross_monthly)} less assistance {money(self.subsidy)} = {money(self.monthly_premium)}",
            f"Coverage period premiums {money(self.premiums)} + care {money(self.care)} = {money(self.annual_cost)}",
            f"Worst case {money(self.worst_case)}"
            + (" (estimated limits)" if self.estimated_limits else ""),
            *(f"{item.code}: {item.message}" for item in self.issues),
            f"Data {self.revision}, policy {self.policy_version}, engine {self.engine_version}",
        ]
        if any(line.get("estimated_rule") for line in self.breakdown):
            lines.append(
                "A charge uses a similar benefit. Confirm the exact rule with the insurer."
            )
        if self.state != "WA" and any(
            (source := line.get("provenance"))
            and source.get("provider_id") is not None
            and source.get("cents")
            for line in self.breakdown
        ):
            lines.append(
                "Practice estimates can summarize multiple rates. Confirm the "
                "allowed amount for your clinician with the insurer."
            )
        if any(
            (line.get("provenance") or {}).get("setting")
            in ("inpatient", "mixed inpatient evidence")
            for line in self.breakdown
        ):
            lines.append(
                "A practice estimate uses inpatient billing evidence. The amount "
                "may differ for outpatient care and may cover only part of a stay."
            )
        if self.provenance.get("partial_csr"):
            lines.append(
                "Reduced limits use base copays and coinsurance. Confirm the Silver variant."
            )
        if self.provenance.get("stale"):
            lines.append("The benefit schedule may be out of date.")
        if self.provenance.get("referral"):
            lines.append("Check referral requirements with the plan.")
        return "\n".join(lines)


def _quote(value: Record, market: Record) -> Estimate:
    try:
        if any(value[k] != market[k] for k in ("revision", "year", "state", "county")):
            raise ValueError
        if value["status"] not in ("complete", "incomplete") or (
            (value["status"] == "complete") != (value["annual_cost_cents"] is not None)
        ):
            raise ValueError
        return Estimate(
            **{k: value[k] for k in _KEYS},
            gross_monthly=_dollars(value["gross_monthly_cents"]),
            monthly_premium=_dollars(value["monthly_premium_cents"]),
            subsidy=_dollars(value["subsidy_cents"]),
            premiums=_dollars(value["premiums_cents"]),
            care=_dollars(value["care_cents"]),
            annual_cost=_dollars(value["annual_cost_cents"]),
            worst_case=_dollars(value["worst_case_cents"]),
            issues=tuple(Issue(i["code"], i["message"]) for i in value["issues"]),
            breakdown=value["breakdown"],
            assistance=value["assistance"],
            provenance=value["provenance"],
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise EngineError(
            "invalid_response", "Malformed or mismatched estimate"
        ) from exc


def execute(request: Record) -> Any:
    """Execute one local v1 request. Returns the wire result in native units."""
    try:
        import benefitpredict_native as native
    except (ImportError, OSError) as exc:
        raise EngineError(
            "missing_native",
            f"Install benefitpredict-native=={_VERSION} to run calculations",
        ) from exc
    if getattr(native, "__version__", None) != _VERSION:
        raise EngineError(
            "unsupported_version", "Install matching reader and native versions"
        )
    payload = json.dumps(request, allow_nan=False, separators=(",", ":"))
    try:
        raw = native.execute_json(payload)
    except Exception as exc:
        raise EngineError("native_failure", "Native calculation failed") from exc
    try:
        response = json.loads(raw)
        if (
            type(response["schema_version"]) is not int
            or response["schema_version"] != 1
            or response["engine_version"] != _VERSION
        ):
            raise EngineError("unsupported_version", "Incompatible engine response")
        if ("result" in response) == ("error" in response):
            raise ValueError
        if "error" in response:
            error = response["error"]
            raise EngineError(error["code"], error["message"])
        if response["result"] is None:
            raise ValueError
        return response["result"]
    except (TypeError, KeyError, ValueError) as exc:
        raise EngineError("invalid_response", "Malformed native response") from exc


def _prices(dataset: Dataset, county: str, care: Care) -> dict[str, Record]:
    """Select only unique rows and amounts. Never pick the cheapest component."""
    networks: dict[str, Record] = {}
    selections: dict[str, Record] = {}
    for claim in care.events:
        if claim.provider_id is None:
            continue
        code = claim.code
        assert code is not None  # validated before lookup
        selection = claim._wire()["provenance"]
        if code in selections:
            if selection != selections[code]:
                raise ValueError(
                    "Only one practice price selection per code is supported"
                )
            continue
        selections[code] = selection
        rows: dict[str, list[Price]] = {}
        for row in dataset.prices(
            code, county=county, provider_id=claim.provider_id, basis=claim.basis
        ):
            if claim.role is not None and row["role"] != claim.role:
                continue
            if claim.modifier is not None and row["modifier"] != claim.modifier:
                continue
            if row["network"]:
                rows.setdefault(row["network"], []).append(row)
        for network, matches in rows.items():
            if len(matches) != 1 or len(matches[0]["cents"]) != 1:
                continue
            row = matches[0]
            source: Record = {
                k: v for k, v in row.items() if v is not None and k != "usd"
            }
            if "snapshot" in source:
                source["snapshot"] = source["snapshot"].isoformat()
            networks.setdefault(network, {})[code] = {
                "allowed_cents": row["cents"][0],
                "provenance": source,
            }
    return networks


def _plan(row: Plan, prices: dict[str, Record]) -> Record:
    band = row["premiums"]
    if row["details"].get("id", row["plan_id"]) != row["plan_id"]:
        raise ValueError("Plan ID does not match its catalog entry")
    if row["premiums_by_area"] and not row["rating_area"]:
        raise ValueError("Supply a ZIP resolving the plan rating area")
    return {
        "id": row["plan_id"],
        **{
            key: row[key]
            for key in (
                "name",
                "carrier",
                "metal",
                "network",
                "standard",
                "evidence",
                "zips",
                "benefits",
                "details",
            )
        },
        "premiums_cents": None if band is None else [_cents(value) for value in band],
        "provenance": {
            k: row[k]
            for k in (
                "catalog",
                "ordinal",
                "rating_area",
                "network_name",
                "drugs",
                "design",
            )
            if row[k] is not None
        },
        "prices": prices.get(row["network"], {}) if row["network"] else {},
    }


class Market(ABC):
    """Shared comparison API for a single release of local offerings."""

    state: str
    revision: str

    @abstractmethod
    def _county_fips(self, county: str) -> str: ...

    @abstractmethod
    def _offerings(
        self, county: str, zipcode: str | None, year: int, care: Care
    ) -> list[Record]: ...

    def rank_plans(
        self,
        household: Household,
        care: Care | None = None,
        *,
        year: int,
    ) -> list[Estimate]:
        """Rank all offerings locally, keeping incomplete quotes visible."""
        req = request(self, household, care, year=year)
        return _ranked(execute(req), req["input"])

    def estimate(
        self,
        plan_id: str,
        household: Household,
        care: Care | None = None,
        *,
        year: int,
    ) -> Estimate:
        """Estimate one plan using the entire county for benchmark selection."""
        if not isinstance(plan_id, str) or not plan_id:
            raise ValueError("Supply a nonempty plan ID")
        req = request(self, household, care, year=year, plan_id=plan_id)
        quote = _quote(execute(req), req["input"])
        if quote.id != plan_id:
            raise EngineError("invalid_response", "Mismatched plan ID")
        return quote

    def simulate(
        self,
        households: Iterable[Household],
        care: Care | None = None,
        *,
        year: int,
        batch_size: int = 32,
        workers: int = 1,
    ) -> Simulation:
        """Lazily compare households sharing one billing sequence."""
        return Simulation(self, households, care, year, batch_size, workers)


def _location(dataset: Market, household: Household) -> tuple[str, str | None]:
    if not isinstance(household.county, str) or not household.county:
        raise ValueError("Supply a county name or five-digit FIPS string")
    if household.zip_code is not None and (
        not isinstance(household.zip_code, str)
        or not re.fullmatch("[0-9]{5}", household.zip_code)
    ):
        raise ValueError("Supply a five-digit ZIP string")
    return dataset._county_fips(household.county), household.zip_code


def _market(
    dataset: Market, location: tuple[str, str | None], care: Care, year: int
) -> Record:
    if type(year) is not int:
        raise ValueError("Supply an integer benefit year")
    county, zipcode = location
    events = care._wire()
    plans = dataset._offerings(county, zipcode, year, care)
    if not plans:
        raise EngineError(
            "no_plans", "No offerings for the selected county, ZIP and year"
        )
    return {
        "state": dataset.state,
        "county": county,
        "year": year,
        "revision": dataset.revision,
        "plans": plans,
        "care": events,
    }


def request(
    dataset: Market,
    household: Household,
    care: Care | None = None,
    *,
    year: int,
    plan_id: str | None = None,
) -> Record:
    """Build an offline v1 ranking or estimate request. Contains private inputs."""
    market = _market(
        dataset, _location(dataset, household), Care() if care is None else care, year
    )
    market["household"] = household._wire()
    if plan_id is not None:
        market["plan_id"] = plan_id
    return {
        "schema_version": 1,
        "operation": "rank_plans" if plan_id is None else "estimate",
        "input": market,
    }


def _ranked(values: Any, market: Record) -> list[Estimate]:
    if not isinstance(values, list) or len(values) > len(market["plans"]):
        raise EngineError("invalid_response", "Unexpected ranking length")
    quotes = [_quote(v, market) for v in values]
    if len({q.id for q in quotes}) != len(quotes) or not {q.id for q in quotes} <= {
        p["id"] for p in market["plans"]
    }:
        raise EngineError("invalid_response", "Unexpected plans in ranking")
    return quotes


@dataclass(frozen=True)
class Comparison:
    """A single household's quotes in rank order."""

    index: int
    plans: list[Estimate]


class Simulation:
    """Stream comparisons in input order. Generator inputs can be consumed once."""

    def __init__(
        self,
        dataset: Market,
        households: Iterable[Household],
        care: Care | None,
        year: int,
        batch_size: int,
        workers: int = 1,
    ):
        if type(workers) is not int or not 1 <= workers <= 32:
            raise ValueError("Expected 1 to 32 workers")
        self._workers = workers
        if type(batch_size) is not int or batch_size <= 0:
            raise ValueError("Expected positive batch size")
        self._dataset = dataset
        self._households = households
        self._care = Care() if care is None else care
        self._year = year
        self._batch_size = batch_size

    def __iter__(self) -> Iterator[Comparison]:
        # Requests are grouped within one input window. All groups from that
        # window finish in submission order before any later results arrive.
        ready: dict[int, Comparison] = {}
        next_index = 0
        for comparison in self._comparisons():
            ready[comparison.index] = comparison
            while next_index in ready:
                yield ready.pop(next_index)
                next_index += 1

    def _comparisons(self) -> Iterator[Comparison]:
        if self._workers == 1:
            for request in self._requests():
                yield from self._results(request, execute(request[1]))
            return

        # Only native batches run concurrently. Consume iterators and perform
        # county lookups here, keeping at most one pending batch per worker.
        from collections import deque
        from concurrent.futures import Future, ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=self._workers) as pool:
            pending: deque[tuple[tuple[list[int], Record], Future[Any]]] = deque()
            for request in self._requests():
                pending.append((request, pool.submit(execute, request[1])))
                if len(pending) == self._workers:
                    batch, future = pending.popleft()
                    yield from self._results(batch, future.result())
            while pending:
                batch, future = pending.popleft()
                yield from self._results(batch, future.result())

    @staticmethod
    def _results(batch: tuple[list[int], Record], values: Any) -> Iterator[Comparison]:
        indices, request = batch
        market = request["input"]
        if not isinstance(values, list) or len(values) != len(market["households"]):
            raise EngineError("invalid_response", "Unexpected simulation length")
        for index, quotes in zip(indices, values):
            yield Comparison(index, _ranked(quotes, market))

    def _requests(self) -> Iterator[tuple[list[int], Record]]:
        # Limit reuse to this iteration, including its care, year and release.
        @lru_cache(maxsize=8)
        def market(location: tuple[str, str | None]) -> Record:
            return _market(self._dataset, location, self._care, self._year)

        has_practice = any(c.provider_id is not None for c in self._care.events)
        first_county = None
        households = enumerate(self._households)
        while True:
            groups: dict[tuple[str, str | None], list[tuple[int, Record]]] = {}
            for index, household in islice(households, self._batch_size):
                location = _location(self._dataset, household)
                first_county = first_county or location[0]
                if has_practice and location[0] != first_county:
                    raise ValueError(
                        "County-scoped provider IDs require separate simulations per county"
                    )
                groups.setdefault(location, []).append((index, household._wire()))
            if not groups:
                return
            for location, rows in groups.items():
                yield (
                    [i for i, _ in rows],
                    {
                        "schema_version": 1,
                        "operation": "simulate",
                        "input": dict(
                            market(location), households=[h for _, h in rows]
                        ),
                    },
                )

    def records(self) -> Iterator[Record]:
        """Flat results without household inputs or detailed claims."""
        for comparison in self:
            for rank, plan in enumerate(comparison.plans, 1):
                yield dict(
                    household_index=comparison.index,
                    rank=rank,
                    **{
                        key: getattr(plan, key)
                        for key in (*_KEYS, *_AMOUNTS, "engine_version")
                    },
                    issue_codes=[i.code for i in plan.issues],
                )

    def to_pandas(self):
        import pandas

        return pandas.DataFrame.from_records(self.records())

    def to_arrow(self):
        import pyarrow

        return pyarrow.Table.from_pylist(list(self.records()))

    def to_polars(self):
        import polars

        return polars.from_dicts(list(self.records()), infer_schema_length=None)

    def to_parquet(self, path: str | Path) -> None:
        """Export a local, new Parquet file with nullable DECIMAL dollar amounts."""
        import duckdb

        target = Path(path).absolute()
        if target.exists():
            raise FileExistsError(target)
        columns = {
            "household_index": "BIGINT",
            "rank": "BIGINT",
            **{key: "VARCHAR" for key in _KEYS},
            "year": "INTEGER",
            "estimated_limits": "BOOLEAN",
            **{key: "DECIMAL(18,2)" for key in _AMOUNTS},
            "engine_version": "VARCHAR",
            "issue_codes": "VARCHAR[]",
        }
        with TemporaryDirectory(dir=target.parent) as folder:
            lines = Path(folder) / "rows.jsonl"
            output = Path(folder) / "result.parquet"
            with lines.open("w", encoding="utf-8") as stream:
                for row in self.records():
                    stream.write(json.dumps(row, default=str) + "\n")
            with duckdb.connect(
                config={
                    "autoinstall_known_extensions": False,
                    "autoload_known_extensions": False,
                }
            ) as db:
                if lines.stat().st_size:
                    table = db.read_json(
                        str(lines), columns=columns, format="newline_delimited"
                    )
                else:
                    # Keep the same types even when no households or plans matched.
                    fields = ", ".join(
                        f'NULL::{kind} AS "{key}"' for key, kind in columns.items()
                    )
                    table = db.sql(f"SELECT {fields} WHERE FALSE")
                table.to_parquet(str(output))
            _publish_parquet(output, target)


def _publish_parquet(output: Path, target: Path) -> None:
    """Prefer atomic creation. Exclusive copy also refuses concurrent writers."""
    try:
        os.link(output, target)
        return
    except FileExistsError:
        raise
    except (OSError, NotImplementedError):
        # Some local and network filesystems do not implement hard links.
        pass
    with output.open("rb") as source:
        destination = target.open("xb")
        try:
            with destination:
                shutil.copyfileobj(source, destination)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
