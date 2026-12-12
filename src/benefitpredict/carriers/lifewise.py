"""LifeWise Health Plan of Washington Transparency in Coverage MRF adapter."""

from __future__ import annotations

import httpx

from benefitpredict.cache import cache_index_json, load_cached_index_json
from benefitpredict.carriers.base import CarrierAdapter
from benefitpredict.models import PlanSummary

LIFEWISE_MRF_BASE = (
    "https://mrf.healthsparq.com/premera-egress.nophi.kyruushsq.com/prd/mrf/LIFEWISE_I/LIFEWISE/"
)
LIFEWISE_METADATA_URL = LIFEWISE_MRF_BASE + "latest_metadata.json"


class LifeWiseWAAdapter(CarrierAdapter):
    """Adapter for LifeWise Health Plan of Washington ACA Individual plans."""

    carrier_id = "lifewise"
    display_name = "LifeWise Health Plan of Washington"

    def fetch_metadata(self, *, refresh: bool = False, timeout: float = 30.0) -> dict:
        """Fetch (or load cached) LifeWise WA HealthSparq latest_metadata.json."""
        cache_name = "lifewise_wa_latest_metadata"
        if not refresh:
            cached = load_cached_index_json(cache_name)
            if cached is not None:
                return cached

        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(LIFEWISE_METADATA_URL)
            resp.raise_for_status()
            data = resp.json()

        cache_index_json(cache_name, data)
        return data

    def list_plans(
        self,
        *,
        market_type: str = "individual",
        refresh: bool = False,
        include_all_files: bool = False,
    ) -> list[PlanSummary]:
        """List LifeWise WA plans from HealthSparq MRF metadata."""
        meta = self.fetch_metadata(refresh=refresh)
        plans_by_key: dict[tuple[str, str], PlanSummary] = {}

        for f in meta.get("files", []):
            if f.get("fileSchema") != "IN_NETWORK_RATES":
                continue
            file_path = str(f.get("filePath", "")).strip()
            if not file_path:
                continue
            full_url = LIFEWISE_MRF_BASE + file_path

            for p in f.get("reportingPlans", []):
                p_market = str(p.get("planMarketType", "")).lower()
                if market_type and p_market != market_type.lower():
                    continue
                plan_id = str(p.get("planId", "")).strip()
                plan_name = str(p.get("planName", "")).strip()
                if not plan_id:
                    continue

                # Exclude AI/AN and CSR sub-variants unless matched explicitly; keep distinct plan_names
                key = (plan_id, plan_name)
                if key not in plans_by_key:
                    plans_by_key[key] = PlanSummary(
                        carrier=self.carrier_id,
                        issuer_name=str(f.get("reportingEntityName", "LIFEWISE HEALTH PLAN OF WASHINGTON")),
                        plan_id=plan_id,
                        plan_id_type=str(p.get("planIdType", "hios")),
                        plan_name=plan_name,
                        market_type=p_market,
                        network_name="LifeWise Washington Individual Network",
                        mrf_urls=[full_url],
                    )
                elif full_url not in plans_by_key[key].mrf_urls:
                    plans_by_key[key].mrf_urls.append(full_url)

        return sorted(plans_by_key.values(), key=lambda x: (x.plan_name, x.plan_id))
