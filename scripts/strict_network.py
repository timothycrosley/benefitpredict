"""Resolve individual TOC networks by complete label or filed directory ID."""

import re
from collections import defaultdict
from urllib.parse import parse_qs, urlsplit


def label(value):
    return " ".join((value or "").casefold().split())


class NetworkIndex:
    def __init__(self, tocs, urls, groups):
        self.by_key = defaultdict(set)
        for idx, plans, files in groups:
            toc = tocs[idx]
            oscar = (
                urlsplit(toc).hostname == "hioscar-cms-tic-us-east-1.s3.amazonaws.com"
            )
            rates = frozenset(
                urls[k]
                for k, d in files
                if not re.search(
                    r"allowed[-_ ]?amount|out.of.network|eyemed|visioncare|dental|versanthealth",
                    (d or "") + " " + urls[k].split("?")[0],
                    re.IGNORECASE,
                )
            )
            if oscar:
                rates = frozenset(u for u in rates if "/negotiated_rates/" in u)
            if not rates:
                continue
            for raw, name, _ in plans:
                key = (raw or "").upper().replace("-", "")
                if not re.fullmatch(r"\d{5}(?:[A-Z]{2}\d{3})?", key):
                    continue
                if label(name):
                    self.by_key[toc, key, "name", label(name)].add(rates)
                if oscar:
                    for u in rates:
                        m = re.fullmatch(
                            r"\d{8}-oscar-(\d+)-in-network.json",
                            urlsplit(u).path.split("/")[-1],
                        )
                        if m:
                            self.by_key[toc, key, "id", m[1]].add(frozenset([u]))

    def resolve(self, pid, name, tocs, directory=""):
        """Distinct competing file sets fail closed, even for identical names."""
        parsed = urlsplit(directory)
        ids = (
            parse_qs(parsed.query).get("networkId", [])
            if parsed.hostname in ("www.hioscar.com", "hioscar.com")
            else []
        )
        if len(ids) > 1:
            return None, "ambiguous directory ID"
        matches = set()
        for toc in tocs:
            for scope in (pid[:10], pid[:5]):
                names = self.by_key.get((toc, scope, "name", label(name)), set())
                if ids:
                    found = self.by_key.get((toc, scope, "id", ids[0]), set())
                    if names and names != found:
                        return None, "name and ID disagree"
                else:
                    found = names
                matches.update(found)
        if len(matches) != 1:
            return None, "multiple file sets" if matches else "no exact TOC match"
        return matches.pop(), "directory ID " + ids[0] if ids else "full network name"


class FiledNetworks:
    """Require an unambiguous plan-to-network filing in the plan year."""

    def __init__(self, root):
        import csv
        import io
        import zipfile

        self.directories = defaultdict(set)
        self.plans = defaultdict(set)
        self.names = defaultdict(set)

        def records(data):
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("cp1252")
            for row in csv.DictReader(io.StringIO(text)):
                yield {k.lower().replace(" ", ""): v for k, v in row.items() if k}

        def register(year, pr, nr):
            for row in records(nr):
                issuer = row["issuerid"]
                network = row["networkid"]
                name = row["networkname"].strip()
                self.directories[year, issuer, network].add((name, row["networkurl"]))
                self.names[year, issuer, label(name)].add(network)
            for row in records(pr):
                self.plans[year, row["standardcomponentid"]].add(row["networkid"])

        p = root / "annual-inputs"
        with (
            zipfile.ZipFile(p / "plan-attributes-puf.zip") as plans,
            zipfile.ZipFile(p / "network-puf.zip") as networks,
        ):
            register(
                "2027",
                plans.read("plan-attributes-puf.csv"),
                networks.read("network-puf.csv"),
            )
        ga = root / "ga-access-2027/ga"
        register(
            "2027", (ga / "PLAN.csv").read_bytes(), (ga / "NTWRK.csv").read_bytes()
        )
        for path in sorted(p.glob("*.zip")):
            with zipfile.ZipFile(path) as archive:
                pr = [
                    s for s in archive.namelist() if "Plans" in s and s.endswith(".csv")
                ]
                nr = [
                    s
                    for s in archive.namelist()
                    if "Networks" in s and s.endswith(".csv")
                ]
                if len(pr) == len(nr) == 1:
                    register("2026", archive.read(pr[0]), archive.read(nr[0]))

    def lookup(self, year, pid, nid, name):
        year = str(year)
        issuer = pid[:5]
        entries = self.directories.get((year, issuer, nid), set())
        if len(entries) != 1 or self.plans.get((year, pid)) != {nid}:
            return None
        filed, url = next(iter(entries))
        if (
            label(name)
            and label(filed) == label(name)
            and self.names[year, issuer, label(name)] == {nid}
        ):
            return url
        return None


def marketplace_component(value):
    """Accept component-level records and explicit marketplace variants only."""
    match = re.fullmatch(r"(\d{5}[A-Z]{2}\d{7})(?:-?0[1-6])?", str(value).upper())
    return match[1] if match else None


def network_key(value):
    # Keep plan type, tier numbers, geography and product qualifiers significant.
    words = re.findall(r"[a-z]+|[0-9]+", value.casefold())
    return "".join(
        w
        for w in words
        if w
        not in {
            "the",
            "of",
            "and",
            "network",
            "individual",
            "plan",
            "plans",
            "marketplace",
            "exchange",
        }
    )


def recovery_rule(filed, nid, source_names):
    """filed maps network IDs to complete names for one issuer/state/market/year."""
    if nid not in filed:
        return None
    if len(filed) == 1:
        return "single-network"
    keys = {network_key(n) for n in source_names} - {""}
    matches = {k for k, v in filed.items() if network_key(v) in keys}
    return "normalized unique" if matches == {nid} else None
