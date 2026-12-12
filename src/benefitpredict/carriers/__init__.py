"""Carrier adapter registry for Washington ACA health insurers."""

from __future__ import annotations

from benefitpredict.carriers.ambetter import AmbetterWAAdapter
from benefitpredict.carriers.base import CarrierAdapter
from benefitpredict.carriers.bridgespan import BridgeSpanWAAdapter
from benefitpredict.carriers.chpw import CHPWAdapter
from benefitpredict.carriers.kaiser import KaiserWAAdapter
from benefitpredict.carriers.lifewise import LifeWiseWAAdapter
from benefitpredict.carriers.molina import MolinaWAAdapter
from benefitpredict.carriers.premera import PremeraWAAdapter
from benefitpredict.carriers.regence import RegenceWAAdapter
from benefitpredict.carriers.wellpoint import WellpointWAAdapter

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
