"""Conservative street aliases for directory joins that already require an NPI and ZIP."""

import re
from functools import lru_cache

# USPS Publication 28 Appendix C1. Only replace a street type in suffix position.
SUFFIX = {
    "AVENUE": "AVE",
    "BOULEVARD": "BLVD",
    "CIRCLE": "CIR",
    "COURT": "CT",
    "DRIVE": "DR",
    "EXPRESSWAY": "EXPY",
    "FREEWAY": "FWY",
    "HIGHWAY": "HWY",
    "LANE": "LN",
    "PARKWAY": "PKWY",
    "PLACE": "PL",
    "PLAZA": "PLZ",
    "ROAD": "RD",
    "SQUARE": "SQ",
    "STREET": "ST",
    "TERRACE": "TER",
    "TRAIL": "TRL",
    "TURNPIKE": "TPKE",
}
DIRECTION = {
    "NORTH": "N",
    "SOUTH": "S",
    "EAST": "E",
    "WEST": "W",
    "NORTHEAST": "NE",
    "NORTHWEST": "NW",
    "SOUTHEAST": "SE",
    "SOUTHWEST": "SW",
}
TYPES = set(SUFFIX) | set(SUFFIX.values())
COMPASS = set(DIRECTION) | set(DIRECTION.values())


@lru_cache(maxsize=65536)
def street_keys(value):
    """Keep the original compact key and a separate token-aware postal alias."""
    parts = re.findall("[A-Z0-9]+", value.upper())
    exact = "".join(parts)
    if not exact:
        return ()
    if len(parts) < 3 or not parts[0][0].isdigit():
        return (exact,)
    end = len(parts) - 1
    if parts[end] in COMPASS:
        parts[end] = DIRECTION.get(parts[end], parts[end])
        end -= 1
    if end < 2 or parts[end] not in TYPES:
        return (exact,)
    parts[end] = SUFFIX.get(parts[end], parts[end])
    if end >= 3:
        parts[1] = DIRECTION.get(parts[1], parts[1])
    return (exact, " ".join(parts))
