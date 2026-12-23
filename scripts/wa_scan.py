"""Deny local source terminology and enforce code scope at the release boundary."""

import gzip
import json
import re
import unicodedata

CODE = re.compile(
    r"(?<![a-z0-9])(?:[0-9]{5}|[0-9]{4}[ftum]|d[0-9]{4}|cpt|cdt)(?![a-z0-9])",
    re.IGNORECASE,
)


BILLING = re.compile(r"(?:[0-9]{5}|[0-9]{4}[FTUM]|[A-CE-Z][0-9]{4}|MS-DRG-[0-9]{3})")


def clean(text):
    return " ".join(
        re.findall("[a-z0-9]+", unicodedata.normalize("NFKC", text).lower())
    )


def terms(db):
    from scripts import wa_lookup as wa

    result = set()
    for source in wa.scope()[1].values():
        p = wa.paths(source) / "prices.parquet"
        for name, description in db.execute(
            f"""select distinct json_extract_string(service,'$.name'),regexp_replace(json_extract_string(service,'$.description'),',(,?SOI=|ATTENDING PRA DISCIPLINE:).*','') from '{p}' where upper(code_type) in ('CPT','CDT') or regexp_full_match(upper(billing_code),'[0-9]{{5}}|D[0-9]{{4}}|[0-9]{{4}}[FTUM]')"""
        ).fetchall():
            for value in [name or "", description or ""]:
                if (
                    not CODE.fullmatch(value.strip())
                    and not re.fullmatch(
                        r"(?:CPT|CDT)[ -]*[A-Z0-9]{5}", value.strip(), re.IGNORECASE
                    )
                    and clean(value)
                    not in {
                        "",
                        "medical",
                        "na",
                        "n a",
                        "none",
                        "unknown",
                        "other",
                        "not available",
                        "not applicable",
                    }
                ):
                    result.add(clean(value))
    return result


class Scan:
    def __init__(self, words):
        self.words = words
        self.seen = set()
        self.starts = {}
        for w in words:
            if " " in w:
                self.starts.setdefault(w.split()[0], set()).add(len(w.split()))

    def string(self, value):
        if value in self.seen:
            return
        norm = clean(value)
        tokens = norm.split()
        if norm in self.words or any(
            " ".join(tokens[i : i + n]) in self.words
            for i, t in enumerate(tokens)
            for n in self.starts.get(t, ())
            if i + n <= len(tokens)
        ):
            raise ValueError("restricted wording")
        self.seen.add(value)

    def walk(self, v):
        if isinstance(v, str):
            self.string(v)
        elif isinstance(v, dict):
            for k, val in v.items():
                self.string(k)
                self.walk(val)
        elif isinstance(v, list):
            for val in v:
                self.walk(val)

    def file(self, name, data):
        self.string(name)
        if name.endswith(".gz"):
            data = gzip.decompress(data)
            name = name[:-3]
        if name.endswith(".json"):
            obj = json.loads(data)
            if "/part-" in name or name.endswith("/spreads.json"):
                # Only provider offsets and cents may be numeric in price records.
                spread = name.endswith("/spreads.json")
                for group, rows in [(None, obj)] if spread else obj.items():
                    if not spread:
                        if not BILLING.fullmatch(group):
                            raise ValueError("Out-of-scope billing code")
                        self.string(group)
                    for row in rows:
                        if spread:
                            self.string(row[0])
                        pid, net, kind, role, mode, amounts = row[-6:]
                        if (
                            len(row) != 6 + int(spread)
                            or type(pid) is not int
                            or not 0 <= pid < 10000
                            or not amounts
                            or any(type(x) is not int or x < 20 for x in amounts)
                        ):
                            raise ValueError("Bad price row")
                        self.string(net)
                        self.string(kind)
                        self.string(role)
                        self.string(mode)
            else:
                if name == "index.json":
                    for code, group in obj["codes"].items():
                        if (
                            not BILLING.fullmatch(code)
                            or code not in obj["groups"][group]["codes"]
                        ):
                            raise ValueError("Out-of-scope code in index")
                    for key, group in obj["groups"].items():
                        if any(obj["codes"].get(c) != key for c in group["codes"]):
                            raise ValueError("Inconsistent group")
                self.walk(obj)
        elif name.endswith((".py", ".html", ".md", ".txt")):
            self.string(data.decode())
        else:
            raise ValueError("Unexpected file", name)
