"""Community Health Plan of Washington (CHPW) Transparency in Coverage MRF adapter."""

from __future__ import annotations

import httpx

from costcare.carriers.base import CarrierAdapter
from costcare.models import PlanSummary

CHPW_BLOB_API = "https://api-mkt.chpw.org/blob"


class CHPWAdapter(CarrierAdapter):
    """Adapter for Community Health Plan of Washington (CHPW) Cascade Select ACA plans."""

    carrier_id = "chpw"
    display_name = "Community Health Plan of Washington (CHPW)"

    def list_plans(
        self,
        *,
        market_type: str = "individual",
        refresh: bool = False,
        include_all_files: bool = False,
    ) -> list[PlanSummary]:
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            resp = client.get(CHPW_BLOB_API)
            resp.raise_for_status()
            blobs = resp.json()

        in_net_urls = [
            b["link"]
            for b in blobs
            if "in-network" in str(b.get("linkLabel", "")).lower() and b.get("link")
        ]
        if not in_net_urls:
            return []

        # CHPW offers standardized WA Cascade Select Bronze, Silver, and Gold plans sharing this MRF
        return [
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name="Community Health Plan of Washington",
                plan_id="18581WA0010001",
                plan_id_type="hios",
                plan_name="CHPW Cascade Select Bronze",
                market_type="individual",
                network_name="CHPW Cascade Select WA",
                mrf_urls=in_net_urls,
            ),
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name="Community Health Plan of Washington",
                plan_id="18581WA0010002",
                plan_id_type="hios",
                plan_name="CHPW Cascade Select Silver",
                market_type="individual",
                network_name="CHPW Cascade Select WA",
                mrf_urls=in_net_urls,
            ),
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name="Community Health Plan of Washington",
                plan_id="18581WA0010003",
                plan_id_type="hios",
                plan_name="CHPW Cascade Select Gold",
                market_type="individual",
                network_name="CHPW Cascade Select WA",
                mrf_urls=in_net_urls,
            ),
        ]
