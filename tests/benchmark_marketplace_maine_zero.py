"""Replay Maine zero cost sharing proof."""

import json

from scripts.marketplace_maine_zero import audit
from scripts.wa_storage import reservation

if __name__ == "__main__":
    with reservation(0):
        print(json.dumps(audit(), indent=2))
