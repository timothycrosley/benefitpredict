"""Built-in plain-English catalog of 86+ everyday healthcare services for King County ACA plans."""

from __future__ import annotations

from benefitpredict.models import ProcedureItem

DOCTOR_VISITS: list[ProcedureItem] = [
    ProcedureItem(
        code="99395",
        code_type="CPT",
        name="Annual Physical Exam (Ages 18–39)",
        category="Preventive Care",
        typical_annual_qty=1,
        replacement_schedule="Once per year ($0 in-network ACA preventive)",
    ),
    ProcedureItem(
        code="99396",
        code_type="CPT",
        name="Annual Physical Exam (Ages 40–64)",
        category="Preventive Care",
        typical_annual_qty=1,
        replacement_schedule="Once per year ($0 in-network ACA preventive)",
    ),
    ProcedureItem(
        code="99213",
        code_type="CPT",
        name="Standard Primary Care / Follow-Up Visit (20–29 min)",
        category="Doctor Visits",
        typical_annual_qty=2,
        replacement_schedule="Routine sick visit or medication follow-up",
    ),
    ProcedureItem(
        code="99214",
        code_type="CPT",
        name="Complex Doctor or Specialist Follow-Up (30–39 min)",
        category="Doctor Visits",
        typical_annual_qty=1,
        replacement_schedule="Specialist check-in or multi-issue visit",
    ),
    ProcedureItem(
        code="99215",
        code_type="CPT",
        name="Extended Specialist Consultation (40–54 min)",
        category="Doctor Visits",
        typical_annual_qty=1,
        replacement_schedule="In-depth specialist appointment",
    ),
    ProcedureItem(
        code="99203",
        code_type="CPT",
        name="New Patient Doctor Visit (30–44 min)",
        category="Doctor Visits",
        typical_annual_qty=1,
        replacement_schedule="First appointment with a new primary care doctor",
    ),
    ProcedureItem(
        code="99204",
        code_type="CPT",
        name="New Patient Specialist Visit (45–59 min)",
        category="Doctor Visits",
        typical_annual_qty=1,
        replacement_schedule="First appointment with a new specialist",
    ),
    ProcedureItem(
        code="99205",
        code_type="CPT",
        name="Comprehensive New Specialist Evaluation (60+ min)",
        category="Doctor Visits",
        typical_annual_qty=1,
        replacement_schedule="Complex new specialist intake",
    ),
    ProcedureItem(
        code="S9083",
        code_type="HCPCS",
        name="Walk-In Urgent Care Clinic Visit (Flat Rate)",
        category="Urgent Care",
        typical_annual_qty=1,
        replacement_schedule="Same-day urgent care (sprain, infection, stitches)",
    ),
    ProcedureItem(
        code="99283",
        code_type="CPT",
        name="Emergency Room Visit — Minor Issue (Level 3)",
        category="Emergency Room",
        typical_annual_qty=1,
        replacement_schedule="ER doctor fee (hospital facility fee billed separately)",
    ),
    ProcedureItem(
        code="99284",
        code_type="CPT",
        name="Emergency Room Visit — Moderate Urgency (Level 4)",
        category="Emergency Room",
        typical_annual_qty=1,
        replacement_schedule="ER doctor fee for broken bone, chest pain, or severe illness",
    ),
    ProcedureItem(
        code="99285",
        code_type="CPT",
        name="Emergency Room Visit — High Severity (Level 5)",
        category="Emergency Room",
        typical_annual_qty=1,
        replacement_schedule="ER doctor fee for major emergency",
    ),
]

MENTAL_HEALTH: list[ProcedureItem] = [
    ProcedureItem(
        code="90791",
        code_type="CPT",
        name="First Therapy Intake & Evaluation",
        category="Mental Health",
        typical_annual_qty=1,
        replacement_schedule="Initial appointment with a therapist or counselor",
    ),
    ProcedureItem(
        code="90792",
        code_type="CPT",
        name="Psychiatrist Initial Evaluation (With Medication Review)",
        category="Mental Health",
        typical_annual_qty=1,
        replacement_schedule="First appointment with a psychiatrist",
    ),
    ProcedureItem(
        code="90832",
        code_type="CPT",
        name="30-Minute Individual Therapy Session",
        category="Mental Health",
        typical_annual_qty=12,
        replacement_schedule="Short check-in counseling session",
    ),
    ProcedureItem(
        code="90834",
        code_type="CPT",
        name="45-Minute Individual Therapy Session",
        category="Mental Health",
        typical_annual_qty=24,
        replacement_schedule="Standard weekly or biweekly therapy",
    ),
    ProcedureItem(
        code="90837",
        code_type="CPT",
        name="60-Minute Extended Therapy Session",
        category="Mental Health",
        typical_annual_qty=12,
        replacement_schedule="Full-hour counseling session",
    ),
    ProcedureItem(
        code="90847",
        code_type="CPT",
        name="Couples or Family Therapy Session",
        category="Mental Health",
        typical_annual_qty=6,
        replacement_schedule="Family or relationship therapy",
    ),
]

COMMON_LABS: list[ProcedureItem] = [
    ProcedureItem(
        code="85025",
        code_type="CPT",
        name="Complete Blood Count (CBC) Blood Test",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="Routine annual blood panel",
    ),
    ProcedureItem(
        code="80053",
        code_type="CPT",
        name="Comprehensive Metabolic Panel (Kidney, Liver, Electrolytes)",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="Routine annual blood panel",
    ),
    ProcedureItem(
        code="80061",
        code_type="CPT",
        name="Cholesterol & Lipid Panel",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="Annual heart-health blood test",
    ),
    ProcedureItem(
        code="83036",
        code_type="CPT",
        name="Diabetes Blood Sugar Test (Hemoglobin A1c)",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="Annual or semi-annual blood sugar screen",
    ),
    ProcedureItem(
        code="84443",
        code_type="CPT",
        name="Thyroid Hormone Test (TSH)",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="Routine thyroid screening",
    ),
    ProcedureItem(
        code="82306",
        code_type="CPT",
        name="Vitamin D Blood Test",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="Common in Seattle winters",
    ),
    ProcedureItem(
        code="82607",
        code_type="CPT",
        name="Vitamin B12 Blood Test",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="Fatigue or nutrition workup",
    ),
    ProcedureItem(
        code="82728",
        code_type="CPT",
        name="Iron Storage Blood Test (Ferritin)",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="Anemia or energy workup",
    ),
    ProcedureItem(
        code="81001",
        code_type="CPT",
        name="Urinalysis (UTI / Kidney Lab Test)",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="Standard urine screening",
    ),
    ProcedureItem(
        code="87880",
        code_type="CPT",
        name="Rapid Strep Throat Swab Test",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="In-office sore throat test",
    ),
    ProcedureItem(
        code="87804",
        code_type="CPT",
        name="Rapid Flu Swab Test",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="In-office seasonal flu test",
    ),
    ProcedureItem(
        code="87491",
        code_type="CPT",
        name="Chlamydia STI Lab Test",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="Routine sexual health screening",
    ),
    ProcedureItem(
        code="87591",
        code_type="CPT",
        name="Gonorrhea STI Lab Test",
        category="Bloodwork & Labs",
        typical_annual_qty=1,
        replacement_schedule="Routine sexual health screening",
    ),
]

IMAGING_SCANS: list[ProcedureItem] = [
    ProcedureItem(
        code="71046",
        code_type="CPT",
        name="Chest X-Ray (2 Views)",
        category="X-Rays & Scans",
        typical_annual_qty=1,
        replacement_schedule="Cough, pneumonia, or chest check",
    ),
    ProcedureItem(
        code="73630",
        code_type="CPT",
        name="Foot or Ankle X-Ray",
        category="X-Rays & Scans",
        typical_annual_qty=1,
        replacement_schedule="Sprain or fracture check",
    ),
    ProcedureItem(
        code="73130",
        code_type="CPT",
        name="Hand or Wrist X-Ray",
        category="X-Rays & Scans",
        typical_annual_qty=1,
        replacement_schedule="Fall or sports injury check",
    ),
    ProcedureItem(
        code="76700",
        code_type="CPT",
        name="Abdominal Ultrasound (Complete)",
        category="X-Rays & Scans",
        typical_annual_qty=1,
        replacement_schedule="Liver, gallbladder, or stomach scan",
    ),
    ProcedureItem(
        code="76856",
        code_type="CPT",
        name="Pelvic Ultrasound (Non-Obstetric)",
        category="X-Rays & Scans",
        typical_annual_qty=1,
        replacement_schedule="Routine pelvic imaging",
    ),
    ProcedureItem(
        code="77067",
        code_type="CPT",
        name="Screening Mammogram (Both Breasts)",
        category="Preventive Care",
        typical_annual_qty=1,
        replacement_schedule="Annual screening ($0 in-network ACA preventive)",
    ),
    ProcedureItem(
        code="70551",
        code_type="CPT",
        name="Brain MRI (Without Contrast)",
        category="X-Rays & Scans",
        typical_annual_qty=1,
        replacement_schedule="Migraine or neurological imaging",
    ),
    ProcedureItem(
        code="73721",
        code_type="CPT",
        name="Knee or Leg Joint MRI (Without Contrast)",
        category="X-Rays & Scans",
        typical_annual_qty=1,
        replacement_schedule="ACL, meniscus, or running injury scan",
    ),
    ProcedureItem(
        code="72148",
        code_type="CPT",
        name="Lower Back / Lumbar Spine MRI",
        category="X-Rays & Scans",
        typical_annual_qty=1,
        replacement_schedule="Sciatica or disc pain scan",
    ),
    ProcedureItem(
        code="74177",
        code_type="CPT",
        name="Abdomen & Pelvis CT Scan (With Contrast)",
        category="X-Rays & Scans",
        typical_annual_qty=1,
        replacement_schedule="Detailed diagnostic CT scan",
    ),
    ProcedureItem(
        code="70450",
        code_type="CPT",
        name="Head / Brain CT Scan (Without Contrast)",
        category="X-Rays & Scans",
        typical_annual_qty=1,
        replacement_schedule="Concussion or headache scan",
    ),
]

PHYSICAL_THERAPY: list[ProcedureItem] = [
    ProcedureItem(
        code="97161",
        code_type="CPT",
        name="Physical Therapy Initial Evaluation (Standard)",
        category="PT & Rehab",
        typical_annual_qty=1,
        replacement_schedule="First PT visit for a single injury",
    ),
    ProcedureItem(
        code="97162",
        code_type="CPT",
        name="Physical Therapy Initial Evaluation (Moderate)",
        category="PT & Rehab",
        typical_annual_qty=1,
        replacement_schedule="First PT visit for multi-area rehab",
    ),
    ProcedureItem(
        code="97110",
        code_type="CPT",
        name="Physical Therapy Exercises (15-Min Unit)",
        category="PT & Rehab",
        typical_annual_qty=12,
        replacement_schedule="Typically 2–3 units billed per PT session",
    ),
    ProcedureItem(
        code="97140",
        code_type="CPT",
        name="Manual Physical Therapy / Hands-On Mobilization (15 min)",
        category="PT & Rehab",
        typical_annual_qty=6,
        replacement_schedule="Typically 1 unit billed per PT session",
    ),
    ProcedureItem(
        code="97530",
        code_type="CPT",
        name="Functional Rehab & Mobility Training (15-Min Unit)",
        category="PT & Rehab",
        typical_annual_qty=6,
        replacement_schedule="Movement and balance exercises",
    ),
    ProcedureItem(
        code="97112",
        code_type="CPT",
        name="Neuromuscular Re-Education / Balance Therapy (15 min)",
        category="PT & Rehab",
        typical_annual_qty=4,
        replacement_schedule="Posture and coordination rehab",
    ),
    ProcedureItem(
        code="98940",
        code_type="CPT",
        name="Chiropractic Spinal Adjustment (1–2 Regions)",
        category="Chiropractic",
        typical_annual_qty=6,
        replacement_schedule="Standard chiropractor visit",
    ),
    ProcedureItem(
        code="98941",
        code_type="CPT",
        name="Chiropractic Spinal Adjustment (3–4 Regions)",
        category="Chiropractic",
        typical_annual_qty=6,
        replacement_schedule="Full-spine chiropractor adjustment",
    ),
    ProcedureItem(
        code="97810",
        code_type="CPT",
        name="Acupuncture Session (Initial 15 min)",
        category="Acupuncture",
        typical_annual_qty=6,
        replacement_schedule="Covered on WA ACA plans (usually up to 12 visits/yr)",
    ),
]

WOMENS_HEALTH: list[ProcedureItem] = [
    ProcedureItem(
        code="88175",
        code_type="CPT",
        name="Pap Smear Cervical Screening Lab",
        category="Women's Health",
        typical_annual_qty=1,
        replacement_schedule="Every 3–5 years ($0 in-network ACA preventive)",
    ),
    ProcedureItem(
        code="76830",
        code_type="CPT",
        name="Gynecologic Transvaginal Ultrasound",
        category="Women's Health",
        typical_annual_qty=1,
        replacement_schedule="Diagnostic OB-GYN imaging",
    ),
    ProcedureItem(
        code="58300",
        code_type="CPT",
        name="IUD Birth Control Insertion",
        category="Women's Health",
        typical_annual_qty=1,
        replacement_schedule="Covered at $0 in-network under ACA contraceptive rule",
    ),
    ProcedureItem(
        code="11981",
        code_type="CPT",
        name="Arm Birth Control Implant Insertion (e.g., Nexplanon)",
        category="Women's Health",
        typical_annual_qty=1,
        replacement_schedule="Covered at $0 in-network under ACA contraceptive rule",
    ),
    ProcedureItem(
        code="76801",
        code_type="CPT",
        name="First-Trimester Pregnancy Ultrasound",
        category="Prenatal & Maternity",
        typical_annual_qty=1,
        replacement_schedule="Early pregnancy dating scan",
    ),
    ProcedureItem(
        code="76805",
        code_type="CPT",
        name="20-Week Pregnancy Anatomy Ultrasound",
        category="Prenatal & Maternity",
        typical_annual_qty=1,
        replacement_schedule="Standard second-trimester scan",
    ),
    ProcedureItem(
        code="59400",
        code_type="CPT",
        name="Routine Vaginal Delivery + Prenatal & Postpartum Care (OB Fee)",
        category="Prenatal & Maternity",
        typical_annual_qty=1,
        replacement_schedule="Global OB doctor fee (hospital stay billed separately)",
    ),
    ProcedureItem(
        code="59510",
        code_type="CPT",
        name="Cesarean (C-Section) Delivery + Prenatal Care (OB Fee)",
        category="Prenatal & Maternity",
        typical_annual_qty=1,
        replacement_schedule="Global OB doctor fee (hospital stay billed separately)",
    ),
]

DERMATOLOGY_ALLERGY: list[ProcedureItem] = [
    ProcedureItem(
        code="11102",
        code_type="CPT",
        name="Skin Biopsy (Tangential / Mole Check)",
        category="Dermatology",
        typical_annual_qty=1,
        replacement_schedule="In-office sample of a suspicious spot",
    ),
    ProcedureItem(
        code="17000",
        code_type="CPT",
        name="Liquid Nitrogen Skin Freeze (Cryotherapy)",
        category="Dermatology",
        typical_annual_qty=1,
        replacement_schedule="Removal of precancerous spot or wart",
    ),
    ProcedureItem(
        code="11402",
        code_type="CPT",
        name="Benign Mole or Cyst Removal (1.1–2.0 cm)",
        category="Dermatology",
        typical_annual_qty=1,
        replacement_schedule="Minor in-office excision",
    ),
    ProcedureItem(
        code="95004",
        code_type="CPT",
        name="Allergy Skin Prick Test (Per Allergen)",
        category="Allergy & Asthma",
        typical_annual_qty=10,
        replacement_schedule="Environmental or food allergy panel (often 10–30 pricks)",
    ),
    ProcedureItem(
        code="95115",
        code_type="CPT",
        name="Allergy Shot Injection (Single Injection)",
        category="Allergy & Asthma",
        typical_annual_qty=12,
        replacement_schedule="Ongoing immunotherapy shots",
    ),
    ProcedureItem(
        code="95044",
        code_type="CPT",
        name="Skin Patch Allergy Test (Eczema / Contact Dermatitis)",
        category="Allergy & Asthma",
        typical_annual_qty=1,
        replacement_schedule="Dermatology patch testing",
    ),
]

COMMON_PROCEDURES: list[ProcedureItem] = [
    ProcedureItem(
        code="45378",
        code_type="CPT",
        name="Screening Colonoscopy (Preventive)",
        category="Preventive Care",
        typical_annual_qty=1,
        replacement_schedule="Recommended starting age 45 ($0 ACA preventive)",
    ),
    ProcedureItem(
        code="45380",
        code_type="CPT",
        name="Diagnostic Colonoscopy With Biopsy",
        category="Procedures",
        typical_annual_qty=1,
        replacement_schedule="Physician fee (facility & anesthesia billed separately)",
    ),
    ProcedureItem(
        code="43239",
        code_type="CPT",
        name="Upper GI Endoscopy With Biopsy (Acid Reflux / Ulcer)",
        category="Procedures",
        typical_annual_qty=1,
        replacement_schedule="Physician fee (facility & anesthesia billed separately)",
    ),
    ProcedureItem(
        code="93000",
        code_type="CPT",
        name="Heart EKG / ECG Tracing",
        category="Heart & Diagnostics",
        typical_annual_qty=1,
        replacement_schedule="In-office heart rhythm test",
    ),
    ProcedureItem(
        code="93306",
        code_type="CPT",
        name="Echocardiogram (Heart Ultrasound)",
        category="Heart & Diagnostics",
        typical_annual_qty=1,
        replacement_schedule="Detailed ultrasound of heart valves & function",
    ),
    ProcedureItem(
        code="20610",
        code_type="CPT",
        name="Major Joint / Cortisone Injection (Knee, Shoulder, Hip)",
        category="Procedures",
        typical_annual_qty=1,
        replacement_schedule="In-office pain-relief injection",
    ),
    ProcedureItem(
        code="12001",
        code_type="CPT",
        name="Stitches for Minor Cut / Laceration (Up to 2.5 cm)",
        category="Procedures",
        typical_annual_qty=1,
        replacement_schedule="Urgent care or ER wound repair",
    ),
    ProcedureItem(
        code="69210",
        code_type="CPT",
        name="Impacted Earwax Removal (In-Office)",
        category="Procedures",
        typical_annual_qty=1,
        replacement_schedule="Quick clinic procedure",
    ),
    ProcedureItem(
        code="90471",
        code_type="CPT",
        name="Routine Vaccine Administration (Flu, COVID, Tdap)",
        category="Preventive Care",
        typical_annual_qty=1,
        replacement_schedule="Covered at $0 in-network under ACA preventive",
    ),
    ProcedureItem(
        code="95806",
        code_type="CPT",
        name="At-Home Sleep Apnea Study",
        category="Sleep Diagnostics",
        typical_annual_qty=1,
        replacement_schedule="Home sleep test for snoring / apnea diagnosis",
    ),
    ProcedureItem(
        code="95810",
        code_type="CPT",
        name="Overnight In-Lab Sleep Study (Polysomnography)",
        category="Sleep Diagnostics",
        typical_annual_qty=1,
        replacement_schedule="Full overnight sleep clinic study",
    ),
]

CPAP_SUPPLIES: list[ProcedureItem] = [
    ProcedureItem(
        code="A7030",
        code_type="HCPCS",
        name="CPAP Full Face Mask",
        category="CPAP Supplies",
        typical_annual_qty=4,
        replacement_schedule="1 every 3 months",
        preferred_modifier="NU",
    ),
    ProcedureItem(
        code="A7031",
        code_type="HCPCS",
        name="CPAP Full Face Mask Replacement Cushion",
        category="CPAP Supplies",
        typical_annual_qty=12,
        replacement_schedule="1 per month",
        preferred_modifier="NU",
    ),
    ProcedureItem(
        code="A7034",
        code_type="HCPCS",
        name="CPAP Nasal Mask Frame (e.g., ResMed P30i)",
        category="CPAP Supplies",
        typical_annual_qty=4,
        replacement_schedule="1 every 3 months",
        preferred_modifier="NU",
    ),
    ProcedureItem(
        code="A7032",
        code_type="HCPCS",
        name="CPAP Nasal Mask Replacement Cushion",
        category="CPAP Supplies",
        typical_annual_qty=24,
        replacement_schedule="2 per month",
        preferred_modifier="NU",
    ),
    ProcedureItem(
        code="A7033",
        code_type="HCPCS",
        name="CPAP Nasal Pillows Cushion (e.g., ResMed P30i)",
        category="CPAP Supplies",
        typical_annual_qty=24,
        replacement_schedule="2 per month",
        preferred_modifier="NU",
    ),
    ProcedureItem(
        code="A7035",
        code_type="HCPCS",
        name="CPAP Headgear Strap",
        category="CPAP Supplies",
        typical_annual_qty=2,
        replacement_schedule="1 every 6 months",
        preferred_modifier="NU",
    ),
    ProcedureItem(
        code="A7036",
        code_type="HCPCS",
        name="CPAP Chinstrap",
        category="CPAP Supplies",
        typical_annual_qty=2,
        replacement_schedule="1 every 6 months",
        preferred_modifier="NU",
    ),
    ProcedureItem(
        code="A4604",
        code_type="HCPCS",
        name="CPAP Heated Tubing (e.g., ClimateLineAir)",
        category="CPAP Supplies",
        typical_annual_qty=4,
        replacement_schedule="1 every 3 months",
        preferred_modifier="NU",
    ),
    ProcedureItem(
        code="A7037",
        code_type="HCPCS",
        name="CPAP Standard Non-Heated Tubing (e.g., SlimLine)",
        category="CPAP Supplies",
        typical_annual_qty=4,
        replacement_schedule="1 every 3 months",
        preferred_modifier="NU",
    ),
    ProcedureItem(
        code="A7038",
        code_type="HCPCS",
        name="CPAP Disposable Fine Filter",
        category="CPAP Supplies",
        typical_annual_qty=24,
        replacement_schedule="2 per month",
        preferred_modifier="NU",
    ),
    ProcedureItem(
        code="A7039",
        code_type="HCPCS",
        name="CPAP Reusable Foam Filter",
        category="CPAP Supplies",
        typical_annual_qty=2,
        replacement_schedule="1 every 6 months",
        preferred_modifier="NU",
    ),
    ProcedureItem(
        code="A7046",
        code_type="HCPCS",
        name="CPAP Humidifier Water Chamber",
        category="CPAP Supplies",
        typical_annual_qty=2,
        replacement_schedule="1 every 6 months",
        preferred_modifier="NU",
    ),
    ProcedureItem(
        code="E0601",
        code_type="HCPCS",
        name="CPAP Machine (Monthly Rental)",
        category="CPAP Supplies",
        typical_annual_qty=1,
        replacement_schedule="Monthly rent-to-own (10–13 months)",
        preferred_modifier="RR",
    ),
    ProcedureItem(
        code="E0562",
        code_type="HCPCS",
        name="CPAP Heated Humidifier Unit",
        category="CPAP Supplies",
        typical_annual_qty=1,
        replacement_schedule="One-time purchase",
        preferred_modifier="NU",
    ),
]

BUNDLES: dict[str, tuple[str, list[ProcedureItem]]] = {
    "visits": ("Doctor, Virtual, Urgent Care & ER Visits", DOCTOR_VISITS),
    "therapy": ("Mental Health, Therapy & Psychiatry", MENTAL_HEALTH),
    "labs": ("Bloodwork, Swabs & Everyday Lab Tests", COMMON_LABS),
    "imaging": ("X-Rays, Ultrasounds, Mammograms, MRIs & CTs", IMAGING_SCANS),
    "pt": ("Physical Therapy, Chiropractic & Acupuncture", PHYSICAL_THERAPY),
    "womens": ("Women's Health, OB-GYN & Prenatal Care", WOMENS_HEALTH),
    "derm": ("Dermatology & Allergy Care", DERMATOLOGY_ALLERGY),
    "procedures": ("Common Procedures, Heart Tests & Preventive", COMMON_PROCEDURES),
    "cpap": ("CPAP & Sleep Apnea Supplies", CPAP_SUPPLIES),
}

ITEMS_BY_CODE: dict[str, ProcedureItem] = {
    item.code.upper(): item
    for _, items in BUNDLES.values()
    for item in items
}


def resolve_items(bundle: str | None = None, codes: list[str] | None = None) -> list[ProcedureItem]:
    """Resolve a bundle name (or 'all') and/or explicit billing codes into ProcedureItem objects."""
    result: list[ProcedureItem] = []
    seen: set[str] = set()

    if bundle:
        key = bundle.lower().strip()
        if key == "all":
            for _, items in BUNDLES.values():
                for item in items:
                    if item.code not in seen:
                        result.append(item)
                        seen.add(item.code)
        elif key in BUNDLES:
            for item in BUNDLES[key][1]:
                if item.code not in seen:
                    result.append(item)
                    seen.add(item.code)
        else:
            available = ", ".join(sorted(BUNDLES.keys()))
            raise ValueError(f"Unknown bundle '{bundle}'. Available bundles: {available}, all")

    if codes:
        for raw_code in codes:
            code = raw_code.upper().strip()
            if code in seen:
                continue
            if code in ITEMS_BY_CODE:
                result.append(ITEMS_BY_CODE[code])
            else:
                code_type = "HCPCS" if code and code[0].isalpha() else "CPT"
                result.append(
                    ProcedureItem(
                        code=code,
                        code_type=code_type,
                        name=f"Code {code}",
                        category="Custom",
                        typical_annual_qty=1,
                    )
                )
            seen.add(code)

    return result
