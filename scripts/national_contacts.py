"""Attach public practice contacts to unambiguous organization listings."""

import re
from collections import defaultdict

import duckdb


def organization(row):
    if row[1] != "2" or row[39] or not row[4]:
        return None
    name = row[4].strip()
    alias = row[11].strip() if row[12] == "3" else ""
    street = " ".join(" ".join(row[28:30]).split())
    phone = re.sub(r"\D", "", row[34])
    if len(phone) == 11 and phone.startswith("1"):
        phone = phone[1:]
    if not re.fullmatch(r"[2-9]\d{2}[2-9]\d{6}", phone) or len(set(phone)) < 3:
        phone = ""
    if not re.search(r"\d", row[28]) or re.search(
        r"^P\.? ?O\.? BOX|TELEHEALTH|TELEMEDICINE|VIRTUAL ONLY|PRIVATE ADDRESS",
        street,
        re.IGNORECASE,
    ):
        street = ""
    return row[0], name, alias, street, phone


def key(name):
    return re.sub("[^A-Z0-9]", "", (name or "").upper())


def contacts(cache, folder, counties):
    """Resolve contacts only within this carrier's schedule and county set."""
    candidates = defaultdict(set)
    rows = duckdb.execute(
        """
        SELECT DISTINCT county,business_name,city,postal,legal,alias,street,phone
        FROM read_parquet(?) providers JOIN read_parquet(?) registry USING(npi)
        JOIN read_parquet(?) org USING(npi)
        WHERE county in (select unnest(?)) and length(business_name)>2
    """,
        [
            str(folder / "providers.parquet"),
            str(cache / "npi.parquet"),
            str(cache / "organizations.parquet"),
            list(counties),
        ],
    ).fetchall()
    for county, name, city, z, legal, alias, street, phone in rows:
        match = key(name)
        value = (street, phone) if match and match in (key(legal), key(alias)) else None
        candidates[county, name, city, z].add(value)
    # Different registered offices, conflicting numbers and missing details
    # all make the contact ambiguous, even if one row looks plausible.
    resolved = {}
    for site, values in candidates.items():
        if len(values) == 1:
            (value,) = values
            if value and all(value):
                resolved[site] = value
    return resolved


def attach(groups, county, lookup, codes):
    visible = set()
    for specialty, indices in groups["related"].items():
        for i in indices:
            schedule = groups["schedules"][groups["rows"][i][3]]
            if any(
                codes[c][2 if len(codes[c]) > 2 else 0] == specialty for c in schedule
            ):
                visible.add(i)
    result = {}
    for i in sorted(visible):
        name, city, z, _ = groups["rows"][i]
        contact = lookup.get((county, name, city, z))
        if contact and not re.search(r"\bdo not use\b", name, re.IGNORECASE):
            result[str(i)] = list(contact)
    groups.pop("contacts", None)
    if result:
        groups["contacts"] = result
