"""Kaiser Foundation Health Plan of Washington (KFHP_WA) Transparency in Coverage MRF adapter."""

from __future__ import annotations

import datetime as dt

import httpx

from costcare.cache import cache_index_json, load_cached_index_json
from costcare.carriers.base import CarrierAdapter
from costcare.models import PlanSummary

KP_PRICING_BASE = "https://healthy.kaiserpermanente.org/pricing/innetwork"
KP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}
DEFAULT_KP_WA_URL = f"{KP_PRICING_BASE}/wa/2026-12-01_KFHP_WA-SF-COMMERCIAL-1_in-network-rates.json.gz"


class KaiserWAAdapter(CarrierAdapter):
    """Adapter for Kaiser Permanente Washington (HIOS 25768WA / KFHP_WA)."""

    carrier_id = "kaiser"
    display_name = "Kaiser Permanente Washington"

    def discover_wa_mrf_url(self, timeout: float = 20.0) -> str:
        """Discover the latest KFHP_WA commercial in-network rate file from KP's monthly list."""
        now = dt.date.today()
        candidates = []
        y, m = now.year, now.month
        for _ in range(3):
            candidates.append(f"{y:04d}-{m:02d}")
            m -= 1
            if m == 0:
                m = 12
                y -= 1

        with httpx.Client(timeout=timeout, follow_redirects=True, headers=KP_HEADERS) as client:
            for ym in candidates:
                try:
                    resp = client.get(f"{KP_PRICING_BASE}/{ym}_List.txt")
                    if resp.status_code != 200:
                        continue
                    for line in resp.text.splitlines():
                        path = line.strip().split()[0] if line.strip() else ""
                        if "/wa/" in path.lower() and "commercial-1_in-network-rates.json.gz" in path.lower():
                            return f"{KP_PRICING_BASE}{path}"
                except httpx.HTTPError:
                    continue
        return DEFAULT_KP_WA_URL

    def fetch_index(self, *, refresh: bool = False, timeout: float = 30.0) -> dict:
        cache_name = "kaiser_wa_index"
        if not refresh:
            cached = load_cached_index_json(cache_name)
            if cached is not None:
                return cached

        mrf_url = self.discover_wa_mrf_url(timeout=timeout)
        data = {"mrf_url": mrf_url}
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
        mrf_url = idx.get("mrf_url") or DEFAULT_KP_WA_URL

        return [
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name="Kaiser Foundation Health Plan of Washington",
                plan_id="25768WA0010001",
                plan_id_type="hios",
                plan_name="Kaiser Permanente WA Core Cascade Bronze",
                market_type="individual",
                network_name="Kaiser Permanente WA Core (Contracted MRF)",
                mrf_urls=[mrf_url],
            ),
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name="Kaiser Foundation Health Plan of Washington",
                plan_id="25768WA0010002",
                plan_id_type="hios",
                plan_name="Kaiser Permanente WA Core Cascade Silver",
                market_type="individual",
                network_name="Kaiser Permanente WA Core (Contracted MRF)",
                mrf_urls=[mrf_url],
            ),
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name="Kaiser Foundation Health Plan of Washington",
                plan_id="25768WA0010003",
                plan_id_type="hios",
                plan_name="Kaiser Permanente WA Core Cascade Gold",
                market_type="individual",
                network_name="Kaiser Permanente WA Core (Contracted MRF)",
                mrf_urls=[mrf_url],
            ),
        ]
