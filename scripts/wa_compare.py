"""Compare two WA release candidates (website trees) by network, county and code.

Usage: .venv/bin/python -B -m scripts.wa_compare OLD_WEBSITE NEW_WEBSITE
Prints rows, codes and providers per network, per-county totals, and how often a
(county, code, network) price present in both moved by more than 1%.
"""

import gzip
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def read(p):
    return json.loads(gzip.decompress(p.read_bytes()))


def load(site):
    site = Path(site)
    index = read(site / "index.json.gz")
    rows = Counter()
    codes = defaultdict(set)
    providers = defaultdict(set)
    county_rows = Counter()
    medians = {}
    for county in index["counties"]:
        d = site / county.lower().replace(" ", "-")
        for part in d.glob("part-*.json.gz"):
            for code, entries in read(part).items():
                by_net = defaultdict(list)
                for pid, net, basis, role, mode, cents in entries:
                    rows[net] += 1
                    codes[net].add(code)
                    providers[net].add((county, pid))
                    county_rows[county] += 1
                    by_net[net].append(cents[0])
                for net, v in by_net.items():
                    v.sort()
                    medians[(county, code, net)] = v[len(v) // 2]
    return index, rows, codes, providers, county_rows, medians


def main(old, new):
    oi, orows, ocodes, oprov, ocounty, omed = load(old)
    ni, nrows, ncodes, nprov, ncounty, nmed = load(new)
    print(f"{'network':20} {'rows old':>10} {'rows new':>10} {'codes old':>9} {'codes new':>9} {'prov old':>8} {'prov new':>8}  link / date (new)")
    for net in sorted(set(orows) | set(nrows) | set(ni["networks"])):
        meta = ni["networks"].get(net, {})
        print(f"{net:20} {orows[net]:>10} {nrows[net]:>10} {len(ocodes[net]):>9} {len(ncodes[net]):>9} "
              f"{len(oprov[net]):>8} {len(nprov[net]):>8}  {meta.get('link')} / {meta.get('date')}")
    lost = [c for c in ocounty if ncounty[c] < ocounty[c] * 0.9]
    print("counties", len(ocounty), "->", len(ncounty), "; counties with >10% fewer rows:", lost)
    both = set(omed) & set(nmed)
    moved = [k for k in both if abs(nmed[k] - omed[k]) > 0.01 * omed[k]]
    by = Counter(k[2] for k in moved)
    tot = Counter(k[2] for k in both)
    print("shared (county, code, network) cells:", len(both), "median price moved >1%:", len(moved))
    for net in sorted(tot):
        print(f"  {net:20} {by[net]:>8} / {tot[net]}")
    print("index keys", sorted(oi), "->", sorted(ni))


if __name__ == "__main__":
    main(*sys.argv[1:3])
