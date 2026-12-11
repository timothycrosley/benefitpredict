"""Washington ACA health plan cost-sharing definitions and out-of-pocket calculator."""

from __future__ import annotations

from costcare.models import CostEstimateLine, NegotiatedRateRecord, PlanCostSharing, ProcedureItem

# Known WA ACA Individual plan cost-sharing rules (can be extended or loaded from CMS PUF / WA Healthplanfinder)
KNOWN_WA_PLANS: dict[str, PlanCostSharing] = {
    "87718WA2150001": PlanCostSharing(
        carrier="regence",
        plan_id="87718WA2150001",
        plan_name="Bronze Essential 9000",
        metal_level="Bronze",
        network_name="Washington - Individual Connect (IZ)",
        plan_year=2027,
        deductible_individual=9000.0,
        oop_max_individual=12000.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.10,
        notes="2027 HSA-qualified plan: $0 virtual primary/urgent/mental health care, 4 upfront $60 in-person visits (deductible waived), then $9,000 deductible and 10% coinsurance up to $12,000 OOP max.",
    ),
    "87718WA2170004": PlanCostSharing(
        carrier="regence",
        plan_id="87718WA2170004",
        plan_name="Bronze Essential 9500",
        metal_level="Bronze",
        network_name="Washington - Individual Connect (IZ)",
        plan_year=2027,
        deductible_individual=9500.0,
        oop_max_individual=12000.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.10,
        notes="2027 HSA-qualified plan: $0 virtual care, 4 upfront $60 office visits, then $9,500 deductible and 10% coinsurance up to $12,000 OOP max.",
    ),
    "87718WA2150029": PlanCostSharing(
        carrier="regence",
        plan_id="87718WA2150029",
        plan_name="Bronze 8000",
        metal_level="Bronze",
        network_name="Washington - Individual Connect (IZ)",
        plan_year=2027,
        deductible_individual=8000.0,
        oop_max_individual=12000.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.50,
        notes="2027 HSA-qualified plan: $10 virtual care, $60 PCP / $120 specialist copays, $8,000 deductible.",
    ),
    "87718WA2170015": PlanCostSharing(
        carrier="regence",
        plan_id="87718WA2170015",
        plan_name="Regence Cascade Bronze",
        metal_level="Bronze",
        network_name="Washington - Individual Connect (IZ)",
        plan_year=2027,
        deductible_individual=7000.0,
        oop_max_individual=11800.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.40,
        notes="2027 WA Cascade Care standardized Bronze plan (HSA-qualified): $7,000 deductible, $11,800 OOP max, 40% coinsurance after deductible.",
    ),
    "87718WA2170014": PlanCostSharing(
        carrier="regence",
        plan_id="87718WA2170014",
        plan_name="Regence Cascade Silver",
        metal_level="Silver",
        network_name="Washington - Individual Connect (IZ)",
        plan_year=2027,
        deductible_individual=2800.0,
        oop_max_individual=11200.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.30,
        notes="2027 WA Cascade Care standardized Silver plan: $2,800 deductible, $11,200 OOP max, 30% coinsurance after deductible.",
    ),
    "87718WA2170013": PlanCostSharing(
        carrier="regence",
        plan_id="87718WA2170013",
        plan_name="Regence Cascade Complete Gold",
        metal_level="Gold",
        network_name="Washington - Individual Connect (IZ)",
        plan_year=2027,
        deductible_individual=1700.0,
        oop_max_individual=7000.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.20,
        notes="2027 WA Cascade Care standardized Gold plan: $1,700 deductible, $7,000 OOP max, 20% coinsurance after deductible.",
    ),
    "87718WA2150026": PlanCostSharing(
        carrier="regence",
        plan_id="87718WA2150026",
        plan_name="Gold 2400",
        metal_level="Gold",
        network_name="Washington - Individual Connect (IZ)",
        plan_year=2027,
        deductible_individual=2400.0,
        oop_max_individual=12000.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.10,
        notes="2027 Direct Gold plan: $10 virtual care, $10 PCP / $60 specialist copays, $2,400 deductible, 10% coinsurance.",
    ),
}


def get_plan_cost_sharing(
    plan_id: str,
    plan_name: str = "",
    carrier: str = "regence",
    *,
    deductible_override: float | None = None,
    coinsurance_override: float | None = None,
    oop_max_override: float | None = None,
) -> PlanCostSharing:
    """Return cost-sharing rules for a known plan, or construct sensible defaults."""
    base = KNOWN_WA_PLANS.get(plan_id)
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
