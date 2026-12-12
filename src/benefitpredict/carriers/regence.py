"""Regence BlueShield (Washington) Transparency in Coverage MRF adapter."""

from __future__ import annotations

import datetime as dt
import re

import httpx

from benefitpredict.cache import cache_index_json, load_cached_index_json
from benefitpredict.carriers.base import CarrierAdapter
from benefitpredict.models import PlanSummary

REGENCE_TIC_PAGE = "https://www.regence.com/transparency-in-coverage/"
INDEX_URL_PATTERN = re.compile(
    r"https://tic-mrf\.regence\.com/mrf/current/[0-9]{4}-[0-9]{2}-[0-9]{2}_Regence(?:%20| )BlueShield-non-ASO_index\.json"
)


class RegenceWAAdapter(CarrierAdapter):
    """Adapter for Regence BlueShield Washington fully insured / ACA Individual plans."""

    carrier_id = "regence"
    display_name = "Regence BlueShield (WA)"

    def discover_index_url(self, timeout: float = 30.0) -> str:
        """Discover the current Regence WA Fully Insured MRF index JSON URL."""
        try:
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                resp = client.get(REGENCE_TIC_PAGE)
                resp.raise_for_status()
                match = INDEX_URL_PATTERN.search(resp.text)
                if match:
                    return match.group(0).replace(" ", "%20")
        except httpx.HTTPError:
            pass

        # Fallback to current month's 1st-of-month URL
        month_prefix = dt.date.today().strftime("%Y-%m-01")
        return f"https://tic-mrf.regence.com/mrf/current/{month_prefix}_Regence%20BlueShield-non-ASO_index.json"

    def fetch_index(self, *, refresh: bool = False, timeout: float = 60.0) -> dict:
        """Fetch (or load cached) Regence WA non-ASO MRF Table of Contents index."""
        cache_name = "regence_wa_non_aso_index"
        if not refresh:
            cached = load_cached_index_json(cache_name)
            if cached is not None:
                return cached

        url = self.discover_index_url()
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url)
            resp.raise_for_status()
            data = resp.json()

        cache_index_json(cache_name, data)
        return data

    def _select_medical_mrf_urls(
        self,
        in_network_files: list[dict],
        *,
        include_all_files: bool = False,
    ) -> tuple[str, list[str]]:
        """
        Extract WA-local medical MRF URLs for a reporting structure.

        Regence Individual Connect bundles ~280 out-of-state BlueCard files alongside the
        Washington-local Regence file (`WRCN_NonRLRX_in-network-rates.json.gz`). For WA
        providers, scanning the WA-local medical file is 100x faster and contains the full
        Washington Individual Connect negotiated fee schedule.
        """
        network_name = ""
        wa_local: list[str] = []
        all_medical: list[str] = []

        for inf in in_network_files:
            desc = inf.get("description", "")
            loc = inf.get("location", "")
            if not loc:
                continue
            # Skip vision/dental-only files for medical/DME estimates
            low_desc = desc.lower()
            if "vsp" in low_desc or "vision" in low_desc or "dental" in low_desc:
                continue

            if not network_name and desc:
                network_name = desc

            all_medical.append(loc)
            clean = loc.split("?")[0]
            if "tic-mrf.regence.com" in clean and "WRCN" in clean and "NonRLRX" in clean:
                wa_local.append(loc)

        if include_all_files:
            return network_name, all_medical
        return network_name, (wa_local or all_medical)

    def list_plans(
        self,
        *,
        market_type: str = "individual",
        refresh: bool = False,
        include_all_files: bool = False,
    ) -> list[PlanSummary]:
        """List Regence BlueShield WA plans from the live TiC index."""
        index_data = self.fetch_index(refresh=refresh)
        plans_by_id: dict[str, PlanSummary] = {}

        for rs in index_data.get("reporting_structure", []):
            in_net = rs.get("in_network_files", [])
            if not in_net:
                continue
            network_name, mrf_urls = self._select_medical_mrf_urls(
                in_net, include_all_files=include_all_files
            )
            if not mrf_urls:
                continue

            for p in rs.get("reporting_plans", []):
                p_market = str(p.get("plan_market_type", "")).lower()
                if market_type and p_market != market_type.lower():
                    continue
                plan_id = str(p.get("plan_id", "")).strip()
                plan_name = str(p.get("plan_name", "")).strip()
                if not plan_id:
                    continue

                # Avoid overwriting a plan that already has WRCN medical URLs
                if plan_id not in plans_by_id:
                    plans_by_id[plan_id] = PlanSummary(
                        carrier=self.carrier_id,
                        issuer_name=str(p.get("issuer_name", "Regence BlueShield")),
                        plan_id=plan_id,
                        plan_id_type=str(p.get("plan_id_type", "hios")),
                        plan_name=plan_name,
                        market_type=p_market,
                        network_name=network_name,
                        mrf_urls=mrf_urls,
                    )

        return sorted(plans_by_id.values(), key=lambda x: (x.plan_name, x.plan_id))
