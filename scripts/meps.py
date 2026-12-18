"""Build editable visit counts from AHRQ 2023 condition-linked office events.

Fixed widths from AHRQ's Stata import files for HC-249, HC-248I and HC-248G.
Only weighted aggregate counts and sample sizes leave this process.
"""
import io
import json
import zipfile
from collections import defaultdict
from pathlib import Path

import httpx

from benefitpredict.regions.wa import wa_data_root

OUT = wa_data_root() / "king/data/meps.json"
BASE = "https://meps.ahrq.gov/data_files/pufs/{0}/{0}dat.zip"
# One type of office visit per example. General, family and internal medicine
# approximate primary care. Specialty examples count only the named specialty.
COHORTS = {
    "I10": ("High blood pressure", "pcp", {6, 8, 14}),
    "E11": ("Type 2 diabetes", "pcp", {6, 8, 14}),
    "E78": ("Cholesterol and lipid disorders", "pcp", {6, 8, 14}),
    "K21": ("Acid reflux", "pcp", {6, 8, 14}),
    "M54": ("Back pain", "pcp", {6, 8, 14}),
    "J45": ("Asthma", "pcp", {6, 8, 14}),
    "I25": ("Chronic ischemic heart disease · cardiology", "specialist", {3}),
    "M17": ("Knee osteoarthritis · orthopedics", "specialist", {20}),
    "E03": ("Hypothyroidism", "pcp", {6, 8, 14}),
    "F41": ("Anxiety disorders", "pcp", {6, 8, 14}),
}


def records(name):
    data = httpx.get(BASE.format(name), timeout=90, follow_redirects=True).raise_for_status().content
    with zipfile.ZipFile(io.BytesIO(data)) as z, z.open(z.namelist()[0]) as f:
        yield from f


def percentile(values, fraction):
    threshold = sum(weight for count, weight in values) * fraction
    cumulative = 0
    for count, weight in sorted(values):
        cumulative += weight
        if cumulative >= threshold:
            return count
    raise ValueError("Empty cohort")


def aggregate(conditions, links, visits, minimum=100):
    qualifying, weights = {}, {}
    for row in conditions:
        code = row[54:62].decode().strip()
        weight = float(row[92:105])
        if code in COHORTS and weight > 0:
            person = row[10:20]
            qualifying[person, row[22:35]] = code
            weights[person] = weight
    events = defaultdict(set)
    for row in links:
        if row[68:69] == b"1" and (code := qualifying.get((row[:10], row[10:23]))):
            events[row[:10], row[23:39]].add(code)
    people = defaultdict(lambda: defaultdict(set))
    for row in visits:
        person, event = row[10:20], row[20:36]
        if int(row[61:63]) == 1:
            for code in events.get((person, event), ()):
                if int(row[63:65]) in COHORTS[code][2]:
                    people[code][person].add(event)
    result = []
    for code, (label, service, _) in COHORTS.items():
        values = [(len(ids), weights[person]) for person, ids in people[code].items()]
        if len(values) >= minimum:
            result.append(dict(code=code, label=label, service=service, n=len(values),
                               median=percentile(values, 0.5), p75=percentile(values, 0.75)))
    return {"year": 2023, "cohorts": result}


if __name__ == "__main__":
    result = aggregate(records("h249"), records("h248i"), records("h248g"))
    if len(result["cohorts"]) < 5:
        raise ValueError("Unexpected coverage of linked office visits. Check the AHRQ formats.")
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
