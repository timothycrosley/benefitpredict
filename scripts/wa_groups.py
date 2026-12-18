"""Private crosswalk inputs. No insurer wording flows into group names."""

from collections import defaultdict

from scripts.wa_lookup import web

# Private anchors. Bundle components are priced by unit.
ANCHORS = {
    c: s.name
    for s in web.SERVICES
    if s.listed and len(s.codes) == 1
    for c, q in s.codes
    if q == 1
}
ANCHORS.update(
    {
        "73721": "Knee or other lower-limb joint MRI without contrast",
        "73221": "Shoulder or other upper-limb joint MRI without contrast",
        "99212": "Short return office visit",
        "99214": "Extended return office visit",
        "99215": "Complex return office visit",
        "99205": "Complex first office visit",
        "80048": "Basic blood chemistry panel",
        "97110": "Guided exercise block",
        "97140": "Hands-on rehabilitation block",
        "95004": "Allergy testing per site",
        "87491": "Chlamydia lab check",
        "87591": "Gonorrhea lab check",
        "97810": "Initial acupuncture block",
        "97811": "Extra acupuncture block",
    }
)
FAMILIES = {
    "anesthesia": "Anesthesia care",
    "skin": "Skin procedure",
    "surgery": "Surgical care",
    "ortho": "Bone and joint care",
    "ent": "Ear, nose and throat care",
    "lung": "Breathing and lung care",
    "gi": "Digestive care",
    "urology": "Urinary and reproductive care",
    "obgyn": "Gynecology and maternity care",
    "neuro": "Brain and nerve care",
    "eye": "Eye care",
    "ultrasound": "Ultrasound visit",
    "mammo": "Breast imaging",
    "radiation": "Radiation treatment",
    "imaging": "Diagnostic imaging",
    "lab": "Laboratory work",
    "injection": "Immunization or injection",
    "mental": "Behavioral care",
    "facility": "Facility care",
    "speech": "Speech care",
    "hearing": "Hearing care",
    "echo": "Heart imaging",
    "cardio": "Heart and vascular care",
    "allergy": "Allergy care",
    "sleep": "Sleep evaluation",
    "infusion": "Infusion and treatment",
    "ot": "Occupational rehab",
    "pt": "Physical rehab",
    "nutrition": "Dietary care",
    "acupuncture": "Acupuncture care",
    "chiro": "Chiropractic care",
    "primary": "Office care",
}
SUB = {
    20: "General musculoskeletal care",
    21: "Head and jaw surgery",
    22: "Spine care",
    23: "Shoulder and upper arm care",
    24: "Elbow and forearm care",
    25: "Wrist and hand care",
    26: "Hand and finger care",
    27: "Hip and thigh care",
    28: "Leg and foot care",
    29: "Casting and joint scopes",
    33: "Heart procedures",
    35: "Blood vessel repair",
    45: "Lower digestive care",
    70: "Head and neck imaging",
    71: "Chest imaging",
    72: "Spine and pelvic imaging",
    73: "Limb imaging",
    78: "Nuclear imaging",
    80: "Blood and chemistry testing",
    81: "Molecular testing",
    82: "Chemistry testing",
    83: "Chemistry testing",
    84: "Chemistry testing",
    85: "Blood cell and clotting tests",
    86: "Immune testing",
    87: "Microbiology tests",
    88: "Tissue and cell testing",
}


def letters(n):
    out = ""
    while True:
        n, i = divmod(n, 26)
        out = chr(97 + i) + out
        if not n:
            return out
        n -= 1


def classify(db):
    db.execute("""create table eligible as select distinct * exclude(sys) from incoming where
 (sys='MS-DRG' and regexp_full_match(code,'[0-9]{3}')) or
 (sys in ('CPT','HCPCS') and regexp_full_match(code,'[0-9]{5}|[0-9]{4}U|[A-CE-KLV][0-9]{4}'))""")
    rows = db.execute(
        "select code, min(who),median(cents) from eligible group by code order by code"
    ).fetchall()
    groups = {}
    members = defaultdict(list)
    for code, who, price in rows:
        if len(code) == 3 or code[0].isalpha():
            key = code if len(code) == 5 else "MS-DRG-" + code
            label = (
                "Inpatient hospital stay"
                if len(code) == 3
                else ANCHORS.get(
                    code,
                    {
                        "A": "Medical supplies or transport",
                        "B": "Feeding supplies",
                        "C": "Hospital outpatient care",
                        "E": "Home medical equipment",
                        "J": "Medication administered by a provider",
                        "K": "Medical equipment and supplies",
                        "L": "Braces and artificial limbs",
                        "V": "Vision or hearing care",
                    }.get(code[0], "Medical supplies and services"),
                )
            )
            groups[key] = {"name": label, "count": 1}
            members[key] = [code]
            continue
        if code in ANCHORS:
            family = ("anchor", code, ANCHORS[code])
        else:
            label = (
                "Advanced lab testing"
                if code.endswith("U")
                else SUB.get(int(code[:2]), FAMILIES.get(who, who.title() + " care"))
            )
            family = (who, code[:4], label, code[-1].isalpha())
        members[family].append((price, code))
    variants = defaultdict(int)
    pairs = []
    for family in sorted(f for f in members if isinstance(f, tuple)):
        label = family[2]
        floor = 0
        for price, code in sorted(members[family]):
            if price * 10 > floor * 13:
                floor = price
                key = "group-" + letters(len(groups))
                variants[label] += 1
                suffix = (
                    ""
                    if family[0] == "anchor"
                    else " · " + letters(variants[label] - 1).upper()
                )
                groups[key] = {"name": label + suffix, "count": 0}
            groups[key]["count"] += 1
            pairs.append((code, key))
    pairs.extend((members[k][0], k) for k in groups if k in members)
    db.execute(
        "create table mapping as select unnest(?::varchar[]) code,unnest(?::varchar[]) service",
        list(zip(*pairs)),
    )
    return groups, pairs


# Independently phrased alternatives for labels shared with disclosure text.
ANCHORS.update(
    {
        "71046": "Two-view chest radiography",
        "A7030": "CPAP mask covering nose and mouth",
        "K0001": "Monthly hire of a basic wheelchair",
        "E1390": "Monthly hire of home oxygen equipment",
        "85025": "CBC with cell breakdown",
        "74177": "Abdomen and pelvis CT with contrast",
        "70450": "Head CT without contrast",
        "45380": "Colon exam with tissue sampling",
        "88175": "Cervical screening slide review",
        "82607": "B12 level check",
        "82306": "D vitamin level check",
    }
)
