"""Resolve the CO-OP's combined brand feed against its 2027 member guide."""

import hashlib
import re
from collections import Counter, defaultdict
from functools import lru_cache

import pdfplumber

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

PDF = "https://cbg.adaptiverx.com/web/pdf?key=8F02B26A288102C27BAC82D14C006C6FC54D480F80409B6817F88D122B935F2A"
DIGEST = "3316e4427d2881d32f410d263155f33cc4dec29fe5a5dd005ff28909bf10ed07"
TIERS = ("PREFERRED-GENERIC", "PREFERRED-BRAND", "NON-PREFERRED-BRAND", "SPECIALTY")


def products(name):
    yield name.upper()
    # Expand only explicit tablet/capsule doses. Retain salts, dosage
    # forms and release types, including enteric-coated pantoprazole.
    base, _, options = name.partition(" (")
    for option in options.removesuffix(")").split(", ") if options else [name]:
        m = re.fullmatch(
            r"(.+?) (ec tab|tab|cap) ([\d.]+ (?:mg|mcg))",
            base + " " + option if options else option,
        )
        if m:
            form = {"ec tab": "TAB DR", "tab": "TAB", "cap": "CAP"}[m[2]]
            yield f"{m[1]} {m[3]} {form}".upper()


@lru_cache(maxsize=1)
def guide(cache):
    path = fetch(cache / "coop.pdf", PDF)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review CO-OP member guide changes")
    entries = defaultdict(set)
    counts = Counter()
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[2:172]:
            table = page.extract_table(
                {
                    "vertical_strategy": "explicit",
                    "explicit_vertical_lines": [50, 357.2, 408.4, 562],
                }
            )
            for name, tier, notes in table:
                if tier not in ("1", "2", "3", "4"):
                    continue
                counts[tier] += 1
                for key in products(" ".join(name.split())):
                    entries[key].add(
                        (
                            TIERS[int(tier) - 1],
                            " ".join(notes.split()),
                            page.page_number,
                        )
                    )
            page.close()
    if counts != {"1": 1804, "2": 483, "3": 208, "4": 380}:
        raise ValueError(counts)
    return dict(entries)


def reconcile(index, name, tier, flags):
    full = name.split(" [")[0]
    matches = index.get(full)
    # A bare ingredient in the guide applies to the exact single-ingredient
    # tablet name. Do not extend this to injections or modified releases.
    if not matches and (m := re.fullmatch(r"([A-Z ]+) [\d.]+ (?:MG|MCG) TAB", full)):
        matches = index.get(m[1])
    if not matches or len(matches) != 1:
        if tier == "NON-PREFERRED-BRAND":
            return (
                "Check brand tier",
                flags,
                "Confirm preferred or non-preferred pricing in the member guide",
            )
        return tier, flags, ""
    ((actual, notes, page),) = matches
    for i, token in enumerate(("PA", "ST", "QL")):
        if re.search(r"\b" + token + r"\b", notes):
            flags = flags[:i] + "1" + flags[i + 1 :]
    if "VAL Value Preventive List" in notes:
        actual = "Value preventive · $0"
    elif "PRE Preventative" in notes:
        actual = "Check preventive eligibility"
    note = (
        notes.replace("VAL Value Preventive List", "")
        .replace("PRE Preventative", "")
        .strip()
    )
    return actual, flags, (note + " · " if note else "") + f"PDF page {page}"
