"""Reader dictionary shapes and nested engine results. No runtime conversion."""

from datetime import date
from decimal import Decimal
from typing import Any, TypedDict


class MarketRow(TypedDict):
    state: str
    county: str
    county_name: str


class Plan(MarketRow):
    plan_id: str
    year: int
    name: str
    carrier: str
    metal: str | None
    standard: bool | None
    network: str | None
    network_name: str | None
    evidence: str | None
    rating_area: str | None
    catalog: str | None
    ordinal: int | None
    premiums: tuple[Decimal | None, ...] | None
    premiums_by_area: dict[str, tuple[Decimal | None, ...]] | None
    zips: list[str] | None
    design: str | None
    drugs: str | None
    benefits: dict[str, Any] | None
    details: dict[str, Any]


class Provider(MarketRow):
    provider_id: int
    provider: str
    city: str | None
    offices: int | None
    referral_networks: list[str] | None


class Price(Provider):
    setting: str | None
    billing_class: str | None
    code: str
    network: str
    cents: list[int]
    usd: tuple[Decimal, ...]
    basis: str
    role: str
    modifier: str
    snapshot: date
    link: str | None
    scope: str | None
    coverage: str | None
    sources: list[str] | None
    referral: bool | None
    group_id: str | None
    evidence: str | None
    catalog: str | None
    ordinal: int | None
    year: int | None
    plan_id: str | None
    carrier: str | None
    plan_name: str | None


class Assistance(TypedDict, total=False):
    state: str
    year: int
    status: str
    covered: list[int]
    credit_cents: int | None
    state_credit_cents: int | None
    benchmark_cents: int | None
    variant: str | None
    fpl_percent: float | None
    issues: list[dict[str, str]]


class Charge(TypedDict, total=False):
    event: int
    occurrence: int
    member: int
    service: str
    code: str | None
    rule: Any
    allowed_cents: int
    owe_cents: int
    payment: dict[str, int | bool]
    member_remaining: dict[str, Any]
    family_remaining: dict[str, Any]
    provenance: dict[str, Any] | None
    uncovered: bool
    estimated_rule: bool
    hospital: dict[str, Any]
