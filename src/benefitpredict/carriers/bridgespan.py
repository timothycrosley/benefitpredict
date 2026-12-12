"""BridgeSpan Health Company (Washington) Transparency in Coverage MRF adapter."""

from __future__ import annotations

import datetime as dt
import re

import httpx

from benefitpredict.cache import cache_index_json, load_cached_index_json
from benefitpredict.carriers.base import CarrierAdapter
from benefitpredict.models import PlanSummary

BRIDGESPAN_TIC_PAGE = "https://www.bridgespanhealth.com/transparency-in-coverage/"
INDEX_URL_PATTERN = re.compile(
    r"https://tic-mrf\.regence\.com/mrf/current/[0-9]{4}-[0-9]{2}-[0-9]{2}_BridgeSpan(?:%20| )Health(?:%20| )Company-WA-non-ASO_index\.json"
)


class BridgeSpanWAAdapter(CarrierAdapter):
    """Adapter for BridgeSpan Health Company Washington ACA Individual plans."""

    carrier_id = "bridgespan"
    display_name = "BridgeSpan Health Company (WA)"

    def discover_index_url(self, timeout: float = 30.0) -> str:
        try:
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                resp = client.get(BRIDGESPAN_TIC_PAGE)
                resp.raise_for_status()
                match = INDEX_URL_PATTERN.search(resp.text)
                if match:
                    return match.group(0).replace(" ", "%20")
        except httpx.HTTPError:
            pass

        month_prefix = dt.date.today().strftime("%Y-%m-01")
        return f"https://tic-mrf.regence.com/mrf/current/{month_prefix}_BridgeSpan%20Health%20Company-WA-non-ASO_index.json"

    def fetch_index(self, *, refresh: bool = False, timeout: float = 60.0) -> dict:
        cache_name = "bridgespan_wa_non_aso_index"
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
        plans_by_id: dict[str, PlanSummary] = {}

        for rs in index_data.get("reporting_structure", []):
            in_net = rs.get("in_network_files", [])
            if not in_net:
                continue

            network_name = ""
            wa_local: list[str] = []
            for inf in in_net:
                desc = inf.get("description", "")
                loc = inf.get("location", "")
                if not loc:
                    continue
                low_desc = desc.lower()
                if "vsp" in low_desc or "vision" in low_desc or "dental" in low_desc:
                    continue
                if not network_name and desc:
                    network_name = desc
                clean = loc.split("?")[0]
                if "tic-mrf.regence.com" in clean and "WRVN" in clean and "NonRLRX" in clean:
                    wa_local.append(loc)

            if not wa_local:
                continue

            for p in rs.get("reporting_plans", []):
                p_market = str(p.get("plan_market_type", "")).lower()
                if market_type and p_market != market_type.lower():
                    continue
                plan_id = str(p.get("plan_id", "")).strip()
                plan_name = str(p.get("plan_name", "")).strip()
                if not plan_id or plan_id in plans_by_id:
                    continue

                plans_by_id[plan_id] = PlanSummary(
                    carrier=self.carrier_id,
                    issuer_name=str(p.get("issuer_name", "BridgeSpan Health Company")),
                    plan_id=plan_id,
                    plan_id_type=str(p.get("plan_id_type", "hios")),
                    plan_name=plan_name,
                    market_type=p_market,
                    network_name=network_name or "BridgeSpan RealValue WA",
                    mrf_urls=wa_local,
                )

        return sorted(plans_by_id.values(), key=lambda x: (x.plan_name, x.plan_id))
