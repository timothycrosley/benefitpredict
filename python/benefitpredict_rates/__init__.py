"""Offline county summaries and billing group prices in US dollars."""
from dataclasses import dataclass
from importlib.util import find_spec
import json
from pathlib import Path
import re
from typing import Iterator

STATES = tuple("""AK AL AR AZ CA CO CT DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME
MI MN MO MS MT NC ND NE NH NJ NM NV NY OH OK OR PA RI SC SD TN TX UT VA VT WA WI
WV WY""".split())


@dataclass(frozen=True)
class Rate:
    state: str
    fips: str
    county: str
    carrier: str
    code: str
    service: str
    kind: str
    median: float
    count: int
    low: float
    high: float
    metadata: dict


@dataclass(frozen=True)
class GroupRate:
    state: str
    fips: str
    county: str
    carrier: str
    code: str
    service: str
    kind: str
    name: str
    city: str
    postal_codes: tuple[str, ...]
    amount: float
    metadata: dict


_DATA = Path(__file__).parent / "data"


def installed_states() -> tuple[str, ...]:
    """Return the postal codes available locally."""
    return tuple(s for s in STATES if (_DATA / s).is_dir() or find_spec(f"benefitpredict_rates_{s.lower()}"))


def _root(state: str) -> Path:
    if state not in STATES:
        raise ValueError(f"Unknown state {state!r}. Use a US postal abbreviation or DC.")
    if (_DATA / state).is_dir():
        return _DATA / state
    spec = find_spec(f"benefitpredict_rates_{state.lower()}")
    if not spec or not spec.origin:
        raise ModuleNotFoundError(f"Install 'benefitpredict-rates[{state.lower()}]' to query {state}.")
    return Path(spec.origin).parent


def _read(path):
    return json.loads(path.read_bytes())


def counties(state: str) -> dict[str, str]:
    """Map five-digit county FIPS codes to names, including counties without rates."""
    return _read(_root(state.upper()) / "counties.json")


def _areas(state, fips):
    state = state.upper()
    root = _root(state)
    names = counties(state)
    if fips is not None and fips not in names:
        raise ValueError(f"Expected a five-digit county FIPS string in {state}, got {fips!r}")
    codes = {} if state == "WA" else _read(root / "codes.json")
    for key in [fips] if fips is not None else sorted(names):
        yield root, codes, (state, key, names[key])


def _schedules(root, fips):
    for folder, carrier in [("", "Ambetter"), ("kaiser", "Kaiser Permanente"),
                            ("moda", "Moda Health"), ("networks", None)]:
        path = root / folder / f"{fips}.json"
        if not path.exists():
            continue
        data = _read(path)
        for row in data if isinstance(data, list) else [data]:
            prices = row.pop("prices")
            row.pop("related", None)
            groups = root / folder / "groups" / row.get("schedule", "") / path.name
            yield carrier or row["carrier"], row, prices, groups


def _kind(meta, code):
    if meta.get("derived"):
        return "derived"
    if meta.get("feeSchedule") or code in meta.get("feeCodes", []):
        return "fee_schedule"
    return "negotiated"


def _matches(name, carrier):
    return carrier is None or name.casefold() == carrier.casefold()


def _wa_services(directory, code):
    data = _read(directory / "services.json")
    # The site uses the same short name for two distinct Ambetter networks.
    carriers = {
        c["id"]: c["full"] if c["id"] == "ambetter-select" else c["name"]
        for c in data["carriers"]
    }
    for service in data["services"]:
        key = "+".join(service["codes"])
        if code is None or code == key:
            meta = {"built": data["built"], "service_id": service["id"], "codes": service["codes"]}
            yield key, service, carriers, meta


def rates(state: str, *, fips: str | None = None, code: str | None = None,
          carrier: str | None = None, include_other: bool = False) -> Iterator[Rate]:
    """Yield local summaries. Opt in to labeled fee schedules and derived estimates."""
    for root, codes, area in _areas(state, fips):
        county = area[1]
        if area[0] == "WA":
            for key, service, carriers, meta in _wa_services(root / county, code):
                for cid, values in service["price"].items():
                    if values.get("est") or not _matches(carriers[cid], carrier):
                        continue
                    yield Rate(*area, carriers[cid], key, service["name"], "wa_local",
                               values["mid"], values["n"], values["low"], values["high"],
                               {**meta, "carrier_id": cid})
            continue
        for name, meta, prices, _ in _schedules(root, county):
            if not _matches(name, carrier):
                continue
            for key, values in prices.items():
                if code is not None and code != key:
                    continue
                kind = _kind(meta, key)
                if include_other or kind == "negotiated":
                    yield Rate(*area, name, key, codes[key][1], kind, *values, meta)


def group_rates(state: str, code: str, *, fips: str | None = None,
                carrier: str | None = None, include_other: bool = False) -> Iterator[GroupRate]:
    """Yield billing groups or clinics with positive prices for one service."""
    for root, codes, area in _areas(state, fips):
        county = area[1]
        if area[0] == "WA":
            directory = root / county
            for key, service, carriers, meta in _wa_services(directory, code):
                clinics = _read(directory / "clinics.json")
                table = _read(directory / "clinic-prices.json").get(service["id"], [])
                for idx, *amounts in table:
                    clinic = clinics[idx]
                    # The trailing BlueCard column has no confirmed local network.
                    for cid, amount in zip(carriers, amounts[:-1], strict=True):
                        if amount > 0 and _matches(carriers[cid], carrier):
                            yield GroupRate(*area, carriers[cid], key, service["name"], "wa_local",
                                            clinic["n"], clinic["c"], tuple(clinic["z"]), amount,
                                            {**meta, "carrier_id": cid})
            continue
        for name, meta, prices, path in _schedules(root, county):
            if code not in prices or not _matches(name, carrier):
                continue
            kind = _kind(meta, code)
            if not include_other and kind != "negotiated":
                continue
            records = _read(path)
            if "region" in meta:
                records = records[meta["region"]]
            benefit, label, *extra = codes[code]
            specialty = extra[0] if extra and extra[0] else benefit
            for idx in records["related"].get(specialty, []):
                group, city, postal, schedule = records["rows"][idx]
                cents = records["schedules"][schedule].get(code, 0)
                if cents > 0 and not re.search(r"\bdo not use\b", group, re.I):
                    yield GroupRate(*area, name, code, label, kind, group, city,
                                    (postal,), cents / 100, meta)


@dataclass(frozen=True)
class ProcedurePrice:
    """WA pilot group median. Confidence describes only the 2026 network link."""
    code: str
    plan_id: str
    network: str
    network_confidence: str
    snapshot_date: str
    county: str
    group: str
    city: str
    code_system: str
    rate_type: str
    specialty_filter: str
    modifier_filter: str
    amount_cents: int
    referral_flag: bool


def procedure_prices(index: str | Path, code: str, *, plan_id: str,
                     county: str | None = None) -> Iterator[ProcedurePrice]:
    """Read the shared local WA index. Keep leading zeros. Missing codes yield no rows.

    Provider county is a registry location. Results are website-style per-unit
    amounts, not independently verified currency, availability or patient cost.
    """
    import gzip

    folder = Path(index)
    code = code.strip().upper()
    if not re.fullmatch(r"[A-Z0-9_]{1,16}", code):
        raise ValueError("Invalid billing code")
    catalog = json.loads((folder / "plans.json").read_bytes())
    if (catalog["format"], catalog["state"], catalog["year"], catalog["confidence"]) != (1, "WA", 2026, "verified"):
        raise ValueError("Expected the verified 2026 Washington pilot")
    plan = catalog["plans"].get(plan_id)
    if not plan:
        raise ValueError("Unknown or unverified 2026 Washington plan ID")
    net = plan["network"]
    source = catalog["networks"][net]
    path = folder / "codes" / (code + ".json.gz")
    if not path.exists():
        return
    with gzip.open(path, "rb") as stream:
        page = json.load(stream)
    if page["code"] != code:
        raise ValueError("Mismatched procedure file")
    for area, rows in page["networks"].get(net, {}).items():
        if area not in plan["counties"] or (county is not None and area.casefold() != county.casefold()):
            continue
        for row in rows:
            yield ProcedurePrice(code, plan_id, source["label"], catalog["confidence"],
                                 source["date"], area, *row)
