"""Private independent disclosure lookup for retained, role-compatible addresses."""

import json
import tempfile
from pathlib import Path

from scripts.marketplace_pos_raw import replay
from scripts.wa_storage import ROOT
from tests.benchmark_marketplace_bridge_roster import PIN, B, h

MATCHES = h.OUT / "bridge-registry-dbvqxd7b/matches.parquet"
SHA = "7858971dc940a4d38f633a66f0f3097d231cc6f8469595d830818a2761c2b7f1"


def main():
    h.require(h.hashfile(MATCHES) == SHA, "Registry drift")
    data = h.checked(B / "review.json", PIN)
    with h.duckdb.connect(config={**h.CONFIG, "memory_limit": "180MB"}) as d:
        rows = d.execute(
            """select distinct panel,npi,org,code,cents from read_parquet(?)
   where compatible and aligned order by all""",
            [str(MATCHES)],
        ).fetchall()
    panels = {}
    for k, npi, org, c, price in rows:
        panels.setdefault(k, []).append(
            {
                "npi": npi,
                "org": org,
                "code": c,
                "pos": "11",
                "cents": price,
                "recovered": False,
            }
        )
    paths = {k: data["panels"][k]["source"] for k in panels}
    h.require(
        len(set(paths.values())) == len(paths) == 4
        and sum(
            (ROOT / "archive/blobs" / s[:2] / (s + ".json.zst")).stat().st_size
            for s in paths.values()
        )
        < 80_000_000,
        "Review budget",
    )
    with h.reservation(70_000_000):
        out = Path(tempfile.mkdtemp(prefix="bridge-raw-", dir=h.data_directory(h.OUT)))
        print(out, flush=True)
        reports = {}
        for k, sha in paths.items():
            reports[sha] = replay(sha, {k: panels[k]}, out)
            print(k, reports[sha]["panels"][k], flush=True)
        (out / "review.json").write_text(json.dumps(reports, indent=2))


if __name__ == "__main__":
    main()
