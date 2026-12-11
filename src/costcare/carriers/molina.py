"""Molina Healthcare of Washington (HIOS 84481) Transparency in Coverage MRF adapter."""

from __future__ import annotations

import re

import httpx

from costcare.cache import cache_index_json, load_cached_index_json
from costcare.carriers.base import CarrierAdapter
from costcare.models import PlanSummary

MOLINA_MRF_PAGE = "https://www.molinahealthcare.com/machine-readable-files-us"
MOLINA_WA_INDEX_RE = re.compile(
    r"https://www\.molinahealthcare\.com/PricingTransparency/263574/WA/[0-9]{4}-[0-9]{2}-[0-9]{2}_Molina-Healthcare-of-Washington_index\.json",
    re.I,
)
DEFAULT_MOLINA_WA_INDEX = (
    "https://www.molinahealthcare.com/PricingTransparency/263574/WA/"
    "2026-11-11_Molina-Healthcare-of-Washington_index.json"
)
# Primary comprehensive WA Marketplace fee-schedule shard (covers 40/41 catalog codes, 12,743 codes total)
DEFAULT_MOLINA_WA_SHARDS = [
    "https://www.molinahealthcare.com/PricingTransparency/263574/WA/INN/innetwork-G-GMZCT25319.json",
]
MOLINA_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}


class MolinaWAAdapter(CarrierAdapter):
    """Adapter for Molina Healthcare of Washington (HIOS 84481WA) Marketplace plans."""

    carrier_id = "molina"
    display_name = "Molina Healthcare of Washington"

    def discover_index_url(self, timeout: float = 20.0) -> str:
        try:
            with httpx.Client(timeout=timeout, follow_redirects=True, headers=MOLINA_HEADERS) as client:
                resp = client.get(MOLINA_MRF_PAGE)
                if resp.status_code == 200:
                    m = MOLINA_WA_INDEX_RE.search(resp.text)
                    if m:
                        return m.group(0)
        except httpx.HTTPError:
            pass
        return DEFAULT_MOLINA_WA_INDEX

    def fetch_index(self, *, refresh: bool = False, timeout: float = 30.0) -> dict:
        cache_name = "molina_wa_index"
        if not refresh:
            cached = load_cached_index_json(cache_name)
            if cached is not None:
                return cached

        url = self.discover_index_url(timeout=timeout)
        with httpx.Client(timeout=timeout, follow_redirects=True, headers=MOLINA_HEADERS) as client:
            resp = client.get(url)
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
        if market_type and market_type.lower() != "individual":
            return []

        idx = self.fetch_index(refresh=refresh)
        all_urls = sorted(
            {
                str(f.get("location", "")).replace("molinamarketplace.com", "molinahealthcare.com")
                for rs in idx.get("reporting_structure", [])
                for f in rs.get("in_network_files", [])
                if f.get("location")
            }
        )
        if include_all_files and all_urls:
            mrf_urls = all_urls
        else:
            # Prefer our verified comprehensive WA Marketplace fee-schedule shard if present in index
            gm_primary = [u for u in all_urls if "GMZCT25319" in u]
            mrf_urls = gm_primary or (all_urls[:1] if all_urls else DEFAULT_MOLINA_WA_SHARDS)

        return [
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name="Molina Healthcare of Washington, Inc.",
                plan_id="84481WA0010001",
                plan_id_type="hios",
                plan_name="WA Molina Cascade Bronze",
                market_type="individual",
                network_name="Molina Healthcare of WA Marketplace",
                mrf_urls=mrf_urls,
            ),
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name="Molina Healthcare of Washington, Inc.",
                plan_id="84481WA0010002",
                plan_id_type="hios",
                plan_name="WA Molina Cascade Silver",
                market_type="individual",
                network_name="Molina Healthcare of WA Marketplace",
                mrf_urls=mrf_urls,
            ),
            PlanSummary(
                carrier=self.carrier_id,
                issuer_name="Molina Healthcare of Washington, Inc.",
                plan_id="84481WA0010003",
                plan_id_type="hios",
                plan_name="WA Molina Cascade Vital Gold",
                market_type="individual",
                network_name="Molina Healthcare of WA Marketplace",
                mrf_urls=mrf_urls,
            ),
        ]
