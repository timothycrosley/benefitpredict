"""Base interface for Washington ACA health insurance carrier MRF adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod

from benefitpredict.regions import DEFAULT_REGION, REGIONS
from benefitpredict.models import PlanSummary


class CarrierAdapter(ABC):
    """Abstract base class for carrier Transparency in Coverage (TiC) adapters."""

    carrier_id: str
    display_name: str
    region: str = DEFAULT_REGION

    @abstractmethod
    def list_plans(
        self,
        *,
        market_type: str = "individual",
        refresh: bool = False,
        include_all_files: bool = False,
    ) -> list[PlanSummary]:
        """Return plans and their associated in-network MRF URLs."""

    def filed_plans(self, mrf_urls: list[str], *, issuer_name: str, network_name: str) -> list[PlanSummary]:
        """Regional plans from the state filings, for insurers whose price index omits plan ids."""
        return [
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name=issuer_name,
                plan_id=f["id"],
                plan_name=f["name"],
                network_name=network_name,
                mrf_urls=mrf_urls,
            )
            for f in REGIONS[self.region].module("filings").marketplace_filings()
            if f["carrier"] == self.carrier_id
        ]

    def find_plan(
        self,
        query: str,
        *,
        market_type: str = "individual",
        refresh: bool = False,
        include_all_files: bool = False,
    ) -> PlanSummary:
        """Find a single plan by HIOS ID or name tokens (e.g. 'Bronze 9000')."""
        plans = self.list_plans(
            market_type=market_type,
            refresh=refresh,
            include_all_files=include_all_files,
        )
        q = query.strip().lower()
        # 1. Exact HIOS ID or exact plan name match
        for p in plans:
            if p.plan_id.lower() == q or p.plan_name.lower() == q:
                return p
        # 2. All whitespace-separated tokens appear in plan_name or plan_id
        tokens = q.split()
        matches = [
            p
            for p in plans
            if all(t in p.plan_name.lower() or t in p.plan_id.lower() for t in tokens)
        ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            # Prefer shortest plan name (most specific match)
            matches.sort(key=lambda p: (len(p.plan_name), p.plan_id))
            return matches[0]

        available = ", ".join(f"{p.plan_name} ({p.plan_id})" for p in plans[:10])
        raise ValueError(
            f"No {self.display_name} plan matched '{query}'. Sample plans: {available}"
        )
