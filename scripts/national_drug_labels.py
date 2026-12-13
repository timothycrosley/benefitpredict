"""Resolve unambiguous generic oral products from RxNorm structured labels."""

import re
from collections import defaultdict
from zipfile import ZipFile


def labels(rxnorm, prices):
    # A generic must match one exact RxNorm product by its full name or a
    # structured product label. Do not remove salts or guess release duration.
    result = defaultdict(set)
    for code, (name, _, unit) in prices["products"].items():
        if unit in ("tablet", "capsule") and "[" not in name:
            result[name.lower()].add(code)
    with ZipFile(rxnorm) as book:
        if prices["rxnorm"] not in book.namelist():
            raise ValueError("Rebuild CMS prices using the current RxNorm release")
        with book.open("rrf/RXNCONSO.RRF") as source:
            for line in source:
                if b"|MTHSPL|DP|" not in line:
                    continue
                f = line.decode().split("|")
                if f[16] != "N":
                    continue
                name = f[14].lower()
                if "[" in name:
                    continue
                name = re.sub(
                    r"oral (tablet|capsule), delayed release$",
                    r"delayed release oral \1",
                    name,
                )
                result[name].add(f[0])
    return {
        name: code
        for name, codes in result.items()
        if len(codes) == 1
        and (code := next(iter(codes))) in prices["products"]
        and "[" not in prices["products"][code][0]
    }
