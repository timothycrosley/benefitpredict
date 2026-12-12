"""Washington ACA health plan cost-sharing definitions and out-of-pocket calculator."""

from __future__ import annotations

from functools import cache

from benefitpredict.regions import DEFAULT_REGION, REGIONS
from benefitpredict.models import CostEstimateLine, NegotiatedRateRecord, PlanCostSharing, ProcedureItem


@cache
def _filed_plans(region: str) -> dict[str, PlanCostSharing]:
    """Equipment cost sharing for each regional marketplace plan, from its benefit summary."""
    market = REGIONS[region]
    design_for = market.module("benefits").design_for
    plans = {}
    for f in market.module("filings").marketplace_filings():
        _, design = design_for(f["id"], f["name"], f["metal"])
        dme = design["rules"]["dme"]
        plans[f["id"]] = PlanCostSharing(
            carrier=f["carrier"],
            plan_id=f["id"],
            plan_name=f["name"],
            metal_level=f["metal"],
            plan_year=2027,
            deductible_individual=design["deductible"],
            oop_max_individual=design["oop_max"],
            dme_subject_to_deductible=dme["ded"],
            dme_coinsurance=dme.get("coins", 0.0),
            dme_copay=dme.get("copay"),
            notes=design.get("stale", ""),
        )
    return plans


def get_plan_cost_sharing(
    plan_id: str,
    plan_name: str = "",
    carrier: str = "regence",
    *,
    region: str = DEFAULT_REGION,
    deductible_override: float | None = None,
    coinsurance_override: float | None = None,
    oop_max_override: float | None = None,
) -> PlanCostSharing:
    """Return cost-sharing rules for a known plan, or construct sensible defaults."""
    base = _filed_plans(region).get(plan_id)
    if base is None:
        # Infer deductible from plan name if present (e.g. "Bronze Essential 9000" -> 9000)
        inferred_ded = 0.0
        for token in plan_name.split():
            if token.isdigit() and int(token) >= 250:
                inferred_ded = float(token)
                break
        metal = "Unknown"
        for m in ("Bronze", "Silver", "Gold", "Platinum", "Catastrophic"):
            if m.lower() in plan_name.lower():
                metal = m
                break
        base = PlanCostSharing(
            carrier=carrier,
            plan_id=plan_id,
            plan_name=plan_name or plan_id,
            metal_level=metal,
            deductible_individual=inferred_ded,
            oop_max_individual=9200.0,
            dme_subject_to_deductible=True,
            dme_coinsurance=0.20,
            notes="Inferred cost-sharing rules; verify against Summary of Benefits & Coverage (SBC).",
        )

    updates: dict[str, float] = {}
    if deductible_override is not None:
        updates["deductible_individual"] = deductible_override
    if coinsurance_override is not None:
        updates["dme_coinsurance"] = coinsurance_override
    if oop_max_override is not None:
        updates["oop_max_individual"] = oop_max_override
    return base.model_copy(update=updates) if updates else base


def calculate_line_cost(
    item: ProcedureItem,
    rate: NegotiatedRateRecord | None,
    plan: PlanCostSharing,
    *,
    quantity: int = 1,
    deductible_met: float = 0.0,
    oop_met: float = 0.0,
) -> CostEstimateLine:
    """Calculate patient out-of-pocket cost for a single line item given deductible/OOP status."""
    if rate is None:
        return CostEstimateLine(
            item=item,
            rate=None,
            quantity=quantity,
            note="No in-network negotiated rate found for this provider/code",
        )

    allowed = round(rate.negotiated_rate * quantity, 2)
    remaining_oop = max(0.0, plan.oop_max_individual - oop_met)
    remaining_deductible = max(0.0, plan.deductible_individual - deductible_met)

    if remaining_oop <= 0.0:
        return CostEstimateLine(
            item=item,
            rate=rate,
            quantity=quantity,
            unit_negotiated_rate=rate.negotiated_rate,
            total_allowed_amount=allowed,
            patient_cost=0.0,
            plan_pays=allowed,
            deductible_applied=0.0,
            coinsurance_applied=0.0,
            note="Out-of-pocket maximum already met",
        )

    if plan.dme_subject_to_deductible:
        ded_applied = min(allowed, remaining_deductible)
        post_ded_amount = allowed - ded_applied
        coins_applied = round(post_ded_amount * plan.dme_coinsurance, 2)
        raw_patient_cost = ded_applied + coins_applied
    else:
        ded_applied = 0.0
        if plan.dme_copay is not None:
            raw_patient_cost = min(allowed, plan.dme_copay * quantity)
            coins_applied = 0.0
        else:
            coins_applied = round(allowed * plan.dme_coinsurance, 2)
            raw_patient_cost = coins_applied

    patient_cost = round(min(raw_patient_cost, remaining_oop), 2)
    plan_pays = round(max(0.0, allowed - patient_cost), 2)

    return CostEstimateLine(
        item=item,
        rate=rate,
        quantity=quantity,
        unit_negotiated_rate=rate.negotiated_rate,
        total_allowed_amount=allowed,
        patient_cost=patient_cost,
        plan_pays=plan_pays,
        deductible_applied=round(min(ded_applied, patient_cost), 2),
        coinsurance_applied=round(max(0.0, patient_cost - min(ded_applied, patient_cost)), 2),
    )


def select_best_rate(
    rates: list[NegotiatedRateRecord],
    preferred_modifier: str | None = None,
) -> NegotiatedRateRecord | None:
    """Pick the most relevant negotiated rate when multiple modifiers/service codes exist."""
    if not rates:
        return None

    # Prefer dollar-amount negotiated rates (not percentage/fee schedule placeholders)
    dollar_rates = [r for r in rates if r.negotiated_type in ("negotiated", "fee schedule", "derived")]
    pool = dollar_rates or rates

    if preferred_modifier:
        mod = preferred_modifier.upper()
        mod_matches = [r for r in pool if mod in [m.upper() for m in r.billing_code_modifiers]]
        if mod_matches:
            pool = mod_matches
        else:
            # Prefer unmodified rate if preferred modifier isn't present
            unmod = [r for r in pool if not r.billing_code_modifiers]
            if unmod:
                pool = unmod

    # Prefer professional/DME billing class over institutional if both exist
    prof = [r for r in pool if r.billing_class.lower() == "professional"]
    if prof:
        pool = prof

    # Return lowest deterministic negotiated rate among remaining candidates
    return sorted(pool, key=lambda r: (r.negotiated_rate, ",".join(r.billing_code_modifiers)))[0]
