"""Core Pydantic data models for benefitpredict."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ProviderLocation(BaseModel):
    """A healthcare provider or DME supplier location from CMS NPPES."""

    npi: str
    organization_name: str
    dba_names: list[str] = Field(default_factory=list)
    address: str = ""
    city: str = ""
    state: str = ""
    postal_code: str = ""
    phone: str = ""
    primary_taxonomy: str = ""


class PlanSummary(BaseModel):
    """A health plan discovered from a carrier's TiC MRF index."""

    carrier: str
    issuer_name: str
    plan_id: str
    plan_id_type: str = "hios"
    plan_name: str
    market_type: str = "individual"
    network_name: str = ""
    mrf_urls: list[str] = Field(default_factory=list)


class PlanCostSharing(BaseModel):
    """Cost-sharing rules for a Washington ACA health plan."""

    carrier: str
    plan_id: str
    plan_name: str
    metal_level: str
    network_name: str = ""
    plan_year: int = 2026
    deductible_individual: float
    oop_max_individual: float
    # DME / Medical Supplies benefit rules
    dme_subject_to_deductible: bool = True
    dme_coinsurance: float = 0.0  # e.g. 0.10 = 10% coinsurance after deductible; 0.0 = 0% after deductible
    dme_copay: float | None = None
    notes: str = ""


class ProcedureItem(BaseModel):
    """A billable medical procedure, service, or DME supply item (CPT/HCPCS)."""

    code: str
    code_type: str = "HCPCS"
    name: str
    category: str = "DME / CPAP Supplies"
    typical_annual_qty: int = 1
    replacement_schedule: str = ""
    preferred_modifier: str | None = None


class NegotiatedRateRecord(BaseModel):
    """A single negotiated rate extracted from a Transparency in Coverage MRF."""

    carrier: str
    plan_id: str
    network_name: str
    billing_code: str
    billing_code_type: str
    description: str = ""
    negotiated_rate: float
    negotiated_type: str = "negotiated"
    billing_class: str = ""
    service_codes: list[str] = Field(default_factory=list)
    billing_code_modifiers: list[str] = Field(default_factory=list)
    expiration_date: str = ""
    provider_group_id: int | str = ""
    business_name: str = ""
    tin: str = ""
    matched_npis: list[str] = Field(default_factory=list)
    source_file: str = ""
    last_updated_on: str = ""


class CostEstimateLine(BaseModel):
    """Estimated out-of-pocket cost for one procedure/supply item."""

    item: ProcedureItem
    rate: NegotiatedRateRecord | None = None
    quantity: int = 1
    unit_negotiated_rate: float | None = None
    total_allowed_amount: float | None = None
    patient_cost: float | None = None
    plan_pays: float | None = None
    deductible_applied: float | None = None
    coinsurance_applied: float | None = None
    note: str = ""
