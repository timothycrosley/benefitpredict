"""Local Washington data reader. Uses only the Python standard library."""

import gzip
import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile


def slug(county):
    return county.lower().replace(" ", "-")


class Washington:
    def __init__(self, path):
        self.path = path
        self.read = lru_cache(maxsize=6)(self._read)
        self.index = self.read("index")
        self.codes = self.index["codes"]
        self.groups = self.index["groups"]

    def _read(self, name):
        with ZipFile(self.path) as z:
            return json.loads(gzip.decompress(z.read(name + ".json.gz")))

    def years(self, county):
        return sorted(k for k in self.read(slug(county) + "/plans") if k.isdigit())

    def plans(self, county, year=None):
        """Plans for a year (default: the latest year listed)."""
        data = self.read(slug(county) + "/plans")
        return data[str(year or self.years(county)[-1])]

    def _providers(self, county):
        data = self.read(slug(county) + "/plans")
        # Format 3 keeps providers per county; format 2 kept them under 2026.
        book = data if "providers" in data else data["2026"]
        return book["providers"], book["referrals"]

    def drugs(self):
        return self.read("drugs")

    def spreads(self, county):
        """All within-provider multi-code spreads above thirty percent."""
        providers, _ = self._providers(county)
        for group, index, network, basis, role, mode, cents in self.read(
            slug(county) + "/spreads"
        ):
            provider, city, *_ = providers[index]
            yield {
                "group": group,
                "service": self.groups[group]["name"],
                "network": network,
                "provider": provider,
                "city": city,
                "basis": basis,
                "role": role,
                "modifier": mode,
                "prices": [value / 100 for value in cents],
                "difference_percent": round((max(cents) / min(cents) - 1) * 100, 2),
            }

    def resolve(self, codes):
        """Return recognized billing codes, preserving leading zeros."""
        if isinstance(codes, str):
            codes = re.split(r"[\s,;]+", codes)
        found = set()
        for raw in codes:
            code = str(raw).strip().upper()
            direct = "MS-DRG-" + code if re.fullmatch("[0-9]{3}", code) else code
            if direct in self.codes:
                found.add(direct)
        return sorted(found)

    def lookup(self, county, group=None, *, codes=None, plan=None, year=None):
        """Prices are each network's latest disclosure; the plan year only picks plans.

        Without a year, a plan ID is looked up in every year, and no plan means
        the latest year's networks."""
        if (group is None) == (codes is None):
            raise ValueError("Choose a group or a list")
        years = [str(year)] if year else self.years(county)[::-1]
        if plan is None:
            years = years[:1]
        routes = {
            p["network"]
            for y in years
            for p in self.plans(county, y)["plans"]
            if plan is None or plan == p["id"]
        }
        providers, referrals = self._providers(county)
        result = []
        selected = (
            self.resolve(codes)
            if codes is not None
            else self.groups.get(group, {}).get("codes", [])
        )
        for code in selected:
            g = self.codes[code]
            part = self.groups[g]["part"]
            rows = self.read(slug(county) + "/" + part).get(code, [])
            for i, net, kind, role, mode, cents in rows:
                if net not in routes:
                    continue
                name, city, *rest = providers[i]
                result.append(
                    {
                        "code": code,
                        "group": g,
                        "service": self.groups[g]["name"],
                        "provider": name,
                        "city": city,
                        "offices": rest[0] if rest else None,
                        "network": net,
                        "snapshot": self.index["networks"][net]["date"],
                        "link": self.index["networks"][net]["link"],
                        "basis": kind,
                        "role": role,
                        "modifier": mode,
                        "prices": [x / 100 for x in cents],
                        "spread": max(cents) * 10 > min(cents) * 13,
                        "referral": net in referrals.get(str(i), []),
                    }
                )
        return result


def download(state, *, bundle=None):
    """Open the verified local snapshot. No network access or extraction."""
    if state.upper() != "WA":
        raise ValueError("Washington only")
    path = Path(bundle or os.getenv("BP_WA_BUNDLE", Path(__file__).with_name("WA.zip")))
    with path.open("rb") as stream:
        if (
            hashlib.file_digest(stream, "sha256").hexdigest()
            != path.with_suffix(".sha256").read_text().strip()
        ):
            raise ValueError("Bundle checksum mismatch")
    return Washington(path)
