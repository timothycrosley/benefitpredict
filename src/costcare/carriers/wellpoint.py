"""Wellpoint Washington (Elevance Health) Transparency in Coverage MRF adapter."""

from __future__ import annotations

import httpx

from costcare.cache import cache_index_json, load_cached_index_json
from costcare.carriers.base import CarrierAdapter
from costcare.models import PlanSummary

WELLPOINT_S3_PRIMARY = "https://antm-pt-prod-dataz-nogbd-nophi-us-east1.s3.amazonaws.com/"
WELLPOINT_S3_FALLBACK = "https://antm-pt-prod-dataz-nogbd-nophi-us-east2.s3.us-east-2.amazonaws.com/"
DEFAULT_WA_MRF_URL = WELLPOINT_S3_PRIMARY + "wellpoint/WA_JBNMMED0000.json.gz"


class WellpointWAAdapter(CarrierAdapter):
    """Adapter for Wellpoint Washington (HIOS 12435WA) ACA Individual / Cascade Care plans."""

    carrier_id = "wellpoint"
    display_name = "Wellpoint Washington"

    def discover_wa_mrf_url(self, timeout: float = 20.0) -> tuple[str, str]:
        """Return (mrf_url, last_updated) for Wellpoint WA's in-network EPO MRF."""
        for base in (WELLPOINT_S3_PRIMARY, WELLPOINT_S3_FALLBACK):
            try:
                with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                    # Look up Washington Cascade plans in Elevance's name-search index
                    resp = client.get(base + "wellpoint_namesearch/w.json")
                    resp.raise_for_status()
                    items = resp.json().get("namesearch", [])
                    cascade = [x for x in items if "cascade" in str(x.get("name", "")).lower()]
                    if cascade:
                        cc = cascade[0]["contractcode"]
                        r_cc = client.get(f"{base}wellpoint/{cc}.json")
                        r_cc.raise_for_status()
                        payload = r_cc.json()
                        updated = str(payload.get("lastupdated", ""))
                        for f in payload.get("In-Network Negotiated Rates Files", []):
                            url = str(f.get("url", ""))
                            if "WA_" in url and "vision" not in url.lower():
                                return url, updated
            except httpx.HTTPError:
                continue
        return DEFAULT_WA_MRF_URL, ""

    def fetch_index(self, *, refresh: bool = False, timeout: float = 30.0) -> dict:
        cache_name = "wellpoint_wa_index"
        if not refresh:
            cached = load_cached_index_json(cache_name)
            if cached is not None:
                return cached

        mrf_url, updated = self.discover_wa_mrf_url(timeout=timeout)
        data = {"mrf_url": mrf_url, "last_updated": updated}
        cache_index_json(cache_name, data)
        return data

    def list_plans(
        self,
        *,
        market_type: str = "individual",
        refresh: bool = False,
        include_all_files: bool = False,
    ) -> list[PlanSummary]:
        if market_type and market_type.lower() != "individual":
            return []

        idx = self.fetch_index(refresh=refresh)
        mrf_url = idx.get("mrf_url") or DEFAULT_WA_MRF_URL

        return [
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name="Wellpoint Washington, Inc.",
                plan_id="12435WA0010001",
                plan_id_type="hios",
                plan_name="Wellpoint Cascade Bronze",
                market_type="individual",
                network_name="Wellpoint WA Individual EPO",
                mrf_urls=[mrf_url],
            ),
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name="Wellpoint Washington, Inc.",
                plan_id="12435WA0010002",
                plan_id_type="hios",
                plan_name="Wellpoint Cascade Silver",
                market_type="individual",
                network_name="Wellpoint WA Individual EPO",
                mrf_urls=[mrf_url],
            ),
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name="Wellpoint Washington, Inc.",
                plan_id="12435WA0010003",
                plan_id_type="hios",
                plan_name="Wellpoint Cascade Gold",
                market_type="individual",
                network_name="Wellpoint WA Individual EPO",
                mrf_urls=[mrf_url],
            ),
        ]
