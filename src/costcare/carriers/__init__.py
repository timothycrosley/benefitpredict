"""Carrier adapter registry for Washington ACA health insurers."""

from __future__ import annotations

from costcare.carriers.ambetter import AmbetterWAAdapter
from costcare.carriers.base import CarrierAdapter
from costcare.carriers.bridgespan import BridgeSpanWAAdapter
from costcare.carriers.chpw import CHPWAdapter
from costcare.carriers.kaiser import KaiserWAAdapter
from costcare.carriers.lifewise import LifeWiseWAAdapter
from costcare.carriers.molina import MolinaWAAdapter
from costcare.carriers.premera import PremeraWAAdapter
from costcare.carriers.regence import RegenceWAAdapter
from costcare.carriers.wellpoint import WellpointWAAdapter

CARRIERS: dict[str, CarrierAdapter] = {
    "regence": RegenceWAAdapter(),
    "bridgespan": BridgeSpanWAAdapter(),
    "premera": PremeraWAAdapter(),
    "ambetter": AmbetterWAAdapter(),
    "chpw": CHPWAdapter(),
    "wellpoint": WellpointWAAdapter(),
    "kaiser": KaiserWAAdapter(),
    "molina": MolinaWAAdapter(),
    "lifewise": LifeWiseWAAdapter(),  # 2026 King County reference (exited King County for 2027)
}


def get_carrier(name: str) -> CarrierAdapter:
    """Return a registered carrier adapter by key."""
    key = name.strip().lower()
    if key not in CARRIERS:
        available = ", ".join(sorted(CARRIERS.keys()))
        raise ValueError(f"Unknown carrier '{name}'. Available carriers: {available}")
    return CARRIERS[key]
