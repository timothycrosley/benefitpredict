"""Coordinated Care Corporation / Ambetter (Washington) Transparency in Coverage MRF adapter."""

from __future__ import annotations

import re

import httpx

from benefitpredict.cache import cache_index_json, load_cached_index_json
from benefitpredict.carriers.base import CarrierAdapter
from benefitpredict.models import PlanSummary

CENTENE_TIC_PAGE = "https://www.centene.com/price-transparency-files.html"
AMBETTER_INDEX_RE = re.compile(
    r"/content/dam/centene/Centene(?:%20| )Corporate/json/DOCUMENT/[0-9]{4}-[0-9]{2}-[0-9]{2}_ambetter_index\.json"
)


class AmbetterWAAdapter(CarrierAdapter):
    """Adapter for Ambetter from Coordinated Care (Washington) ACA Individual plans."""

    carrier_id = "ambetter"
    display_name = "Ambetter from Coordinated Care (WA)"

    def discover_index_url(self, timeout: float = 30.0) -> str:
        try:
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                resp = client.get(CENTENE_TIC_PAGE)
                resp.raise_for_status()
                m = AMBETTER_INDEX_RE.search(resp.text)
                if m:
                    return "https://www.centene.com" + m.group(0).replace(" ", "%20")
        except httpx.HTTPError:
            pass
        return "https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/2026-12-03_ambetter_index.json"

    def fetch_index(self, *, refresh: bool = False, timeout: float = 45.0) -> dict:
        cache_name = "ambetter_wa_index"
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

    def list_plans(
        self,
        *,
        market_type: str = "individual",
        refresh: bool = False,
        include_all_files: bool = False,
    ) -> list[PlanSummary]:
        index_data = self.fetch_index(refresh=refresh)
        plans: list[PlanSummary] = []
        seen: set[tuple[str, str]] = set()

        for rs in index_data.get("reporting_structure", []):
            in_net = [
                inf.get("location", "")
                for inf in rs.get("in_network_files", [])
                if inf.get("location")
            ]
            if not in_net:
                continue

            for p in rs.get("reporting_plans", []):
                pid = str(p.get("plan_id", "")).strip()
                pname = str(p.get("plan_name", "")).strip()
                if "WA" not in pid.upper() and "WA" not in pname.upper():
                    continue
                p_market = str(p.get("plan_market_type", "individual")).lower()
                if market_type and p_market != market_type.lower():
                    continue
                key = (pid, pname)
                if key in seen:
                    continue
                seen.add(key)
                plans.append(
                    PlanSummary(
                        carrier=self.carrier_id,
                        issuer_name="Coordinated Care Corporation (Ambetter)",
                        plan_id=pid,
                        plan_id_type=str(p.get("plan_id_type", "hios")),
                        plan_name=pname,
                        market_type=p_market,
                        network_name="Ambetter from Coordinated Care (WA)",
                        mrf_urls=in_net,
                    )
                )

        return sorted(plans, key=lambda x: (x.plan_name, x.plan_id))
