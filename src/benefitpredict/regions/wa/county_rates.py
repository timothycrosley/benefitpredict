"""Join the statewide registry once, keeping clinic identity and rates county-specific."""
from collections import defaultdict
import json
from pathlib import Path

from . import wa_data_root
from .king.build import _sells_equipment, drop_outliers
from .king.prices import CARRIERS, KNOWN_NAMES, SERVICES, SOURCES, PriceBook
from .king.registry import build_registry

WA = wa_data_root()


ADDITIONAL = {
    "kaiser_nw": ("wa_kaiser_nw",),
    "regence_or": ("wa_regence_or", "wa_regence_or_wrcn"),
    "regence_or_legacy": ("wa_regence_or_legacy",),
}


class CountyBook(PriceBook):
    sources = (*SOURCES, *ADDITIONAL)

    def _sources(self, carrier):
        if carrier in ADDITIONAL:
            return [self.dir / name for name in ADDITIONAL[carrier]
                    if (self.dir / name / "rates.parquet").exists()]
        return super()._sources(carrier)

    def _apply_network_exclusions(self):
        # King-specific hospital exclusions and BlueCard verifications do not extend across WA.
        pass

    def _drop_distant_groups(self):
        super()._drop_distant_groups()
        self.con.execute("CREATE TABLE counties(zip VARCHAR, county VARCHAR)")
        self.con.executemany("INSERT INTO counties VALUES (?, ?)", list(json.loads((WA / "data/zip-counties.json").read_text()).items()))
        self.con.execute("CREATE TABLE overrides(zip VARCHAR, city VARCHAR, county VARCHAR)")
        overrides = read(WA / "data/zip-cities.json")
        self.con.executemany("INSERT INTO overrides VALUES (?, ?, ?)",
                             [(z, city, county) for z, cities in overrides.items() for city, county in cities.items()])
        self.con.execute("""CREATE OR REPLACE TABLE g AS
            SELECT g.* EXCLUDE(org), coalesce(o.county,c.county) || '|' || g.org AS org
            FROM g JOIN reg r USING(npi) JOIN counties c ON c.zip=r.zip
            LEFT JOIN overrides o ON o.zip=r.zip AND o.city=upper(r.city) WHERE r.state='WA'""")

    def _local_office(self, org, zip5, city):
        # Groups are keyed by county; an office elsewhere in WA belongs to that county's group.
        if not hasattr(self, "_zip_county"):
            self._zip_county = read(WA / "data/zip-counties.json")
            self._zip_city = read(WA / "data/zip-cities.json")
        county = self._zip_city.get(zip5, {}).get(city.upper()) or self._zip_county.get(zip5)
        return county == org.split("|")[0]

    def _name_clinics(self):
        super()._name_clinics()
        for org, clinic in self.clinics.items():
            clinic["name"] = KNOWN_NAMES.get(org.split("|")[1], clinic["name"])


def extract(cache, work):
    """Intermediate files stay outside the public site. No provider addresses in published data."""
    work.mkdir(parents=True, exist_ok=True)
    registry = work / "registry.parquet"
    source = max((cache / "raw/nppes").glob("*.zip"), key=lambda f: f.stat().st_mtime)
    if not registry.exists() or source.stat().st_mtime > registry.stat().st_mtime:
        build_registry(source, registry, statewide=True)
    kp_ids = set(read(cache / "parquet/wa_kaiser_nw/plans.json"))
    for path in WA.glob("*/data/plans.json"):
        for year in read(path).values():
            for plan in year["plans"]:
                if plan["carrier"] == "kaiser_nw" and plan["id"] not in kp_ids:
                    raise ValueError(f"Unconfirmed Northwest network {plan['id']}")
    for folders in ADDITIONAL.values():
        for folder in folders:
            if not (cache / "parquet" / folder / "rates.parquet").exists():
                raise ValueError(f"Missing input {folder}")
    book = CountyBook(cache / "parquet", registry)
    for carrier in book.sources:
        if not book._sources(carrier):
            raise ValueError(f"Missing input for {carrier}")
    print(len(book.clinics), "groups", flush=True)
    rates = {}
    for s in SERVICES:
        raw = drop_outliers(book.service_prices(s))
        rates[s.id] = {o: raw[o] for o in sorted(raw) if _sells_equipment(book, o, s)}
        print(s.id, len(rates[s.id]), flush=True)
    (work / "rates.json").write_text(json.dumps(rates))
    missing = {c: book.unpriced(c) for c in (*CARRIERS, *ADDITIONAL) if c not in ("kaiser", "kaiser_nw") and book._sources(c)}
    members = defaultdict(list)
    for org, carrier in book.con.execute("SELECT DISTINCT org, carrier FROM g ORDER BY ALL").fetchall():
        members[org].append(carrier)
    groups = {}
    for o, c in book.clinics.items():
        sites = [[z, city.title(), n, c["phones"].get((z, addr, city)), int((z, addr, city) in c["offices"])]
                 for (z, addr, city), n in sorted(c["sites"].items())]
        groups[o] = dict(name=c["name"], size=len(c["people"]) + sum(c["orgs"].values()), sites=sites,
                         carriers=members[o], missing=[k for k in members[o] if o in missing.get(k, ())])
    (work / "groups.json").write_text(json.dumps(groups))
    doctors = book.con.execute("""SELECT r.npi, r.first, r.last, r.cred, list(DISTINCT [g.carrier, g.org] ORDER BY [g.carrier, g.org])
        FROM reg r JOIN g USING (npi) WHERE r.kind='1' AND r.last<>'' GROUP BY ALL ORDER BY r.last,r.first,r.npi""").fetchall()
    (work / "doctors.json").write_text(json.dumps(doctors))


def read(path):
    return json.loads(path.read_text())


def write(folder, name, data):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name + ".json")
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=False) + "\n")


def slug(county):
    return county.lower().replace(" ", "-")


def publish(cache, work):
    """Only local clinic IDs, providers and network columns leave the build machine."""
    import re
    import statistics
    from collections import Counter
    from .king.build import CARRIER_INFO
    from .king.networks import hospital_system, needs_referral
    from .king.prices import BLUECARD, summarize, tidy_name

    info = {**CARRIER_INFO,
            "kaiser_nw": ("Kaiser Northwest", "Kaiser Foundation Health Plan of the Northwest", "https://healthy.kaiserpermanente.org/oregon-washington/doctors-locations"),
            "regence_or_legacy": ("Regence Oregon", "Regence Oregon Legacy", "https://www.regence.com/find-a-doctor"),
            "regence_or": ("Regence Oregon", "Regence Oregon Individual Connect", "https://www.regence.com/find-a-doctor")}
    groups = read(work / "groups.json")
    # The inherited name fallback can contain a practice street. Keep addresses
    # out of both the provider search index and the clinic cards.
    unnamed = Counter()
    for org, group in sorted(groups.items()):
        if group["name"].startswith("Medical group at "):
            z, city, *_ = max(group["sites"], key=lambda site: site[2])
            key = (org.split("|")[0], z)
            unnamed[key] += 1
            group["name"] = f"Unnamed medical group {unnamed[key]} · {city} {z}"
    raw = read(work / "rates.json")
    doctors = defaultdict(list)
    for npi, first, last, cred, entries in read(work / "doctors.json"):
        title = re.sub(r"[^A-Za-z, -]", "", cred).strip(" ,")
        name = f"{tidy_name(first)} {tidy_name(last)}" + (f", {title}" if 0 < len(title) <= 12 else "")
        doctors[entries[0][1].split("|")[0]].append((npi, name, entries))
    crosswalk = read(WA / "data/zip-counties.json")
    shared = read(WA / "data/shared-zips.json")
    zips = defaultdict(dict)
    for line in (cache / "raw/reference/zcta.txt").read_text().splitlines()[1:]:
        fields = line.replace("|", "\t").split("\t")
        code = fields[0]
        if code in crosswalk:
            for name in shared.get(code, [crosswalk[code]]):
                zips[name][code] = [round(float(x), 4) for x in fields[-2:]]

    by_name = defaultdict(list)
    for org, g in sorted(groups.items(), key=lambda pair: (pair[1]["size"], pair[0])):
        by_name[org.split("|")[0], g["name"].lower()].append(org)
    lead = {o: ids[-1] for ids in by_name.values() for o in ids}
    rates = defaultdict(lambda: defaultdict(dict))
    state = {}
    for sid, rows in raw.items():
        merged = defaultdict(dict)
        for org in sorted(rows, key=lambda o: (groups[o]["size"], o)):
            merged[lead[org]].update(rows[org])
        for org, row in merged.items():
            rates[org.split("|")[0]][sid][org] = row
        state[sid] = summarize(merged)
        state[sid].pop(BLUECARD, None)
        if not state[sid]:
            raise ValueError(f"No statewide rates for {sid}")

    built = read(WA / "king/data/meta.json")["built"]
    for county in read(WA / "data/filings.json")["counties"]:
        if county == "King":
            continue
        folder = WA / slug(county) / "data"
        books = read(folder / "plans.json")
        plans = [p for book in books.values() for p in book["plans"]]
        active = {p.get("net") or p["carrier"] for p in plans}
        carriers = [k for k in info if k in active or any(p["carrier"] == k for p in plans)]
        sources = carriers + [BLUECARD]
        wanted = active | ({BLUECARD} if "regence" in active else set())

        def mask(links):
            bits = 0
            for k, o in links:
                if k in wanted:
                    bit = len(sources) if needs_referral(k, groups[o]["name"]) else sources.index(k)
                    bits |= 1 << bit
            return bits

        places, people = {}, []
        for npi, name, entries in doctors[county]:
            bits = mask(entries)
            if bits:
                org = Counter(o for k, o in entries if k in wanted).most_common(1)[0][0]
                people.append([npi, name, places.setdefault(groups[org]["name"], len(places)), bits])
        write(folder, "doctors", dict(places=list(places), doctors=people))
        write(folder, "zips", zips[county])
        write(folder, "clinic-locations", {})
        coverage, index, tables, estimates = Counter(), {}, {}, {}
        for service in SERVICES:
            sid = service.id
            local = {o: {k: v for k, v in row.items() if k in wanted}
                     for o, row in rates[county][sid].items() if wanted.intersection(row)}
            summary = summarize(local)
            summary.pop(BLUECARD, None)
            estimates[sid] = {}
            for k in carriers:
                if k in summary:
                    estimates[sid][k] = summary[k]
                else:
                    pool = summary or state[sid]
                    mid = round(statistics.median([v["mid"] for v in pool.values()]), 2)
                    estimates[sid][k] = dict(mid=mid, low=mid, high=mid, n=0, est=True, statewide=not summary)
            if service.listed:
                table = tables[sid] = []
                for o in sorted(local, key=lambda o: (-groups[o]["size"], o)):
                    table.append([index.setdefault(o, len(index)), *(local[o].get(k, 0) for k in sources)])
                    coverage.update(local[o].keys())

        clinics = []
        for org in index:
            name = groups[org]["name"]
            ids = by_name[county, name.lower()]
            sites = sorted((site for o in ids for site in groups[o]["sites"]), key=lambda s: -s[2])
            row = {"n": name, "in": mask((k, o) for o in ids for k in groups[o]["carriers"])}
            missing = sum(1 << sources.index(k) for k in active
                          if any(k in groups[o]["missing"] for o in ids)
                          and all(k not in groups[o]["carriers"] or k in groups[o]["missing"] for o in ids))
            if missing:
                row["u"] = missing
            if hospital_system(name) or re.search(r"\bhospital\b", name, re.I):
                row["h"] = 1
            code, city, count, phone, *_ = sites[0]
            offices = Counter(town for z, town, n, _, *office in sites if office and office[0])
            if len(offices) and sum(offices.values()) > 1:
                # A multi-office group is shown in the city with most of its offices.
                city = max(offices, key=lambda t: (offices[t], t == city, t))
            row["c"] = city
            # Doctors often register a home or past office; a real site is a registered office or has several doctors.
            row["z"] = {z: town for z, town, n, _, *office in reversed(sites)
                        if n >= max(2, count * .1) or (office and office[0])} or {code: city}
            if phone:
                row["p"] = phone
            clinics.append(row)
        write(folder, "clinics", clinics)
        write(folder, "clinic-prices", tables)
        service_data = read(WA / "king/data/services.json")
        for s in service_data["services"]:
            s["price"] = estimates[s["id"]]
            if "clinics" in s:
                s["clinics"] = len(tables[s["id"]])
        write(folder, "services", service_data)
        meta = dict(built=built, year=2027, carriers=[dict(id=k, name=info[k][0], full=info[k][1], find=info[k][2]) for k in carriers],
                    plans=len(books["2027"]["plans"]), clinics=len(clinics), doctors=len(people),
                    services=len(estimates), drugs=len(service_data["drugs"]), prices=sum(coverage[k] for k in active),
                    off_network={}, prices_by_carrier=dict(sorted(coverage.items())))
        write(folder, "meta", meta)
        print(county, len(people), len(clinics), meta["prices"])


if __name__ == "__main__":
    import argparse
    from benefitpredict.cache import get_cache_dir
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--publish-only", action="store_true", help="Use an existing local extraction for this snapshot")
    args = parser.parse_args()
    cache = get_cache_dir()
    work = args.work or cache / "wa-rates"
    if not args.publish_only:
        extract(cache, work)
    publish(cache, work)
