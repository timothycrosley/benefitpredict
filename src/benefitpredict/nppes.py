"""CMS NPPES NPI Registry API client for resolving provider and DME supplier NPIs."""

from __future__ import annotations

import httpx

from benefitpredict.models import ProviderLocation

NPPES_API_URL = "https://npiregistry.cms.hhs.gov/api/"


def search_providers(
    query: str,
    *,
    state: str = "WA",
    limit: int = 50,
    timeout: float = 20.0,
) -> list[ProviderLocation]:
    """Search CMS NPPES API v2.1 for an organization (supports legal & DBA names with wildcard) or NPI."""
    cleaned = query.strip()
    if not cleaned:
        return []

    params: dict[str, str | int] = {"version": "2.1", "limit": limit}
    if cleaned.isdigit() and len(cleaned) == 10:
        params["number"] = cleaned
    else:
        # NPPES requires trailing wildcard '*' to match partial legal names and DBA names
        org_query = cleaned if cleaned.endswith("*") else f"{cleaned}*"
        params["organization_name"] = org_query
        if state:
            params["state"] = state.upper()

    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.get(NPPES_API_URL, params=params)
        resp.raise_for_status()
        payload = resp.json()

    locations: list[ProviderLocation] = []
    for rec in payload.get("results", []):
        basic = rec.get("basic", {})
        addresses = rec.get("addresses", [])
        loc_addr = next(
            (a for a in addresses if a.get("address_purpose") == "LOCATION"),
            addresses[0] if addresses else {},
        )
        addr_parts = [loc_addr.get("address_1", ""), loc_addr.get("address_2", "")]
        street = " ".join(p.strip() for p in addr_parts if p and p.strip())

        dba_names = [
            o.get("organization_name", "").strip()
            for o in rec.get("other_names", [])
            if o.get("organization_name")
        ]

        taxonomies = rec.get("taxonomies", [])
        primary_tax = next(
            (t.get("desc", "") for t in taxonomies if t.get("primary")),
            taxonomies[0].get("desc", "") if taxonomies else "",
        )

        locations.append(
            ProviderLocation(
                npi=str(rec.get("number", "")),
                organization_name=basic.get("organization_name", "").strip(),
                dba_names=dba_names,
                address=street,
                city=loc_addr.get("city", "").strip(),
                state=loc_addr.get("state", "").strip(),
                postal_code=loc_addr.get("postal_code", "").strip()[:5],
                phone=loc_addr.get("telephone_number", "").strip(),
                primary_taxonomy=primary_tax,
            )
        )

    # Prefer locations physically in the requested state first
    if state:
        st = state.upper()
        locations.sort(key=lambda loc: (loc.state != st, loc.city, loc.npi))

    return locations
