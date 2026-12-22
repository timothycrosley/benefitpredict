"""What people actually buy: plain-English services, each a realistic bundle of billing codes.

A "physical therapy visit" is three timed units, an allergy panel is ~40 pricks, a CPAP resupply is
several parts. Pricing the bundle (not a lone code) is what makes a predicted EOB look like a real one.

``benefit`` is the row of the plan's Summary of Benefits that decides cost sharing.
``who`` is the set of provider specialties that can plausibly perform the service. Insurer files list
rates for providers who never offer the service, so price lists must be filtered by specialty.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# NUCC taxonomy prefixes -------------------------------------------------------------------------
WHO: dict[str, tuple[str, ...]] = {
    "primary": ("207Q0", "207R00000X", "208D0", "208000000X", "363LF", "363LP2300X", "363LA2200X", "363A0", "261QP2300X", "261QF04", "175F"),
    "specialist": ("207K", "207N", "207RA", "207RC", "207RE", "207RG", "207RH", "207RI", "207RN", "207RP", "207RR", "207RS", "207T", "207V", "207W", "207X", "207Y", "2084N", "2086", "2088", "208C", "208G", "208VP"),
    "urgent": ("261QU",),
    "er": ("207P", "282N", "261QE0002X"),
    "mental": ("101Y", "103T", "1041", "106H", "2084P08", "363LP0808X", "261QM08", "251S"),
    "psychiatry": ("2084P08", "363LP0808X"),
    "lab": ("291U", "282N"),
    # Diagnostic radiology only: plain "2085" would also match radiation oncology.
    "imaging": ("2085R0202X", "2085B0100X", "2085N0700X", "2085U0001X", "261QR02", "261QM1200X", "282N"),
    "mammo": ("2085R0202X", "2085B0100X", "261QR02", "282N"),
    "ultrasound": ("2085R0202X", "2085U0001X", "261QR02", "282N", "207V"),
    "echo": ("207RC", "282N"),
    "pt": ("2251", "261QP2000X", "261QR04"),
    "chiro": ("111N",),
    "acupuncture": ("1711",),
    "obgyn": ("207V", "363LX0001X", "367A", "176B"),
    "derm": ("207N",),
    "skin": ("207N", "207Q0"),
    "allergy": ("207K",),
    "gi": ("207RG0100X",),
    "cardio": ("207RC", "207Q0", "207R00000X"),
    "ortho": ("207X", "207QS0010X", "2081", "207RR0500X"),
    "sleep": ("207RS0012X", "2084S0012X", "207QS1201X", "261QS12", "207RP1001X"),
    "dme": ("332B", "335E", "3336H", "3336M", "332BX"),
    "cpap": ("332B", "261QS12", "207RS0012X"),
    "brace": ("332B", "335E", "207X"),
}


@dataclass(frozen=True)
class Service:
    id: str
    name: str
    group: str
    benefit: str
    who: str
    codes: tuple[tuple[str, int], ...]
    words: str = ""
    """Extra search words people use for this."""
    note: str = ""
    preventive: bool = False
    modifier: str = ""
    """DME: NU = purchase, RR = monthly rental."""
    facility: str = ""
    """Key into FACILITY_FEES when a hospital/surgery center bills separately."""
    pos: tuple[str, ...] = ("11",)
    per: str = "visit"
    listed: bool = field(default=True)
    """False when a clinic price list would be misleading (virtual care, emergencies)."""
    visit: str = ""
    """Service id of the office visit this procedure is done during. It's billed first, at the visit's
    copay, and the procedure on top under ``benefit``."""
    alt: str = ""
    """Another common setting's visit (urgent care instead of primary care, or the reverse)."""


def _s(id: str, name: str, group: str, benefit: str, who: str, codes: str, **kw) -> Service:
    pairs = tuple((c.split("*")[0], int(c.split("*")[1]) if "*" in c else 1) for c in codes.split())
    return Service(id, name, group, benefit, who, pairs, **kw)


GROUPS: dict[str, str] = {
    "doctor": "Doctor visits",
    "mental": "Mental health",
    "rx": "Prescriptions",
    "lab": "Lab tests",
    "imaging": "Imaging",
    "rehab": "PT, chiro & acupuncture",
    "dme": "Medical equipment",
    "women": "Pregnancy & women's health",
    "skin": "Skin & allergy",
    "procedure": "Procedures",
}

_SCOPE_POS = ("24", "22", "19")
_DME = {"modifier": "NU", "pos": ("12", "11"), "per": "item"}
_RENT = {"modifier": "RR", "pos": ("12", "11"), "per": "month"}

SERVICES: list[Service] = [
    # Doctor visits
    _s("physical", "Annual physical", "doctor", "preventive", "primary", "99395", words="checkup wellness yearly exam preventive pcp", preventive=True),
    _s("pcp", "Primary care visit", "doctor", "pcp", "primary", "99213", words="doctor sick visit pcp family medicine follow up appointment"),
    _s("pcp_new", "Primary care visit, new patient", "doctor", "pcp", "primary", "99203", words="first visit establish care new doctor pcp"),
    _s("virtual", "Virtual visit (plan's telehealth)", "doctor", "virtual", "primary", "99213", words="telehealth video online doctor phone", listed=False, note="Uses your plan's own virtual-care service. A video visit with your regular doctor usually costs the same as an office visit."),
    _s("specialist_new", "Specialist visit, new patient", "doctor", "specialist", "specialist", "99204", words="cardiologist dermatologist orthopedist neurologist first visit consult"),
    _s("specialist", "Specialist follow-up", "doctor", "specialist", "specialist", "99214", words="cardiologist dermatologist orthopedist neurologist return visit"),
    _s("urgent", "Urgent care visit", "doctor", "urgent", "primary", "99203", words="walk in clinic sprain infection same day", pos=("20", "11"), listed=False, note="Tests, X-rays, or stitches done during the visit are billed on top."),
    _s("er", "Emergency room visit", "doctor", "er", "er", "99284", words="er emergency hospital chest pain broken bone", pos=("23",), facility="er", listed=False, note="In a real emergency, go to the nearest ER. By law, you owe only your in-network share at any ER."),
    # Mental health
    _s("therapy", "Therapy session (45 min)", "mental", "mental", "mental", "90834", words="counseling therapist psychologist anxiety depression counselor"),
    _s("therapy60", "Therapy session (60 min)", "mental", "mental", "mental", "90837", words="counseling therapist psychologist anxiety depression counselor"),
    _s("therapy_new", "Therapy intake", "mental", "mental", "mental", "90791", words="first therapist visit evaluation counseling"),
    _s("couples", "Couples or family therapy", "mental", "mental", "mental", "90847", words="marriage counseling family", note="Covered when one person has a diagnosis. Relationship counseling alone often isn't."),
    _s("psych_new", "Psychiatry intake", "mental", "mental", "psychiatry", "90792", words="psychiatrist adhd medication evaluation"),
    _s("psych", "Psychiatry medication check", "mental", "mental", "psychiatry", "99214", words="psychiatrist adhd med refill follow up"),
    # Labs
    _s("panel", "Routine blood panel (CBC, metabolic, cholesterol)", "lab", "lab", "lab", "85025 80053 80061", words="bloodwork blood test annual labs lipid cbc cmp", per="test", pos=("81", "11")),
    _s("cbc", "Complete blood count (CBC)", "lab", "lab", "lab", "85025", words="bloodwork anemia", per="test", pos=("81", "11")),
    _s("cmp", "Metabolic panel (CMP)", "lab", "lab", "lab", "80053", words="bloodwork kidney liver", per="test", pos=("81", "11")),
    _s("lipid", "Cholesterol panel", "lab", "lab", "lab", "80061", words="bloodwork lipid heart", per="test", pos=("81", "11")),
    _s("a1c", "Diabetes test (A1c)", "lab", "lab", "lab", "83036", words="blood sugar glucose hemoglobin", per="test", pos=("81", "11")),
    _s("tsh", "Thyroid test (TSH)", "lab", "lab", "lab", "84443", words="thyroid bloodwork fatigue", per="test", pos=("81", "11")),
    _s("vitd", "Vitamin D test", "lab", "lab", "lab", "82306", words="bloodwork deficiency", per="test", pos=("81", "11")),
    _s("b12", "Vitamin B12 test", "lab", "lab", "lab", "82607", words="bloodwork deficiency fatigue", per="test", pos=("81", "11")),
    _s("ferritin", "Iron test (ferritin)", "lab", "lab", "lab", "82728", words="bloodwork anemia", per="test", pos=("81", "11")),
    _s("urine", "Urine test", "lab", "lab", "lab", "81001", words="urinalysis uti bladder infection", per="test", pos=("81", "11")),
    _s("sti", "Chlamydia & gonorrhea test", "lab", "lab", "lab", "87491 87591", words="std sti screening sexual health", per="test", pos=("81", "11"), note="Often $0 as preventive screening. Ask for it to be coded that way."),
    # Imaging
    _s("xray_chest", "Chest X-ray", "imaging", "xray", "imaging", "71046", words="xray lungs cough", per="scan"),
    _s("xray_foot", "Foot X-ray", "imaging", "xray", "imaging", "73630", words="xray ankle toe fracture", per="scan"),
    _s("xray_hand", "Hand X-ray", "imaging", "xray", "imaging", "73130", words="xray wrist finger fracture", per="scan"),
    _s("xray_back", "Lower back X-ray", "imaging", "xray", "imaging", "72100", words="xray spine lumbar", per="scan"),
    _s("us_abd", "Abdominal ultrasound", "imaging", "xray", "imaging", "76700", words="sonogram liver gallbladder", per="scan"),
    _s("us_pelvis", "Pelvic ultrasound", "imaging", "xray", "ultrasound", "76856", words="sonogram ovary uterus", per="scan"),
    _s("mammo", "Screening mammogram", "imaging", "preventive", "mammo", "77067", words="breast cancer screening", preventive=True, per="scan"),
    _s("mammo_dx", "Diagnostic mammogram", "imaging", "xray", "mammo", "77066", words="breast lump follow up callback", per="scan"),
    _s("mri_knee", "Knee MRI", "imaging", "imaging", "imaging", "73721", words="mri acl meniscus leg ankle hip", per="scan"),
    _s("mri_shoulder", "Shoulder MRI", "imaging", "imaging", "imaging", "73221", words="mri rotator cuff elbow wrist", per="scan"),
    _s("mri_back", "Lower back MRI", "imaging", "imaging", "imaging", "72148", words="mri spine lumbar sciatica disc", per="scan"),
    _s("mri_brain", "Brain MRI", "imaging", "imaging", "imaging", "70551", words="mri head migraine", per="scan"),
    _s("ct_abd", "CT scan, abdomen & pelvis", "imaging", "imaging", "imaging", "74177", words="cat scan stomach", per="scan"),
    _s("ct_head", "CT scan, head", "imaging", "imaging", "imaging", "70450", words="cat scan concussion", per="scan"),
    _s("echo", "Heart ultrasound (echo)", "imaging", "xray", "echo", "93306", words="echocardiogram cardiology", per="scan"),
    # Rehab
    _s("pt", "Physical therapy visit", "rehab", "pt", "pt", "97110*2 97140", words="pt rehab injury exercise", note="Priced as a typical 45-minute visit: two exercise units and one hands-on unit. Most plans cap rehab at 25 visits a year."),
    _s("pt_new", "Physical therapy evaluation", "rehab", "pt", "pt", "97161", words="pt rehab first visit injury"),
    _s("chiro", "Chiropractor visit", "rehab", "chiro", "chiro", "98941", words="back adjustment spine", note="Most plans cap chiropractic at 10 visits a year."),
    _s("acupuncture", "Acupuncture visit", "rehab", "acupuncture", "acupuncture", "97810 97811", words="needles"),
    # DME
    _s("cpap_kit", "CPAP resupply, 3 months (nasal pillows)", "dme", "dme", "cpap", "A7034 A7033*6 A4604 A7038*6", words="sleep apnea mask supplies resmed p30i refill", **{**_DME, "per": "order"}),
    _s("cpap_machine", "CPAP machine, monthly rental", "dme", "dme", "cpap", "E0601", words="sleep apnea resmed airsense", note="Plans usually rent a CPAP for 10–13 months, then you own it.", **_RENT),
    _s("bipap", "BiPAP machine, monthly rental", "dme", "dme", "cpap", "E0470", words="sleep apnea bilevel", **_RENT),
    _s("cpap_fullface", "CPAP full face mask", "dme", "dme", "cpap", "A7030", words="sleep apnea", **_DME),
    _s("cpap_ffcushion", "CPAP full face cushion", "dme", "dme", "cpap", "A7031", words="sleep apnea seal", **_DME),
    _s("cpap_nasal", "CPAP nasal mask frame", "dme", "dme", "cpap", "A7034", words="sleep apnea resmed p30i n20", **_DME),
    _s("cpap_cushion", "CPAP nasal cushion", "dme", "dme", "cpap", "A7032", words="sleep apnea seal", **_DME),
    _s("cpap_pillows", "CPAP nasal pillows (pair)", "dme", "dme", "cpap", "A7033", words="sleep apnea resmed p30i p10 cushion", **_DME),
    _s("cpap_headgear", "CPAP headgear", "dme", "dme", "cpap", "A7035", words="sleep apnea strap", **_DME),
    _s("cpap_hose", "CPAP heated tubing", "dme", "dme", "cpap", "A4604", words="sleep apnea hose climateline", **_DME),
    _s("cpap_hose_std", "CPAP standard tubing", "dme", "dme", "cpap", "A7037", words="sleep apnea hose slimline", **_DME),
    _s("cpap_filter", "CPAP disposable filter", "dme", "dme", "cpap", "A7038", words="sleep apnea", **_DME),
    _s("cpap_chamber", "CPAP water chamber", "dme", "dme", "cpap", "A7046", words="sleep apnea humidifier tank tub", **_DME),
    _s("cgm", "Glucose monitor (CGM) supplies, 1 month", "dme", "dme", "dme", "A4239", words="dexcom libre sensor diabetes continuous", note="Many plans cover Dexcom and Libre at the pharmacy instead, often for less.", **{**_DME, "per": "month", "modifier": ""}),
    _s("walker", "Folding walker with wheels", "dme", "dme", "dme", "E0143", words="mobility", **_DME),
    _s("crutches", "Crutches (pair)", "dme", "dme", "dme", "E0114", words="mobility injury", **_DME),
    _s("wheelchair", "Standard wheelchair, monthly rental", "dme", "dme", "dme", "K0001", words="mobility manual", **_RENT),
    _s("boot", "Walking boot", "dme", "dme", "brace", "L4361", words="fracture cam ankle foot brace", **_DME),
    _s("knee_brace", "Knee brace", "dme", "dme", "brace", "L1833", words="orthosis injury", **_DME),
    _s("wrist_brace", "Wrist splint", "dme", "dme", "brace", "L3908", words="carpal tunnel orthosis brace", **_DME),
    _s("nebulizer", "Nebulizer", "dme", "dme", "dme", "E0570", words="asthma breathing compressor", **_DME),
    _s("oxygen", "Home oxygen concentrator, monthly rental", "dme", "dme", "dme", "E1390", words="breathing copd o2", **_RENT),
    _s("breast_pump", "Breast pump", "dme", "preventive", "dme", "E0603", words="breastfeeding nursing electric", preventive=True, **_DME),
    # Women's health
    _s("birth", "Vaginal birth, with prenatal care", "women", "maternity", "obgyn", "59400", words="pregnancy delivery labor baby maternity", facility="birth", pos=("21", "11"), per="birth", note="The newborn's own hospital bill is separate and counts toward the baby's deductible."),
    _s("csection", "C-section, with prenatal care", "women", "maternity", "obgyn", "59510", words="pregnancy delivery cesarean baby maternity", facility="csection", pos=("21", "11"), per="birth", note="The newborn's own hospital bill is separate and counts toward the baby's deductible."),
    _s("us_early", "Pregnancy ultrasound, first trimester", "women", "xray", "ultrasound", "76801", words="prenatal baby sonogram", per="scan"),
    _s("us_20wk", "Pregnancy ultrasound, 20 weeks", "women", "xray", "ultrasound", "76805", words="prenatal baby anatomy sonogram", per="scan"),
    _s("iud", "IUD insertion", "women", "preventive", "obgyn", "58300", words="birth control mirena contraception", preventive=True),
    _s("implant", "Birth control implant insertion", "women", "preventive", "obgyn", "11981", words="nexplanon arm contraception", preventive=True),
    _s("pap", "Pap smear lab test", "women", "preventive", "lab", "88175", words="cervical cancer screening", preventive=True, per="test", pos=("81", "11")),
    # Skin & allergy
    _s("biopsy", "Skin biopsy", "skin", "surgery", "skin", "11102", words="mole cancer dermatologist", note="The lab that reads the sample bills separately.", visit="specialist"),
    _s("freeze", "Premalignant skin spot freeze", "skin", "surgery", "skin", "17000", words="cryotherapy liquid nitrogen actinic keratosis dermatologist", visit="specialist"),
    _s("mole", "Mole or cyst removal", "skin", "surgery", "skin", "11402", words="excision dermatologist", visit="specialist"),
    _s("allergy_test", "Allergy skin test (40 pricks)", "skin", "allergy", "allergy", "95004*40", words="pollen dust food environmental", per="test"),
    _s("allergy_shot", "Allergy shot", "skin", "allergy", "allergy", "95115", words="immunotherapy injection"),
    # Procedures
    _s("colonoscopy", "Screening colonoscopy", "procedure", "preventive", "gi", "45378", words="colon cancer screening gi", preventive=True, pos=_SCOPE_POS, per="procedure"),
    _s("colonoscopy_dx", "Diagnostic colonoscopy with biopsy", "procedure", "surgery", "gi", "45380", words="colon polyp gi symptoms", pos=_SCOPE_POS, facility="colonoscopy", per="procedure"),
    _s("endoscopy", "Upper endoscopy with biopsy", "procedure", "surgery", "gi", "43239", words="egd reflux ulcer stomach gi", pos=_SCOPE_POS, facility="endoscopy", per="procedure"),
    # Estimate a single encounter using both professional rates. The facility
    # proxy is the diagnostic colonoscopy fee, not a negotiated package price.
    _s("combined_scopes", "Colonoscopy and upper endoscopy (same day)", "procedure", "surgery", "gi",
       "45380 43239", pos=_SCOPE_POS, facility="colonoscopy", per="visit",
       words="combined diagnostic with biopsy biopsies egd gi double bidirectional dual scopes same session together plus lower gastro gastroscopy",
       note="Assumes two diagnostic scopes with biopsies during one visit. We add both doctor rates without a discount and use one colonoscopy facility fee. Anesthesia and pathology are extra if billed separately."),
    _s("ekg", "EKG", "procedure", "xray", "cardio", "93000", words="ecg heart rhythm", per="test"),
    _s("injection", "Cortisone injection (knee or shoulder)", "procedure", "surgery", "ortho", "20610", words="steroid joint shot", visit="specialist"),
    _s("stitches", "Stitches for a small cut", "procedure", "surgery", "primary", "12001", words="sutures laceration wound", pos=("20", "11"), visit="urgent", alt="pcp"),
    _s("earwax", "Earwax removal", "procedure", "surgery", "primary", "69210", words="ear cleaning", visit="pcp", alt="urgent"),
    _s("sleep_home", "Home sleep study", "procedure", "xray", "sleep", "95806", words="sleep apnea test snoring", per="test"),
    _s("sleep_lab", "Overnight sleep study", "procedure", "xray", "sleep", "95810", words="sleep apnea test polysomnography", per="test"),
]

BY_ID = {s.id: s for s in SERVICES}

# Hospital/surgery-center fee that arrives on top of the doctor's fee: (billing code, plain label).
FACILITY_CODES: dict[str, tuple[str, str]] = {
    "er": ("99284", "Emergency department fee"),
    "birth": ("807", "Hospital stay for delivery"),
    "csection": ("788", "Hospital stay for C-section"),
    "colonoscopy": ("45380", "Surgery center or hospital fee"),
    "endoscopy": ("43239", "Surgery center or hospital fee"),
}


def all_codes() -> list[str]:
    codes = {c for s in SERVICES for c, _ in s.codes} | {c for c, _ in FACILITY_CODES.values()}
    return sorted(codes)
