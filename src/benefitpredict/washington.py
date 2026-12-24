"""Read a verified local Washington site catalog independently of Parquet."""

import json
from hashlib import sha256
from pathlib import Path

from .dataset import _WA_FIPS
from .pricing import Care, EngineError, Market, Record, _cents

_VERSION = "wa-site-2026.12.21.1"
_PIN = "61d73a9db5df931c1c5d51c1242617d43d62c1b9269b74cdb09f014c99487630"
_VISITS = ("pcp", "specialist", "urgent", "pt", "chiro", "acupuncture")


def _read(path: Path, digest: str) -> Record:
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise EngineError(
            "dataset", f"Unexpected Washington catalog checksum for {path.name}"
        )
    return json.loads(raw)


def _prices(services: list[Record], network: str) -> Record:
    prices = {}
    for service in _VISITS:
        rows = [r for r in services if r["id"] == service]
        if len(rows) != 1:
            continue
        row = rows[0]
        if (
            row.get("benefit") != service
            or row.get("per") != "visit"
            or any(row.get(k) for k in ("hospital", "visitRow", "facility"))
        ):
            continue
        price = (row.get("price") or {}).get(network)
        if (
            not price
            or price.get("est")
            or type(price.get("n")) is not int
            or price["n"] <= 0
            or not (price.get("mid") or 0) > 0
        ):
            continue
        prices[service] = {
            "allowed_cents": _cents(price["mid"]),
            "provenance": {
                "source": "services.json",
                "field": "mid",
                "network": network,
                "codes": row.get("codes"),
                "observations": price["n"],
            },
        }
    return prices


def _offering(plan: Record, designs: Record, services: list[Record]) -> Record:
    details = plan.copy()
    rates = details.pop("premiums", None)
    design = details.get("design")
    csr = details.get("csr")
    if csr in ("standard", "limits"):
        prefix = "silver" if csr == "standard" else f"{design}-"
        details["csr_designs"] = {
            level: designs[prefix + level]
            for level in ("94", "87", "73")
            if prefix + level in designs
        }
    network = plan.get("net") or plan["carrier"]
    return {
        **{k: plan.get(k) for k in ("id", "name", "metal", "carrier", "standard")},
        "details": details,
        "premiums_cents": None if rates is None else [_cents(n) for n in rates],
        "benefits": designs.get(design) if design is not None else None,
        "network": network,
        "evidence": None,
        "zips": None,
        "provenance": {"design": design},
        "prices": _prices(services, network),
    }


class WashingtonCatalog(Market):
    """Compare plans using only a pinned WA website mirror. No network access."""

    state = "WA"
    revision = _VERSION

    def __init__(self, directory: str | Path):
        self._root = Path(directory).resolve()
        manifest = _read(self._root / "manifest.json", _PIN)
        if manifest["version"] != self.revision:
            raise EngineError("dataset", "Unexpected Washington release")
        self._digests = {row["path"]: row["sha256"] for row in manifest["entries"]}

    def _county_fips(self, county: str) -> str:
        name = county.strip().casefold().removesuffix(" county")
        for label, fips in _WA_FIPS.items():
            if name in (fips, label.casefold()):
                return fips
        raise ValueError("Supply a Washington county name or FIPS")

    def _offerings(
        self, county: str, zipcode: str | None, year: int, care: Care
    ) -> list[Record]:
        if any(c.provider_id is not None for c in care.events):
            raise ValueError("Practice price selections require the Parquet dataset")
        name = next(k for k, v in _WA_FIPS.items() if v == county)
        slug = name.lower().replace(" ", "-")

        def load(table: str) -> Record:
            path = f"{slug}/data/{table}.json"
            return _read(self._root / path, self._digests[path])

        book = load("plans").get(str(year))
        if not book:
            return []
        services = load("services")["services"]
        return [_offering(plan, book["designs"], services) for plan in book["plans"]]
