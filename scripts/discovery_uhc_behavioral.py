"""Audit retained UHC affiliate index markets without printing plan or sponsor details."""

import hashlib
from collections import Counter
from compression import zstd

import ijson

from scripts.discovery_rates import require
from scripts.wa_storage import ROOT

PREFIX = (
    "https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/"
)
PINS = {
    "2026-12-01_UnitedHealthcare-Benefits-of-TX-Inc_index.json": "51e7526156ab0a181f0488843162ca225551c75f1320fb6f793218823622d54a",
    "2026-12-01_UnitedHealthcare-Community-Plan-Inc_index.json": "ada1e2b50adbb9bc747e0fd36d20e9dea391344b71b055ab306e8a4e5ccd085e",
    "2026-12-01_UnitedHealthcare-Insurance-Company_index.json": "63e44d3c36b45af01921ff5114d4358a6ea28c59af2a0cf1421e4bcf82699e50",
    "2026-12-01_UnitedHealthcare-of-Alabama-Inc_index.json": "8c98d82d88fba4efe8021a03ff07436996363a80e976da2fdfce2ee22ca8cb86",
    "2026-12-01_UnitedHealthcare-of-Arizona-Inc_index.json": "966c72a1be8122fe00931f8e16216228647dff89f8032893e5a7f1d2b23f458f",
    "2026-12-01_UnitedHealthcare-of-Florida-Inc_index.json": "7ecc487f86be299daa678e516abcdb50a288f1bd4e327a26b41f58998862658c",
    "2026-12-01_UnitedHealthcare-of-Illinois-Inc_index.json": "59d25d072968f6f159fe849644973fd28fc1f23644765cf6538d2aa344b34f44",
    "2026-12-01_UnitedHealthcare-of-Mississippi-Inc_index.json": "c4f82096ee5d2436cb4dc59c88b94af1bdac3cc29fe86e6df92ff7b5d853c72b",
    "2026-12-01_UnitedHealthcare-of-New-Mexico-Inc_index.json": "c12e5b08248eede615e66c6b416e91d40cc3e62f8acae3a587f4a002d07682ba",
    "2026-12-01_UnitedHealthcare-of-New-York-Inc_index.json": "d5119e9057970bc200092518a4b885e36a4f4314887bb7cc405c564cf718af79",
    "2026-12-01_UnitedHealthcare-of-North-Carolina-Inc_index.json": "2a53b32aec951db722deb71a2c8a62ccedd3ba646b8e2caa9e1ac05fbe27d108",
    "2026-12-01_UnitedHealthcare-of-Ohio-Inc_index.json": "ab3dfc9e0475a5dc7d41dd66fa29ed7b1a7c1878f27af456d2c153ac9fbaab8c",
    "2026-12-01_UnitedHealthcare-of-Oklahoma-Inc_index.json": "b7377b6a038e322b85fe99c90c368dde071de244130cb465adfa032ae0ae13b3",
    "2026-12-01_UnitedHealthcare-of-Oregon-Inc_index.json": "d0e879ff68dd81967078f3d0982ed556f31baa63b0fb81fb4b8feacd27f75fd1",
    "2026-12-01_UnitedHealthcare-of-South-Carolina-Inc_index.json": "8d3ba459a564c75da52b03b2c587542147f14f1c0143aafb79a5166e8e181974",
    "2026-12-01_UnitedHealthcare-of-Texas-Inc_index.json": "4de7fa6faf130433a54930ce2031fb82e719b8281765aa991f17f45c1240efb9",
    "2026-12-01_UnitedHealthcare-of-Wisconsin-Inc_index.json": "183adaadc14ba5e6fc274f3df83726541298d4ec8123223f8732ede198681d52",
    "2026-12-01_UnitedHealthcare-of-the-Midlands-Inc_index.json": "f27698d17c07e33d420a11d92056eb5cb3c05b17a239a408867d4dd75937de19",
}


class Reader:
    def __init__(self, stream):
        self.stream = stream
        self.sha = hashlib.sha256()

    def read(self, n):
        data = self.stream.read(n)
        self.sha.update(data)
        return data


def classify(url):
    u = url.lower()
    if "optum-health-behavioral-services--ohbs-_5" in u:
        return "OHBS"
    if "behavior-health_p3" in u:
        return "P3"
    if any(v in u for v in ("behav", "ohbs", "obh", "ubh", "mental-health")):
        return "other BH"
    if "optum-everycare" in u:
        return "Everycare"
    if "optum" in u:
        return "other Optum"
    return None


def audit(stream):
    root = "reporting_structure.item"
    counts = Counter()
    routes = set()
    plans = Counter()
    names = set()
    routes_count = 0
    update = None
    count = 0
    for k, event, v in ijson.parse(stream):
        if k == "last_updated_on":
            update = v
        elif k == root and event == "start_map":
            count += 1
            plans.clear()
            routes_count = 0
            names.clear()
            routes.clear()
        elif k == root + ".reporting_plans.item" and event == "start_map":
            market = kind = "absent"
        elif k == root + ".reporting_plans.item.plan_id_type":
            kind = v
        elif k == root + ".reporting_plans.item.plan_market_type":
            market = v
        elif k == root + ".reporting_plans.item.plan_name" and classify(v or ""):
            names.add(classify(v))
        elif k == root + ".reporting_plans.item" and event == "end_map":
            plans[market, kind] += 1
        elif k == root + ".in_network_files.item.location":
            routes_count += 1
            if tag := classify(v):
                routes.add(tag)
        elif k == root and event == "end_map":
            for tag in routes:
                counts[tag, "groups"] += 1
                for key, n in plans.items():
                    counts[tag, *key] += n
            if names and not routes:
                status = (
                    "Everycare no file"
                    if names == {"Everycare"} and not routes_count
                    else "review named"
                )
                counts[status, "groups"] += 1
                for key, n in plans.items():
                    counts[status, *key] += n
    return count, update, counts


def run():
    all_counts = Counter()
    total = 0
    for name, h in sorted(PINS.items()):
        with zstd.open(ROOT / "archive/blobs" / h[:2] / (h + ".json.zst"), "rb") as f:
            s = Reader(f)
            n, date, c = audit(s)
            require(s.sha.hexdigest() == h and n > 0, "Index changed")
            print(name, n, date, dict(c))
            total += n
            all_counts.update(c)
    print(total, dict(all_counts))


if __name__ == "__main__":
    run()
