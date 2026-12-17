"""Clinic-level negotiated prices: insurer rate files joined to King County providers.

One row of output answers: "at this clinic, what has this insurer agreed to pay for this service?"
"""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from benefitpredict.regions.wa.king.networks import out_of_network
from benefitpredict.regions.wa.king.registry import NATIONAL
from benefitpredict.regions.wa.king.services import FACILITY_CODES, SERVICES, WHO, Service

# One entry per network, not per company: Ambetter's Cascade Select plans have a smaller network than its others.
AMBETTER_SELECT = "ambetter-select"
CARRIERS = ("ambetter", "bridgespan", "chpw", "kaiser", "molina", "premera", "regence", "uhc", "wellpoint", "lifewise", AMBETTER_SELECT)

# Regence's individual plans also list Washington's BlueCard PPO, which Premera contracts. It brings in
# suppliers Regence has no contract of its own with. ``networks.BLUECARD_CONFIRMED`` names those in network.
BLUECARD = "bluecard"
SOURCES = (*CARRIERS, BLUECARD)

# Fractions of a dollar and round placeholders that insurers publish instead of a real price.
_MIN_RATE = 0.2
_DOLLAR_TYPES = "('percentage', 'per diem')"
# Modifiers that do not change what is being bought (laterality, same-day visit, coverage met).
_BENIGN = {"RT", "LT", "25", "KX", "95"}
_SMALL = {"of", "and", "the", "for", "at", "in"}
_KEEP_UPPER = {"dds", "dmd", "dnp", "llc", "pllc", "ps", "pc", "pllp", "llp", "uw", "nw", "ne", "sw", "se", "md", "do", "dc", "pt", "ii", "iii", "usa", "wa", "chi", "dpt", "lmhc", "licsw", "lmft", "phd", "psyd", "arnp", "np", "nd"}


# Large groups whose public employer id is listed under many doctors' names instead of one clinic name.
KNOWN_NAMES: dict[str, str] = {
    "911220843": "UW Physicians (UW Medicine)",
    "916001537": "UW Medical Center",
    "911631806": "Harborview Medical Center",
    "271209674": "Valley Medical Center clinics",
    "910844563": "EvergreenHealth",
    "910511770": "Kaiser Permanente Washington",
    "911336707": "Seattle Children's physicians",
    "912073120": "Swedish Medical Group",
    "911352172": "MultiCare",
    "910565539": "Virginia Mason Medical Center",
    "912047402": "UW Medicine specialists",
    "911939739": "Franciscan Medical Group",
    "910818971": "Sound Behavioral Health",
    "910908129": "Snoqualmie Valley Health",
    "910947084": "International Community Health Services",
    "916001327": "Public Health Seattle & King County",
    "910214500": "Optum Care Washington",
    "832675429": "Headway",
    # Every NPPES record is the legal name; patients and insurer finders know it as ZoomCare.
    "832849989": "ZoomCare",
}


def tidy_name(raw: str) -> str:
    """'PUGET SOUND PT, P.L.L.C.' -> 'Puget Sound PT'; 'Legal LLC DBA Brand' -> 'Brand'."""
    # First brand after "dba"; a second "dba" usually names a truncated sub-site.
    if m := re.search(r"(?:^|[\s,-])(?:dba|d/b/a)\b[\s:.-]*(\S.+?)(?:\s+-?(?:dba|d/b/a)\b.*)?$", raw, re.I):
        raw = m[1]
    s = re.sub(r"\(\+\d+ groups?\)", "", raw)
    s = re.sub(r"_\d{6,}.*$", "", s)
    s = re.sub(r"^\d(?=[A-Z][a-z])", "", s)
    s = re.sub(r"\s*\*[^*]*\*?\s*$", "", s)
    s = re.sub(r"\b([A-Za-z])\.(?=[A-Za-z]\b)", r"\1", s).replace(".", "")
    s = re.sub(r",?\s+(inc|llc|pllc|pc|p c|ps|p s|inc ps|pllp|llp|lp|corp|corporation|co|ltd)\b\s*(ps|p s)?\s*$", "", s.strip(), flags=re.I)
    s = re.sub(r",?\s+(inc|pllc|llc)\s*$", "", s, flags=re.I)
    s = re.sub(r",?\s+a professional\b.*$|,?\s+prof(essional)?\s*$", "", s, flags=re.I)
    words = []
    for i, w in enumerate(s.split()):
        low = w.lower().strip(",")
        if low in _KEEP_UPPER:
            words.append(w.upper())
        elif i and low in _SMALL:
            words.append(low)
        elif w.isupper() or w.islower():
            words.append(re.sub(r"(^|[-/&(])([a-z])", lambda m: m[1] + m[2].upper(), w.lower()))
        elif "'S" in w:
            words.append(w.replace("'S", "'s"))
        else:
            words.append(w)
    return " ".join(words).strip(" ,")


def _taxonomy_sql(who: str, column: str = "tax") -> str:
    return "(" + " OR ".join(f"(' ' || {column}) LIKE '% {p}%'" for p in WHO[who]) + ")"


def _pos_ok(service_codes: str, wanted: tuple[str, ...]) -> bool:
    codes = {c.strip() for c in service_codes.split(",") if c.strip()}
    return not codes or any(c.startswith("CSTM") for c in codes) or bool(codes & set(wanted))


def _modifier_rank(mods: str, wanted: str) -> int | None:
    """Lower is better; None means this price is for something else (e.g. only reading the scan)."""
    have = {m.strip().upper() for m in mods.split(",") if m.strip()}
    if wanted:
        if have == {wanted}:
            return 0
        if wanted in have and not have & ({"RR", "NU", "UE"} - {wanted}):
            return 1
        # An unmarked price on an item that can be rented or bought is ambiguous, but usually a purchase.
        return 2 if not have and wanted == "NU" else None
    if not have:
        return 0
    return 1 if have <= _BENIGN else None


class PriceBook:
    """Builds ``prices[service_id][clinic_id][carrier] = dollars``."""

    sources = SOURCES

    def __init__(self, parquet_dir: Path, registry: Path):
        self.dir = parquet_dir
        self._practices: dict[str, set[str]] = {}
        self.con = duckdb.connect()
        self.con.execute(f"CREATE TABLE reg AS SELECT * FROM '{registry}'")
        self._load_groups()
        self._name_clinics()
        self._drop_unlikely_networks()

    # -- identity -----------------------------------------------------------------------------

    def _sources(self, carrier: str) -> list[Path]:
        found = [self.dir / f"kc_{carrier}"] + sorted(self.dir.glob(f"kc_{carrier}_*"))
        return [d for d in found if (d / "rates.parquet").exists()]

    def _load_groups(self) -> None:
        """Every (carrier, provider group, tax id, NPI) that touches a King County provider."""
        self.con.execute("CREATE TABLE grp(src VARCHAR, carrier VARCHAR, pg BIGINT, tin VARCHAR, bname VARCHAR, npi VARCHAR)")
        for carrier in self.sources:
            for d in self._sources(carrier):
                self.con.execute(
                    f"INSERT INTO grp SELECT DISTINCT '{d.name}', '{carrier}', p.provider_group_id,"
                    f" regexp_replace(p.tin, '[^0-9]', '', 'g'), p.business_name, p.npi"
                    f" FROM '{d}/providers.parquet' p JOIN reg USING (npi)"
                )
        # Some files put an NPI in the tax-id field. Borrow the tax id other insurers list for that provider.
        self.con.execute(
            "CREATE TABLE npi_tin AS SELECT npi, arg_max(tin, n) tin FROM"
            " (SELECT npi, tin, count(*) n FROM grp WHERE length(tin) BETWEEN 8 AND 9 GROUP BY 1, 2) GROUP BY 1"
        )
        self.con.execute(
            "CREATE TABLE g AS SELECT DISTINCT grp.src, grp.carrier, grp.pg, grp.npi, grp.bname,"
            " CASE WHEN length(grp.tin) BETWEEN 8 AND 9 THEN lpad(grp.tin, 9, '0')"
            "      ELSE coalesce(lpad(t.tin, 9, '0'), 'npi' || grp.npi) END AS org"
            " FROM grp LEFT JOIN npi_tin t USING (npi)"
        )
        self._drop_distant_groups()

    def _drop_distant_groups(self) -> None:
        """Forget groups based elsewhere, like a rural hospital with one remote radiologist in Seattle."""
        everyone = " UNION ".join(
            f"SELECT lpad(regexp_replace(tin, '[^0-9]', '', 'g'), 9, '0') org, npi FROM '{d}/providers.parquet'"
            for carrier in self.sources for d in self._sources(carrier)
        )
        national = " OR ".join(f"lower(r.org) LIKE '{k}%'" for k in NATIONAL)
        self.con.execute(
            f"CREATE TABLE local AS WITH total AS (SELECT org, count(*) n FROM ({everyone}) GROUP BY 1),"
            f" here AS (SELECT g.org, count(DISTINCT npi) FILTER (r.king) k, bool_or(r.kind = '2' AND (r.king OR {national})) office"
            f" FROM g JOIN reg r USING (npi) GROUP BY 1)"
            f" SELECT here.org FROM here LEFT JOIN total USING (org) WHERE office OR k >= 50 OR k >= 0.2 * coalesce(total.n, 1)"
        )
        self.con.execute("DELETE FROM g WHERE org NOT IN (SELECT org FROM local)")

    def _name_clinics(self) -> None:
        names: dict[str, Counter] = defaultdict(Counter)
        trust = {"regence": 60, "bridgespan": 60, "ambetter": 40, "premera": 30, "lifewise": 30, BLUECARD: 30, "molina": 5}
        # Some insurers put a doctor's own name in the business-name field; don't let it name a whole clinic.
        people = {
            (f.split()[0].lower(), ln.split()[-1].lower())
            for f, ln in self.con.execute("SELECT DISTINCT first, last FROM reg WHERE kind = '1' AND first <> '' AND last <> ''").fetchall()
        }
        is_person = lambda n: len(w := re.findall(r"[a-z'-]+", n.lower())) > 1 and (w[0], w[-1]) in people  # noqa: E731
        # A group listed under many different names in one file is being listed by doctor, not by clinic.
        by_doctor = set(self.con.execute("SELECT org, carrier FROM g GROUP BY 1, 2 HAVING count(DISTINCT bname) > 12").fetchall())
        for org, carrier, bname, n in self.con.execute(
            "SELECT org, carrier, bname, count(DISTINCT npi) FROM g WHERE bname <> '' GROUP BY 1, 2, 3"
        ).fetchall():
            if (org, carrier) in by_doctor:
                continue
            label = tidy_name(bname)
            if carrier in trust and len(label) > 2 and not re.search(r"no data|^tin |inline|unavail", label, re.I) and not is_person(label):
                names[org][label] += trust[carrier] + min(n, 40)
        self.clinics: dict[str, dict] = {}
        for org, kind, oname, dba, last, first, cred, addr, city, zip5, phone, king in self.con.execute(
            "SELECT DISTINCT g.org, r.kind, r.org, r.dba, r.last, r.first, r.cred, r.addr, r.city, r.zip, r.phone, r.king"
            " FROM g JOIN reg r USING (npi)"
        ).fetchall():
            c = self.clinics.setdefault(org, {"sites": Counter(), "offices": set(), "orgs": Counter(), "people": [], "phones": {}, "national": None, "king": False})
            c["king"] |= king
            if king:
                site = (zip5, addr, city)
                c["sites"][site] += 25 if kind == "2" else 1
                if kind == "2":
                    c["offices"].add(site)
                    if phone:
                        c["phones"].setdefault(site, phone)
            if kind == "2":
                for key, (label, _) in NATIONAL.items():
                    if oname.lower().startswith(key):
                        c["national"] = label
                c["orgs"][tidy_name(oname if not dba or "unavail" in dba.lower() else dba)] += 1
            else:
                c["people"].append(f"{first.title()} {last.title()}" + (f", {cred.replace('.', '')}" if cred else ""))
        self._add_sibling_offices()
        for org, c in self.clinics.items():
            if org in KNOWN_NAMES:
                c["name"] = KNOWN_NAMES[org]
            elif c["national"]:
                c["name"] = c["national"]
            elif names.get(org):
                c["name"] = names[org].most_common(1)[0][0]
            elif c["orgs"]:
                c["name"] = c["orgs"].most_common(1)[0][0]
            elif len(c["people"]) > 8 and c["sites"]:
                (_, addr, city), _n = c["sites"].most_common(1)[0]
                c["name"] = f"Medical group at {addr.title()}, {city.title()}"
            else:
                c["name"] = tidy_name(sorted(c["people"])[0]) if c["people"] else "Unnamed clinic"

    def _add_sibling_offices(self) -> None:
        """Add a group's other offices that insurers' files leave out.

        Insurers often contract by employer id and list a group's clinicians, but only one or two of
        its office NPIs (ZoomCare: 2 of 29). Other local NPPES offices registered under the same legal
        name and taxonomy as an in-network office are the same organization's locations.
        """
        rows = self.con.execute(
            # County builds key groups as County|tin: an office listed in one county names the tin's offices in all.
            """WITH tin AS (SELECT DISTINCT org, split_part(org, '|', -1) tin FROM g),
               legal AS (SELECT DISTINCT t.tin, upper(r.org) legal, r.tax FROM g JOIN tin t USING (org) JOIN reg r USING (npi)
                 WHERE r.kind = '2' AND length(r.org) > 3),
               named AS (SELECT t.org, l.legal, l.tax FROM tin t JOIN legal l USING (tin))
               SELECT DISTINCT n.org, r.npi, r.addr, r.city, r.zip, r.phone FROM named n
               JOIN reg r ON r.kind = '2' AND r.king AND upper(r.org) = n.legal AND r.tax = n.tax
               WHERE r.npi NOT IN (SELECT npi FROM g WHERE g.org = n.org)"""
        ).fetchall()
        for org, _npi, addr, city, zip5, phone in rows:
            c = self.clinics[org]
            if not self._local_office(org, zip5, city):
                continue
            site = (zip5, addr, city)
            c["sites"][site] += 25
            c["offices"].add(site)
            if phone:
                c["phones"].setdefault(site, phone)

    def _local_office(self, org: str, zip5: str, city: str) -> bool:
        return True

    def _drop_unlikely_networks(self) -> None:
        """Forget clinics an insurer's file mentions but its network doesn't really include."""
        # A handful of stray doctors doesn't mean the whole group is in network.
        self.con.execute(
            "DELETE FROM g WHERE (org, carrier) IN (WITH n AS (SELECT org, carrier, count(DISTINCT npi) n FROM g GROUP BY 1, 2)"
            " SELECT org, carrier FROM n WHERE n < 0.1 * (SELECT max(m.n) FROM n m WHERE m.org = n.org)"
            " AND (SELECT max(m.n) FROM n m WHERE m.org = n.org) >= 20)"
        )
        self._apply_network_exclusions()

    def _apply_network_exclusions(self) -> None:
        for carrier in self.sources:
            gone = [(org, carrier) for org, c in self.clinics.items() if out_of_network(carrier, c["name"])]
            if gone:
                self.con.executemany("DELETE FROM g WHERE org = ? AND carrier = ?", gone)

    def unpriced(self, carrier: str) -> set[str]:
        """Groups an insurer lists in its network without a price for any care we cover.

        Regence does this for PacMed, Swedish, and Providence, and UnitedHealthcare for most of its network.
        """
        links = " UNION ALL ".join(f"SELECT '{d.name}' src, provider_group_id pg FROM '{d}/rate_providers.parquet'" for d in self._sources(carrier))
        return {org for (org,) in self.con.execute(
            f"SELECT g.org FROM g LEFT JOIN (SELECT DISTINCT * FROM ({links})) l USING (src, pg) WHERE g.carrier = ? GROUP BY 1 HAVING count(l.pg) = 0", [carrier]
        ).fetchall()}

    def practices(self, who: str) -> set[str]:
        """Clinics that really do this kind of care, not just employ (or misfile) one stray provider.

        Insurers publish rates for every code in a contract, so a dermatology office can "have" an MRI
        price. Require a real presence: several matching providers, or a meaningful share of the clinic.
        Scans also need somewhere to happen: an imaging center or hospital, or a radiology group.
        """
        if who not in self._practices:
            scans = who in ("imaging", "mammo")
            rows = self.con.execute(
                f"SELECT org, count(*) FILTER (hit), count(*), bool_or(hit AND kind = '2') FROM"
                f" (SELECT DISTINCT g.org, g.npi, r.kind, {_taxonomy_sql(who, 'r.tax')} AS hit FROM g JOIN reg r USING (npi)) GROUP BY org"
            ).fetchall()
            self._practices[who] = {
                org for org, hits, total, as_org in rows
                if not re.search(r"\bvamc\b|veterans", self.clinics[org]["name"], re.I)  # VA care isn't open to plan members
                and (as_org or hits >= 3 if scans else hits >= 3 or (hits and hits / total >= 0.2))
            } | self._sleep_clinics(who)
        return self._practices[who]

    def _sleep_clinics(self, who: str) -> set[str]:
        """Sleep clinics often staff PAs and nurses whose registered specialty never mentions sleep."""
        if who not in ("sleep", "cpap"):
            return set()
        return {org for org, c in self.clinics.items() if re.search(r"\bsleep\b", c["name"], re.I)}

    # -- prices -------------------------------------------------------------------------------

    def _code_rates(self, who: str, code: str, modifier: str, pos: tuple[str, ...]) -> dict[str, dict[str, float]]:
        """``{clinic: {carrier: dollars}}`` for one billing code, limited to the right specialty."""
        named = "'" + "','".join(self._sleep_clinics(who) or {"-"}) + "'"
        picked: dict[tuple[str, str], dict[int, list[tuple[float, int]]]] = defaultdict(lambda: defaultdict(list))
        for carrier in self.sources:
            for d in self._sources(carrier):
                rows = self.con.execute(
                    f"SELECT g.org, r.negotiated_rate, r.modifiers, r.service_codes, lower(r.billing_class), count(DISTINCT g.npi)"
                    f" FROM '{d}/rates.parquet' r JOIN '{d}/rate_providers.parquet' rp USING (rate_group_id)"
                    f" JOIN g ON g.src = '{d.name}' AND g.pg = rp.provider_group_id JOIN reg ON reg.npi = g.npi"
                    f" WHERE r.billing_code = ? AND lower(r.negotiated_type) NOT IN {_DOLLAR_TYPES}"
                    f" AND r.negotiated_rate >= {_MIN_RATE} AND ({_taxonomy_sql(who, 'reg.tax')} OR g.org IN ({named})) GROUP BY ALL",
                    [code],
                ).fetchall()
                for org, rate, mods, places, klass, n in rows:
                    if org not in self.practices(who):
                        continue
                    rank = _modifier_rank(mods, modifier)
                    if rank is None or not _pos_ok(places, pos):
                        continue
                    # UHC labels everything institutional; elsewhere prefer the professional price.
                    if klass == "institutional" and carrier != "uhc":
                        rank += 10
                    picked[(org, carrier)][rank].append((rate, n))
        out: dict[str, dict[str, float]] = defaultdict(dict)
        for (org, carrier), by_rank in picked.items():
            rates = by_rank[min(by_rank)]
            out[org][carrier] = round(statistics.median([r for r, n in rates for _ in range(min(n, 50))]), 2)
        return out

    def service_prices(self, s: Service) -> dict[str, dict[str, float]]:
        """Sum the bundle. A clinic needs a price for every code in it to be listed for that insurer."""
        parts = [(self._code_rates(s.who, code, s.modifier, s.pos), qty) for code, qty in s.codes]
        out: dict[str, dict[str, float]] = {}
        for org in set.intersection(*(set(p) for p, _ in parts)):
            carriers = set.intersection(*(set(p[org]) for p, _ in parts))
            prices = {c: round(sum(p[org][c] * q for p, q in parts), 2) for c in carriers}
            if prices and (self.clinics[org]["king"] or (self.clinics[org]["national"] and s.group in ("dme", "lab"))):
                out[org] = prices
        return out

    def hospital_price(self, s: Service) -> dict | None:
        """What a hospital itself typically charges for this, on top of whoever performs or reads it."""
        per_carrier = []
        for carrier in ("regence", "chpw"):
            total = [0.0, 0.0, 0.0]
            for code, qty in s.codes:
                row = self.con.execute(
                    f"SELECT count(*), quantile_cont(negotiated_rate, [0.25, 0.5, 0.75]) FROM '{self.dir}/kc_{carrier}/rates.parquet'"
                    f" WHERE billing_code = ? AND lower(billing_class) = 'institutional' AND lower(negotiated_type) NOT IN {_DOLLAR_TYPES}"
                    f" AND negotiated_rate > 1", [code]).fetchone()
                if row[0] < 4:
                    break
                total = [t + q * qty for t, q in zip(total, row[1])]
            else:
                per_carrier.append(total)
        if not per_carrier:
            return None
        low, typical, high = (round(statistics.mean(x), 0) for x in zip(*per_carrier))
        return {"low": low, "typical": typical, "high": high}

    def facility_fees(self) -> dict[str, dict]:
        """Typical hospital charge per event from the two insurers that publish clean hospital prices."""
        fees = {}
        for key, (code, label) in FACILITY_CODES.items():
            rates: list[float] = []
            for carrier in ("regence", "chpw"):
                d = self.dir / f"kc_{carrier}"
                rates += [
                    r for (r,) in self.con.execute(
                        f"SELECT negotiated_rate FROM '{d}/rates.parquet' WHERE billing_code = ?"
                        f" AND lower(billing_class) = 'institutional' AND lower(negotiated_type) NOT IN {_DOLLAR_TYPES}"
                        f" AND negotiated_rate > 100", [code]).fetchall()
                ]
            if rates:
                q = statistics.quantiles(rates, n=10) if len(rates) > 3 else [min(rates)] * 9
                fees[key] = {"label": label, "typical": round(statistics.median(rates), -1), "low": round(q[0], -1), "high": round(q[8], -1), "n": len(rates)}
        return fees


def summarize(prices: dict[str, dict[str, float]]) -> dict[str, dict]:
    """Per-insurer median, 10th and 90th percentile across King County clinics."""
    by_carrier: dict[str, list[float]] = defaultdict(list)
    for row in prices.values():
        for carrier, rate in row.items():
            by_carrier[carrier].append(rate)
    out = {}
    for carrier, vals in by_carrier.items():
        vals.sort()
        pick = lambda q: vals[min(len(vals) - 1, int(q * len(vals)))]  # noqa: E731, B023
        out[carrier] = {"mid": round(statistics.median(vals), 2), "low": pick(0.1), "high": pick(0.9), "n": len(vals)}
    return out


__all__ = ["BLUECARD", "CARRIERS", "PriceBook", "SERVICES", "summarize", "tidy_name"]
