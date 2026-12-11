"""Static JSON shard exporter for hosting the full-featured Seattle ACA Cost Explorer on GitHub Pages."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import statistics
from pathlib import Path

from costcare.cache import RateCache
from costcare.catalog import BUNDLES, ITEMS_BY_CODE
from costcare.models import NegotiatedRateRecord
from costcare.plans import KNOWN_WA_PLANS, PlanCostSharing, select_best_rate

# Reference Seattle cash / self-pay benchmarks for all 9 everyday King County bundles
RETAIL_BENCHMARKS: dict[str, dict[str, float | str]] = {
    # Doctor, Urgent Care & ER Visits
    "99395": {"price": 250.00, "source": "Self-pay physical ($0 ACA in-network)"},
    "99396": {"price": 275.00, "source": "Self-pay physical ($0 ACA in-network)"},
    "99213": {"price": 175.00, "source": "Typical Seattle self-pay PCP visit"},
    "99214": {"price": 250.00, "source": "Typical Seattle self-pay complex visit"},
    "99215": {"price": 350.00, "source": "Typical Seattle self-pay extended specialist visit"},
    "99203": {"price": 225.00, "source": "Typical Seattle new patient cash visit"},
    "99204": {"price": 325.00, "source": "Typical Seattle new specialist cash visit"},
    "99205": {"price": 425.00, "source": "Typical Seattle comprehensive specialist intake"},
    "S9083": {"price": 220.00, "source": "Typical Seattle walk-in urgent care self-pay"},
    "99283": {"price": 650.00, "source": "Typical ER physician fee self-pay (excl. hospital facility)"},
    "99284": {"price": 1100.00, "source": "Typical ER physician fee self-pay (excl. hospital facility)"},
    "99285": {"price": 1650.00, "source": "Typical ER physician fee self-pay (excl. hospital facility)"},
    # Mental Health / Therapy
    "90791": {"price": 225.00, "source": "Typical Seattle private-pay therapy intake"},
    "90792": {"price": 375.00, "source": "Typical Seattle private-pay psychiatry intake"},
    "90832": {"price": 120.00, "source": "Typical Seattle private-pay 30-min therapy"},
    "90834": {"price": 165.00, "source": "Typical Seattle private-pay 45-min therapy"},
    "90837": {"price": 200.00, "source": "Typical Seattle private-pay 60-min therapy"},
    "90847": {"price": 210.00, "source": "Typical Seattle private-pay couples/family therapy"},
    # Labs (Own Your Labs / Ulta Lab Tests cash pricing)
    "85025": {"price": 10.00, "source": "Cash lab marketplace (Own Your Labs / Ulta)"},
    "80053": {"price": 12.00, "source": "Cash lab marketplace (Own Your Labs / Ulta)"},
    "80061": {"price": 12.00, "source": "Cash lab marketplace (Own Your Labs / Ulta)"},
    "83036": {"price": 15.00, "source": "Cash lab marketplace (Own Your Labs / Ulta)"},
    "84443": {"price": 18.00, "source": "Cash lab marketplace (Own Your Labs / Ulta)"},
    "82306": {"price": 38.00, "source": "Cash lab marketplace (Own Your Labs / Ulta)"},
    "82607": {"price": 22.00, "source": "Cash lab marketplace (Own Your Labs / Ulta)"},
    "82728": {"price": 24.00, "source": "Cash lab marketplace (Own Your Labs / Ulta)"},
    "81001": {"price": 15.00, "source": "Cash lab marketplace (Own Your Labs / Ulta)"},
    "87880": {"price": 35.00, "source": "Retail clinic rapid strep self-pay"},
    "87804": {"price": 45.00, "source": "Retail clinic rapid flu self-pay"},
    "87491": {"price": 45.00, "source": "Cash lab STI test (Ulta / QuestDirect)"},
    "87591": {"price": 45.00, "source": "Cash lab STI test (Ulta / QuestDirect)"},
    # Imaging (Seattle freestanding imaging cash rates)
    "71046": {"price": 85.00, "source": "Freestanding Seattle X-ray cash estimate"},
    "73630": {"price": 90.00, "source": "Freestanding Seattle foot/ankle X-ray cash"},
    "73130": {"price": 90.00, "source": "Freestanding Seattle hand/wrist X-ray cash"},
    "76700": {"price": 250.00, "source": "Freestanding Seattle ultrasound cash estimate"},
    "76856": {"price": 260.00, "source": "Freestanding Seattle pelvic ultrasound cash"},
    "77067": {"price": 240.00, "source": "Self-pay mammogram ($0 ACA in-network)"},
    "70551": {"price": 475.00, "source": "Freestanding Seattle MRI cash estimate"},
    "73721": {"price": 450.00, "source": "Freestanding Seattle MRI cash estimate"},
    "72148": {"price": 450.00, "source": "Freestanding Seattle MRI cash estimate"},
    "74177": {"price": 525.00, "source": "Freestanding Seattle CT cash estimate"},
    "70450": {"price": 350.00, "source": "Freestanding Seattle head CT cash estimate"},
    # Physical Therapy, Chiropractic & Acupuncture
    "97161": {"price": 180.00, "source": "Typical Seattle cash PT eval"},
    "97162": {"price": 200.00, "source": "Typical Seattle cash PT eval"},
    "97110": {"price": 45.00, "source": "Typical Seattle cash PT per 15-min unit"},
    "97140": {"price": 45.00, "source": "Typical Seattle cash PT per 15-min unit"},
    "97530": {"price": 45.00, "source": "Typical Seattle cash PT per 15-min unit"},
    "97112": {"price": 45.00, "source": "Typical Seattle cash PT per 15-min unit"},
    "98940": {"price": 75.00, "source": "Typical Seattle cash chiropractic visit"},
    "98941": {"price": 90.00, "source": "Typical Seattle cash chiropractic visit"},
    "97810": {"price": 110.00, "source": "Typical Seattle cash acupuncture session"},
    # Women's Health, OB-GYN & Prenatal
    "88175": {"price": 65.00, "source": "Self-pay Pap lab ($0 ACA in-network)"},
    "76830": {"price": 275.00, "source": "Freestanding Seattle OB-GYN ultrasound cash"},
    "58300": {"price": 320.00, "source": "Self-pay IUD insertion ($0 ACA in-network)"},
    "11981": {"price": 280.00, "source": "Self-pay implant insertion ($0 ACA in-network)"},
    "76801": {"price": 280.00, "source": "Freestanding Seattle prenatal ultrasound cash"},
    "76805": {"price": 320.00, "source": "Freestanding Seattle anatomy ultrasound cash"},
    "59400": {"price": 4200.00, "source": "Typical global OB cash fee (excl. hospital)"},
    "59510": {"price": 4800.00, "source": "Typical global OB C-section cash fee (excl. hospital)"},
    # Dermatology & Allergy
    "11102": {"price": 210.00, "source": "Typical Seattle self-pay skin biopsy"},
    "17000": {"price": 150.00, "source": "Typical Seattle self-pay cryotherapy freeze"},
    "11402": {"price": 350.00, "source": "Typical Seattle self-pay mole/cyst excision"},
    "95004": {"price": 15.00, "source": "Typical self-pay per allergy skin prick"},
    "95115": {"price": 35.00, "source": "Typical self-pay allergy shot visit"},
    "95044": {"price": 25.00, "source": "Typical self-pay per dermatology patch test"},
    # Common Procedures & Preventive
    "45378": {"price": 950.00, "source": "Self-pay colonoscopy doc fee ($0 ACA screening)"},
    "45380": {"price": 1100.00, "source": "Self-pay colonoscopy w/ biopsy (doc fee)"},
    "43239": {"price": 850.00, "source": "Self-pay upper GI endoscopy (doc fee)"},
    "93000": {"price": 75.00, "source": "Typical Seattle self-pay office EKG"},
    "93306": {"price": 550.00, "source": "Freestanding Seattle echocardiogram cash"},
    "20610": {"price": 195.00, "source": "Typical Seattle self-pay joint injection"},
    "12001": {"price": 260.00, "source": "Typical Seattle urgent care stitches self-pay"},
    "69210": {"price": 120.00, "source": "Typical Seattle clinic earwax removal"},
    "90471": {"price": 35.00, "source": "Pharmacy vaccine admin ($0 ACA in-network)"},
    "95806": {"price": 189.00, "source": "Cash home sleep study (Lofta / SleepDoctor)"},
    "95810": {"price": 1500.00, "source": "Typical Seattle self-pay in-lab sleep study"},
    # CPAP Supplies
    "A7030": {"price": 135.00, "source": "CPAP.com / Lofta typical full-face kit"},
    "A7031": {"price": 45.00, "source": "CPAP.com / Lofta typical cushion"},
    "A7034": {"price": 85.00, "source": "Estimated frame share of $115 P30i kit"},
    "A7032": {"price": 34.00, "source": "CPAP.com / Lofta (ResMed MAP)"},
    "A7033": {"price": 34.00, "source": "CPAP.com / Lofta (ResMed AirFit P30i MAP)"},
    "A7035": {"price": 28.00, "source": "CPAP.com / Lofta headgear"},
    "A7036": {"price": 22.00, "source": "CPAP.com typical chinstrap"},
    "A4604": {"price": 46.00, "source": "CPAP.com (ResMed ClimateLineAir)"},
    "A7037": {"price": 15.00, "source": "CPAP.com (ResMed SlimLine)"},
    "A7038": {"price": 1.00, "source": "Online bulk pack (~$0.25–$1.50/ea)"},
    "A7039": {"price": 8.00, "source": "Online retail foam filter"},
    "A7046": {"price": 39.00, "source": "CPAP.com (ResMed AirSense water chamber)"},
    "E0601": {"price": 65.00, "source": "Amortized 13-mo eq. of ~$850 cash machine"},
    "E0562": {"price": 150.00, "source": "Typical standalone humidifier retail"},
}

ACA_PREVENTIVE_CODES = {"99395", "99396", "77067", "88175", "58300", "11981", "45378", "90471"}
OFFICE_VISIT_CODES = {"99213", "99214", "99215", "99203", "99204", "99205", "S9083"}

# Plain-English search synonyms so King County shoppers never need to know CPT/HCPCS codes
SERVICE_KEYWORDS: dict[str, str] = {
    "99395": "checkup wellness physical yearly preventive exam pcp",
    "99396": "checkup wellness physical yearly preventive exam pcp over 40",
    "99213": "doctor appointment sick visit primary care pcp clinic follow up",
    "99214": "specialist doctor sleep doctor dermatologist cardiologist complex visit",
    "99215": "long specialist visit second opinion complex consult",
    "99203": "new doctor first visit establish primary care",
    "99204": "new specialist pulmonologist dermatologist obgyn first visit",
    "99205": "complex new specialist evaluation",
    "S9083": "urgent care walk in clinic sprain infection same day",
    "99283": "emergency room er hospital minor injury",
    "99284": "emergency room er hospital broken bone chest pain",
    "99285": "emergency room er hospital severe major",
    "90791": "therapist counselor mental health intake anxiety depression",
    "90792": "psychiatrist medication mental health adhd depression anxiety",
    "90832": "therapy counseling short session mental health",
    "90834": "therapy counselor psychologist mental health weekly anxiety depression",
    "90837": "long therapy 1 hour counselor psychologist mental health",
    "90847": "couples marriage family therapy counseling",
    "85025": "blood test bloodwork lab panel routine anemia",
    "80053": "blood test bloodwork kidney liver metabolic lab panel",
    "80061": "cholesterol heart blood test lipid panel",
    "83036": "diabetes blood sugar a1c lab test",
    "84443": "thyroid hormone tsh fatigue blood test",
    "82306": "vitamin d deficiency seattle winter blood test",
    "82607": "vitamin b12 energy fatigue blood test",
    "82728": "iron ferritin anemia fatigue blood test",
    "81001": "urine test uti bladder kidney urinalysis",
    "87880": "strep throat swab sore throat test",
    "87804": "flu influenza swab sick test",
    "87491": "std sti sexual health chlamydia screening",
    "87591": "std sti sexual health gonorrhea screening",
    "71046": "chest xray cough pneumonia lungs scan",
    "73630": "foot ankle xray sprain broken fracture",
    "73130": "hand wrist finger xray broken fracture",
    "76700": "stomach belly liver gallbladder ultrasound scan",
    "76856": "pelvic ultrasound obgyn scan",
    "77067": "mammogram breast cancer screening preventive",
    "70551": "brain head mri migraine scan",
    "73721": "knee leg acl meniscus sports injury mri scan",
    "72148": "back spine sciatica disc pain mri scan",
    "74177": "ct scan cat scan abdomen pelvis stomach",
    "70450": "head brain ct scan cat scan concussion",
    "97161": "physical therapy pt rehab injury eval",
    "97162": "physical therapy pt rehab injury eval",
    "97110": "physical therapy pt exercises rehab",
    "97140": "physical therapy pt massage manual therapy",
    "97530": "physical therapy pt mobility rehab",
    "97112": "physical therapy pt balance posture",
    "98940": "chiropractor back neck crack adjustment",
    "98941": "chiropractor full spine back pain adjustment",
    "97810": "acupuncture needles holistic pain relief",
    "88175": "pap smear obgyn cervical screening women",
    "76830": "obgyn gynecologist ultrasound women",
    "58300": "iud birth control contraception mirena paragard",
    "11981": "birth control arm implant nexplanon contraception",
    "76801": "pregnancy baby prenatal first trimester ultrasound",
    "76805": "pregnancy baby 20 week anatomy ultrasound",
    "59400": "pregnancy birth baby delivery maternity obgyn",
    "59510": "c section cesarean birth baby delivery maternity",
    "11102": "dermatologist skin check mole biopsy cancer",
    "17000": "dermatologist freeze wart skin spot liquid nitrogen",
    "11402": "dermatologist mole cyst removal excision",
    "95004": "allergy test pollen dust food skin prick",
    "95115": "allergy shot immunotherapy",
    "95044": "eczema rash dermatitis allergy patch test",
    "45378": "colonoscopy screening preventive cancer gi",
    "45380": "colonoscopy biopsy polyp gi stomach",
    "43239": "endoscopy acid reflux gerd ulcer stomach gi",
    "93000": "ekg ecg heart rhythm cardiology",
    "93306": "heart ultrasound echocardiogram cardiology",
    "20610": "cortisone steroid shot knee shoulder joint injection",
    "12001": "stitches sutures cut wound urgent care",
    "69210": "ear wax cleaning clogged ear",
    "90471": "flu shot vaccine covid immunization",
    "95806": "home sleep study sleep apnea snoring test",
    "95810": "overnight lab sleep study sleep apnea snoring",
    "A7033": "cpap p30i nasal pillow cushion resmed sleep apnea",
    "A7034": "cpap p30i mask frame resmed sleep apnea",
    "A4604": "cpap heated hose tube climatelineair resmed",
    "A7046": "cpap water tank chamber humidifier resmed",
}

# Official 2027 WA King County prescription drug tier cost-sharing rules (per 30-day fill)
# Each tier: {"type": "copay"|"coins", "val": float, "ded_waived": bool}
RX_REGENCE_ESSENTIAL = {
    "1": {"type": "copay", "val": 15.0, "ded_waived": True},
    "2": {"type": "coins", "val": 0.30, "ded_waived": False},
    "3": {"type": "coins", "val": 0.40, "ded_waived": False},
    "4": {"type": "coins", "val": 0.50, "ded_waived": False},
    "insulin_cap": 35.0,
}
RX_REGENCE_GOLD = {
    "1": {"type": "copay", "val": 10.0, "ded_waived": True},
    "2": {"type": "coins", "val": 0.20, "ded_waived": False},
    "3": {"type": "coins", "val": 0.40, "ded_waived": False},
    "4": {"type": "coins", "val": 0.50, "ded_waived": False},
    "insulin_cap": 35.0,
}
RX_CASCADE_BRONZE = {
    "1": {"type": "copay", "val": 32.0, "ded_waived": True},
    "2": {"type": "coins", "val": 0.40, "ded_waived": False},
    "3": {"type": "coins", "val": 0.40, "ded_waived": False},
    "4": {"type": "coins", "val": 0.40, "ded_waived": False},
    "insulin_cap": 35.0,
}
RX_CASCADE_SILVER = {
    "1": {"type": "copay", "val": 25.0, "ded_waived": True},
    "2": {"type": "copay", "val": 75.0, "ded_waived": True},
    "3": {"type": "copay", "val": 250.0, "ded_waived": False},
    "4": {"type": "copay", "val": 250.0, "ded_waived": False},
    "insulin_cap": 35.0,
}
RX_CASCADE_GOLD = {
    "1": {"type": "copay", "val": 10.0, "ded_waived": True},
    "2": {"type": "copay", "val": 60.0, "ded_waived": True},
    "3": {"type": "copay", "val": 100.0, "ded_waived": True},
    "4": {"type": "copay", "val": 100.0, "ded_waived": True},
    "insulin_cap": 35.0,
}
RX_PREMERA_BRONZE = {
    "1": {"type": "coins", "val": 0.40, "ded_waived": False},
    "2": {"type": "coins", "val": 0.40, "ded_waived": False},
    "3": {"type": "coins", "val": 0.40, "ded_waived": False},
    "4": {"type": "coins", "val": 0.40, "ded_waived": False},
    "insulin_cap": 35.0,
}

# Everyday King County prescription medications (30-day fills; negotiated pharmacy price + retail/OTC cash benchmark)
MEDICATION_CATALOG: list[dict] = [
    {
        "code": "RX_FLUTICASONE",
        "rx_code": "Rx Tier 1 · Generic",
        "name": "Fluticasone Nasal Spray — Generic Flonase (30-day)",
        "category": "Allergy & Sinus Rx",
        "typical_annual_qty": 12,
        "replacement_schedule": "Monthly Rx fill — pharmacy 'lesser-of' rule often beats retail OTC",
        "rx_tier": 1,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 8.50,
        "keywords": "flonase fluticasone nasal spray allergy sinus congestion otc prescription",
        "retail_benchmark": {"price": 22.00, "source": "Typical Seattle retail OTC bottle (Walgreens/Target)"},
    },
    {
        "code": "RX_AZELASTINE",
        "rx_code": "Rx Tier 1 · Generic",
        "name": "Azelastine Nasal Spray — Generic Astepro (30-day)",
        "category": "Allergy & Sinus Rx",
        "typical_annual_qty": 12,
        "replacement_schedule": "Monthly Rx fill — frequently half the retail OTC price",
        "rx_tier": 1,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 11.50,
        "keywords": "astepro azelastine nasal spray antihistamine allergy sinus otc prescription",
        "retail_benchmark": {"price": 26.00, "source": "Typical Seattle retail OTC bottle (Astepro)"},
    },
    {
        "code": "RX_LISINOPRIL",
        "rx_code": "Rx Tier 1 · Generic",
        "name": "Lisinopril — Blood Pressure Generic (30-day)",
        "category": "Blood Pressure & Heart",
        "typical_annual_qty": 12,
        "replacement_schedule": "Monthly maintenance fill",
        "rx_tier": 1,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 4.50,
        "keywords": "lisinopril blood pressure hypertension heart ace inhibitor generic",
        "retail_benchmark": {"price": 12.00, "source": "Typical Seattle cash pharmacy / GoodRx"},
    },
    {
        "code": "RX_ATORVASTATIN",
        "rx_code": "Rx Preventive · $0 ACA",
        "name": "Atorvastatin — Cholesterol Statin Generic (30-day)",
        "category": "Blood Pressure & Heart",
        "typical_annual_qty": 12,
        "replacement_schedule": "$0 preventive for eligible adults 40–75 (ACA statin rule)",
        "rx_tier": 1,
        "aca_preventive": True,
        "insulin_cap": False,
        "pbm_rate": 5.50,
        "keywords": "atorvastatin lipitor cholesterol statin heart preventive generic",
        "retail_benchmark": {"price": 14.00, "source": "Typical Seattle cash pharmacy / GoodRx"},
    },
    {
        "code": "RX_METFORMIN",
        "rx_code": "Rx Tier 1 · Generic",
        "name": "Metformin — Blood Sugar / Diabetes Generic (30-day)",
        "category": "Diabetes & Metabolic",
        "typical_annual_qty": 12,
        "replacement_schedule": "Monthly maintenance fill",
        "rx_tier": 1,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 5.00,
        "keywords": "metformin diabetes blood sugar a1c pcos generic",
        "retail_benchmark": {"price": 12.00, "source": "Typical Seattle cash pharmacy / GoodRx"},
    },
    {
        "code": "RX_LEVOTHYROXINE",
        "rx_code": "Rx Tier 1 · Generic",
        "name": "Levothyroxine — Thyroid Hormone Generic (30-day)",
        "category": "Thyroid & Endocrine",
        "typical_annual_qty": 12,
        "replacement_schedule": "Monthly maintenance fill",
        "rx_tier": 1,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 7.00,
        "keywords": "levothyroxine synthroid thyroid hypothyroidism hormone generic",
        "retail_benchmark": {"price": 15.00, "source": "Typical Seattle cash pharmacy / GoodRx"},
    },
    {
        "code": "RX_SSRI",
        "rx_code": "Rx Tier 1 · Generic",
        "name": "Sertraline / Escitalopram — Generic Zoloft or Lexapro (30-day)",
        "category": "Mental Health Rx",
        "typical_annual_qty": 12,
        "replacement_schedule": "Monthly antidepressant / anxiety medication",
        "rx_tier": 1,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 6.50,
        "keywords": "sertraline zoloft escitalopram lexapro ssri anxiety depression antidepressant generic",
        "retail_benchmark": {"price": 16.00, "source": "Typical Seattle cash pharmacy / GoodRx"},
    },
    {
        "code": "RX_OMEPRAZOLE",
        "rx_code": "Rx Tier 1 · Generic",
        "name": "Omeprazole — Generic Prilosec Acid Reflux (30-day)",
        "category": "Digestive Rx",
        "typical_annual_qty": 12,
        "replacement_schedule": "Monthly Rx fill (often cheaper than retail OTC)",
        "rx_tier": 1,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 6.00,
        "keywords": "omeprazole prilosec acid reflux heartburn gerd stomach ppi generic",
        "retail_benchmark": {"price": 19.00, "source": "Typical Seattle retail OTC 28-count"},
    },
    {
        "code": "RX_ALBUTEROL",
        "rx_code": "Rx Tier 1 · Generic",
        "name": "Albuterol HFA Rescue Inhaler — Asthma Generic (1 inhaler)",
        "category": "Allergy & Asthma Rx",
        "typical_annual_qty": 3,
        "replacement_schedule": "Rescue inhaler (typically 2–4 per year)",
        "rx_tier": 1,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 28.00,
        "keywords": "albuterol inhaler asthma breathing wheezing proair ventolin generic",
        "retail_benchmark": {"price": 42.00, "source": "Typical Seattle cash pharmacy / GoodRx"},
    },
    {
        "code": "RX_ADHD_GENERIC",
        "rx_code": "Rx Tier 1 · Generic",
        "name": "Mixed Amphetamine Salts XR — Generic Adderall XR (30-day)",
        "category": "Mental Health Rx",
        "typical_annual_qty": 12,
        "replacement_schedule": "Monthly ADHD prescription fill",
        "rx_tier": 1,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 29.00,
        "keywords": "adderall adhd stimulant amphetamine focus ritalin vyvanse generic",
        "retail_benchmark": {"price": 55.00, "source": "Typical Seattle cash pharmacy / GoodRx"},
    },
    {
        "code": "RX_SUMATRIPTAN",
        "rx_code": "Rx Tier 1 · Generic",
        "name": "Sumatriptan — Generic Imitrex Migraine Relief (9 tablets)",
        "category": "Pain & Migraine Rx",
        "typical_annual_qty": 6,
        "replacement_schedule": "As-needed migraine treatment",
        "rx_tier": 1,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 11.00,
        "keywords": "sumatriptan imitrex migraine headache triptan generic",
        "retail_benchmark": {"price": 24.00, "source": "Typical Seattle cash pharmacy / GoodRx"},
    },
    {
        "code": "RX_BIRTH_CONTROL",
        "rx_code": "Rx Preventive · $0 ACA",
        "name": "Generic Oral Contraceptive / Birth Control Pills (30-day)",
        "category": "Women's Health Rx",
        "typical_annual_qty": 12,
        "replacement_schedule": "Covered at $0 in-network under ACA preventive rule",
        "rx_tier": 1,
        "aca_preventive": True,
        "insulin_cap": False,
        "pbm_rate": 14.00,
        "keywords": "birth control pill oral contraceptive women preventive",
        "retail_benchmark": {"price": 25.00, "source": "Typical cash pharmacy pack"},
    },
    {
        "code": "RX_INSULIN",
        "rx_code": "WA $35 Insulin Cap",
        "name": "Insulin (30-Day Supply — WA State $35 Cap)",
        "category": "Diabetes & Metabolic",
        "typical_annual_qty": 12,
        "replacement_schedule": "Capped at $35/mo (deductible waived) on WA ACA plans",
        "rx_tier": 2,
        "aca_preventive": False,
        "insulin_cap": True,
        "pbm_rate": 195.00,
        "keywords": "insulin diabetes humalog novolog lantus basaglar blood sugar cap",
        "retail_benchmark": {"price": 95.00, "source": "Manufacturer cash savings program / pharmacy cash"},
    },
    {
        "code": "RX_BRAND_PREF",
        "rx_code": "Rx Tier 2 · Pref Brand",
        "name": "Preferred Brand Medication — e.g., Eliquis / Jardiance (30-day)",
        "category": "Brand Medications",
        "typical_annual_qty": 12,
        "replacement_schedule": "Monthly Tier 2 preferred brand fill",
        "rx_tier": 2,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 560.00,
        "keywords": "eliquis jardiance brand name preferred tier 2 blood thinner heart diabetes",
        "retail_benchmark": {"price": 620.00, "source": "Typical Seattle cash pharmacy price"},
    },
    {
        "code": "RX_GLP1",
        "rx_code": "Rx Tier 2/3 · Brand",
        "name": "GLP-1 Brand Medication — e.g., Ozempic / Mounjaro (30-day)",
        "category": "Brand Medications",
        "typical_annual_qty": 12,
        "replacement_schedule": "Requires prior auth / diabetes diagnosis on most WA ACA plans",
        "rx_tier": 3,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 935.00,
        "keywords": "ozempic mounjaro wegovy zepbound glp1 semaglutide tirzepatide diabetes weight",
        "retail_benchmark": {"price": 1020.00, "source": "Typical US cash pharmacy price"},
    },
    {
        "code": "RX_SPECIALTY",
        "rx_code": "Rx Tier 4 · Specialty",
        "name": "Specialty Biologic Medication — e.g., Dupixent / Humira (30-day)",
        "category": "Specialty Rx",
        "typical_annual_qty": 12,
        "replacement_schedule": "Monthly Tier 4 specialty biologic (often hits annual OOP max)",
        "rx_tier": 4,
        "aca_preventive": False,
        "insulin_cap": False,
        "pbm_rate": 3200.00,
        "keywords": "dupixent humira skyrizi enbrel specialty biologic eczema autoimmune tier 4",
        "retail_benchmark": {"price": 3800.00, "source": "Typical US specialty pharmacy cash price"},
    },
]

# Plan-specific upfront office visit copay rules, virtual care copay, Rx tiers, HSA status, 2027 King County status & est. age-40 monthly premium benchmarks
PLAN_UI_EXTRAS: dict[str, dict] = {
    # Regence BlueShield WA (Active 2027 King County)
    "87718WA2150001": {"upfront_visits_count": 4, "upfront_visit_copay": 60.0, "virtual_care_copay": 0.0, "rx_tiers": RX_REGENCE_ESSENTIAL, "hsa_eligible": True, "est_monthly_premium": 445.0, "active_2027_king_county": True},
    "87718WA2170004": {"upfront_visits_count": 4, "upfront_visit_copay": 60.0, "virtual_care_copay": 0.0, "rx_tiers": RX_REGENCE_ESSENTIAL, "hsa_eligible": True, "est_monthly_premium": 430.0, "active_2027_king_county": True},
    "87718WA2150029": {"upfront_visits_count": 999, "upfront_visit_copay": 60.0, "virtual_care_copay": 10.0, "rx_tiers": RX_REGENCE_ESSENTIAL, "hsa_eligible": True, "est_monthly_premium": 475.0, "active_2027_king_county": True},
    "87718WA2170015": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_BRONZE, "hsa_eligible": True, "est_monthly_premium": 495.0, "active_2027_king_county": True},
    "87718WA2170014": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_SILVER, "hsa_eligible": False, "est_monthly_premium": 640.0, "active_2027_king_county": True},
    "87718WA2170013": {"upfront_visits_count": 999, "upfront_visit_copay": 15.0, "virtual_care_copay": 15.0, "rx_tiers": RX_CASCADE_GOLD, "hsa_eligible": False, "est_monthly_premium": 715.0, "active_2027_king_county": True},
    "87718WA2150026": {"upfront_visits_count": 999, "upfront_visit_copay": 10.0, "virtual_care_copay": 10.0, "rx_tiers": RX_REGENCE_GOLD, "hsa_eligible": False, "est_monthly_premium": 685.0, "active_2027_king_county": True},
    # Premera Blue Cross WA (Active 2027 King County)
    "49831WA1940003": {"upfront_visits_count": 0, "upfront_visit_copay": None, "virtual_care_copay": None, "rx_tiers": RX_PREMERA_BRONZE, "hsa_eligible": True, "est_monthly_premium": 490.0, "active_2027_king_county": True},
    "49831WA1940001": {"upfront_visits_count": 999, "upfront_visit_copay": 20.0, "virtual_care_copay": 20.0, "rx_tiers": RX_CASCADE_GOLD, "hsa_eligible": False, "est_monthly_premium": 710.0, "active_2027_king_county": True},
    # BridgeSpan Health Company WA (Active 2027 King County)
    "53732WA0790026": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_BRONZE, "hsa_eligible": True, "est_monthly_premium": 470.0, "active_2027_king_county": True},
    "53732WA0790025": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_SILVER, "hsa_eligible": False, "est_monthly_premium": 615.0, "active_2027_king_county": True},
    "53732WA0790024": {"upfront_visits_count": 999, "upfront_visit_copay": 15.0, "virtual_care_copay": 15.0, "rx_tiers": RX_CASCADE_GOLD, "hsa_eligible": False, "est_monthly_premium": 690.0, "active_2027_king_county": True},
    # Ambetter from Coordinated Care WA (Active 2027 King County)
    "61836WA0050001": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_BRONZE, "hsa_eligible": True, "est_monthly_premium": 430.0, "active_2027_king_county": True},
    "61836WA0050002": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_SILVER, "hsa_eligible": False, "est_monthly_premium": 565.0, "active_2027_king_county": True},
    "61836WA0050003": {"upfront_visits_count": 999, "upfront_visit_copay": 15.0, "virtual_care_copay": 15.0, "rx_tiers": RX_CASCADE_GOLD, "hsa_eligible": False, "est_monthly_premium": 635.0, "active_2027_king_county": True},
    # Community Health Plan of Washington — CHPW (Active 2027 King County)
    "18581WA0010001": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_BRONZE, "hsa_eligible": True, "est_monthly_premium": 420.0, "active_2027_king_county": True},
    "18581WA0010002": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_SILVER, "hsa_eligible": False, "est_monthly_premium": 550.0, "active_2027_king_county": True},
    "18581WA0010003": {"upfront_visits_count": 999, "upfront_visit_copay": 15.0, "virtual_care_copay": 15.0, "rx_tiers": RX_CASCADE_GOLD, "hsa_eligible": False, "est_monthly_premium": 620.0, "active_2027_king_county": True},
    # Wellpoint Washington (Active 2027 King County)
    "12435WA0010001": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_BRONZE, "hsa_eligible": True, "est_monthly_premium": 435.0, "active_2027_king_county": True},
    "12435WA0010002": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_SILVER, "hsa_eligible": False, "est_monthly_premium": 575.0, "active_2027_king_county": True},
    "12435WA0010003": {"upfront_visits_count": 999, "upfront_visit_copay": 15.0, "virtual_care_copay": 15.0, "rx_tiers": RX_CASCADE_GOLD, "hsa_eligible": False, "est_monthly_premium": 645.0, "active_2027_king_county": True},
    # Kaiser Permanente Washington (Active 2027 King County)
    "25768WA0010001": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_BRONZE, "hsa_eligible": True, "est_monthly_premium": 440.0, "active_2027_king_county": True},
    "25768WA0010002": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_SILVER, "hsa_eligible": False, "est_monthly_premium": 585.0, "active_2027_king_county": True},
    "25768WA0010003": {"upfront_visits_count": 999, "upfront_visit_copay": 15.0, "virtual_care_copay": 15.0, "rx_tiers": RX_CASCADE_GOLD, "hsa_eligible": False, "est_monthly_premium": 665.0, "active_2027_king_county": True},
    # Molina Healthcare of Washington (Active 2027 King County)
    "84481WA0010001": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_BRONZE, "hsa_eligible": True, "est_monthly_premium": 425.0, "active_2027_king_county": True},
    "84481WA0010002": {"upfront_visits_count": 2, "upfront_visit_copay": 1.0, "virtual_care_copay": 40.0, "rx_tiers": RX_CASCADE_SILVER, "hsa_eligible": False, "est_monthly_premium": 560.0, "active_2027_king_county": True},
    "84481WA0010003": {"upfront_visits_count": 999, "upfront_visit_copay": 15.0, "virtual_care_copay": 15.0, "rx_tiers": RX_CASCADE_GOLD, "hsa_eligible": False, "est_monthly_premium": 630.0, "active_2027_king_county": True},
    # LifeWise WA (2026 reference only — exited King County effective Jan 1, 2027)
    "38498WA0320003": {"upfront_visits_count": 0, "upfront_visit_copay": None, "virtual_care_copay": None, "rx_tiers": RX_PREMERA_BRONZE, "hsa_eligible": False, "est_monthly_premium": 450.0, "active_2027_king_county": False},
    "38498WA0320015": {"upfront_visits_count": 0, "upfront_visit_copay": None, "virtual_care_copay": None, "rx_tiers": RX_CASCADE_BRONZE, "hsa_eligible": False, "est_monthly_premium": 485.0, "active_2027_king_county": False},
    "38498WA0320014": {"upfront_visits_count": 999, "upfront_visit_copay": 30.0, "virtual_care_copay": 30.0, "rx_tiers": RX_CASCADE_SILVER, "hsa_eligible": False, "est_monthly_premium": 625.0, "active_2027_king_county": False},
    "38498WA0320001": {"upfront_visits_count": 999, "upfront_visit_copay": 20.0, "virtual_care_copay": 20.0, "rx_tiers": RX_CASCADE_GOLD, "hsa_eligible": False, "est_monthly_premium": 695.0, "active_2027_king_county": False},
}

# Verified Seattle local provider/DME spotlight entries (from our live MRF & DuckDB warehouse queries)
VERIFIED_PROVIDER_SPOTLIGHTS: list[dict] = [
    {
        "name": "Wellness Institute for Sleep & Health (WISH)",
        "city": "Bellevue, WA",
        "specialty": "Sleep Medicine Clinic & Direct CPAP Supplies",
        "tin": "92-2870436 / 39-4773956",
        "carrier": "regence",
        "network": "Washington Individual Connect (WRCN)",
        "notes": "Bills directly on Regence WA's base schedule — lowest verified in-network CPAP supply rates, plus telehealth & in-person sleep visits.",
        "rates": {
            "A7033": 16.56,
            "A7034": 58.59,
            "A7035": 19.65,
            "A4604": 43.06,
            "A7038": 2.20,
            "A7046": 14.22,
            "A7030": 93.09,
            "99213": 125.54,
            "99214": 176.67,
            "99204": 230.53,
        },
    },
    {
        "name": "Performance Home Medical (Performance Modalities Inc.)",
        "city": "Lynnwood / Seattle / Puget Sound, WA",
        "specialty": "Durable Medical Equipment (CPAP & Respiratory)",
        "tin": "91-1607760",
        "carrier": "regence",
        "network": "BlueCard PPO (430_65B0) via Regence Bronze 9000",
        "notes": "In-network on Regence via Washington BlueCard PPO host contract (Premera 430_65B0). Slightly higher than clinic schedule, far below cash retail on cushions/masks/chambers.",
        "rates": {
            "A7033": 20.50,
            "A7034": 77.23,
            "A7035": 25.98,
            "A4604": 51.39,
            "A7038": 3.17,
            "A7046": 16.27,
            "A7030": 123.18,
            "E0601": 63.52,
        },
    },
    {
        "name": "Performance Home Medical (Performance Modalities Inc.)",
        "city": "Lynnwood / Seattle / Puget Sound, WA",
        "specialty": "Durable Medical Equipment (CPAP & Respiratory)",
        "tin": "91-1607760",
        "carrier": "lifewise",
        "network": "LifeWise Washington Individual Network",
        "notes": "Directly in-network in LifeWise WA's Individual MRF (~3.5% below Regence BlueCard).",
        "rates": {
            "A7033": 19.81,
            "A7034": 74.62,
            "A7035": 25.10,
            "A4604": 49.65,
            "A7038": 3.07,
            "A7046": 15.72,
            "A7030": 119.03,
            "E0601": 61.39,
        },
    },
    {
        "name": "Norco Inc. (Norco Enterprises)",
        "city": "Washington / PNW",
        "specialty": "Durable Medical Equipment (CPAP & Oxygen)",
        "tin": "82-0277763",
        "carrier": "regence",
        "network": "BlueCard PPO (430_65B0) via Regence Bronze 9000",
        "notes": "CPAP supplies route via Washington BlueCard PPO at nearly identical rates to Performance Home Medical.",
        "rates": {
            "A7033": 19.81,
            "A7034": 74.62,
            "A7035": 25.10,
            "A4604": 49.65,
            "A7038": 3.07,
            "A7046": 15.72,
            "A7030": 119.03,
        },
    },
    {
        "name": "Byram Healthcare Centers Inc.",
        "city": "National / Mail-Order WA",
        "specialty": "Durable Medical Equipment (Mail-Order)",
        "tin": "13-2643011",
        "carrier": "regence",
        "network": "Washington Individual Connect (WRCN)",
        "notes": "Directly contracted in Regence WRCN at a custom national DME tier (~24% above base WRCN schedule).",
        "rates": {
            "A7033": 20.45,
            "A7034": 72.38,
            "A7035": 24.28,
            "A4604": 53.19,
            "A7038": 2.72,
            "A7046": 17.57,
            "A7030": 115.00,
        },
    },
    {
        "name": "PacMed / Providence Health & Services WA",
        "city": "Seattle / Bellevue / Puget Sound, WA",
        "specialty": "Multi-Specialty Clinics (Primary Care, Pulmonology, etc.)",
        "tin": "30-0502262 / 56-2290878",
        "carrier": "regence",
        "network": "Washington Individual Connect (WRCN)",
        "notes": "Professional specialist visit rates match Regence WA standard schedule. Ask when booking if a specific clinic bills a separate hospital outpatient facility fee.",
        "rates": {
            "99213": 125.54,
            "99214": 176.67,
            "99204": 230.53,
        },
    },
]

# Additional Seattle 2027 ACA plan definitions across LifeWise, Premera, and BridgeSpan
EXTRA_SEATTLE_PLANS: dict[str, PlanCostSharing] = {
    "38498WA0320003": PlanCostSharing(
        carrier="lifewise",
        plan_id="38498WA0320003",
        plan_name="LifeWise Essential Bronze",
        metal_level="Bronze",
        network_name="LifeWise Washington Individual Network",
        plan_year=2026,
        deductible_individual=9000.0,
        oop_max_individual=9200.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.20,
        notes="Subject to deductible, then 20% coinsurance up to OOP max.",
    ),
    "38498WA0320015": PlanCostSharing(
        carrier="lifewise",
        plan_id="38498WA0320015",
        plan_name="LifeWise Cascade Select Bronze",
        metal_level="Bronze",
        network_name="LifeWise Washington Individual Network",
        plan_year=2026,
        deductible_individual=6000.0,
        oop_max_individual=9200.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.40,
        notes="WA Cascade Care standardized Bronze plan: $6,000 deductible, 40% coinsurance after deductible.",
    ),
    "38498WA0320014": PlanCostSharing(
        carrier="lifewise",
        plan_id="38498WA0320014",
        plan_name="LifeWise Cascade Select Silver",
        metal_level="Silver",
        network_name="LifeWise Washington Individual Network",
        plan_year=2026,
        deductible_individual=2500.0,
        oop_max_individual=9200.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.30,
        notes="WA Cascade Care standardized Silver plan: $2,500 deductible, 30% coinsurance after deductible.",
    ),
    "38498WA0320001": PlanCostSharing(
        carrier="lifewise",
        plan_id="38498WA0320001",
        plan_name="LifeWise Essential Gold",
        metal_level="Gold",
        network_name="LifeWise Washington Individual Network",
        plan_year=2026,
        deductible_individual=1500.0,
        oop_max_individual=8500.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.20,
        notes="Subject to $1,500 deductible, 20% coinsurance after deductible.",
    ),
    "49831WA1940003": PlanCostSharing(
        carrier="premera",
        plan_id="49831WA1940003",
        plan_name="Premera Preferred Bronze EPO 6650",
        metal_level="Bronze",
        network_name="Premera Washington Individual Network",
        plan_year=2027,
        deductible_individual=6650.0,
        oop_max_individual=9200.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.40,
        notes="Subject to $6,650 deductible, then 40% coinsurance up to OOP max.",
    ),
    "49831WA1940001": PlanCostSharing(
        carrier="premera",
        plan_id="49831WA1940001",
        plan_name="Premera Preferred Gold EPO 1500",
        metal_level="Gold",
        network_name="Premera Washington Individual Network",
        plan_year=2027,
        deductible_individual=1500.0,
        oop_max_individual=8500.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.20,
        notes="Subject to $1,500 deductible, then 20% coinsurance up to OOP max.",
    ),
    "53732WA0790026": PlanCostSharing(
        carrier="bridgespan",
        plan_id="53732WA0790026",
        plan_name="BridgeSpan Cascade Bronze",
        metal_level="Bronze",
        network_name="BridgeSpan RealValue WA",
        plan_year=2027,
        deductible_individual=7000.0,
        oop_max_individual=11800.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.40,
        notes="WA Cascade Care standardized Bronze plan on BridgeSpan RealValue network.",
    ),
    "53732WA0790025": PlanCostSharing(
        carrier="bridgespan",
        plan_id="53732WA0790025",
        plan_name="BridgeSpan Cascade Silver",
        metal_level="Silver",
        network_name="BridgeSpan RealValue WA",
        plan_year=2027,
        deductible_individual=2800.0,
        oop_max_individual=11200.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.30,
        notes="WA Cascade Care standardized Silver plan on BridgeSpan RealValue network.",
    ),
    "53732WA0790024": PlanCostSharing(
        carrier="bridgespan",
        plan_id="53732WA0790024",
        plan_name="BridgeSpan Cascade Complete Gold",
        metal_level="Gold",
        network_name="BridgeSpan RealValue WA",
        plan_year=2027,
        deductible_individual=1700.0,
        oop_max_individual=7000.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.20,
        notes="WA Cascade Care standardized Gold plan on BridgeSpan RealValue network.",
    ),
    # Ambetter from Coordinated Care WA (Active 2027 King County)
    "61836WA0050001": PlanCostSharing(
        carrier="ambetter",
        plan_id="61836WA0050001",
        plan_name="Ambetter Cascade Bronze",
        metal_level="Bronze",
        network_name="Ambetter from Coordinated Care (WA)",
        plan_year=2027,
        deductible_individual=7000.0,
        oop_max_individual=11800.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.40,
        notes="WA Cascade Care standardized Bronze plan via Coordinated Care (Ambetter).",
    ),
    "61836WA0050002": PlanCostSharing(
        carrier="ambetter",
        plan_id="61836WA0050002",
        plan_name="Ambetter Cascade Silver",
        metal_level="Silver",
        network_name="Ambetter from Coordinated Care (WA)",
        plan_year=2027,
        deductible_individual=2800.0,
        oop_max_individual=11200.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.30,
        notes="WA Cascade Care standardized Silver plan via Coordinated Care (Ambetter).",
    ),
    "61836WA0050003": PlanCostSharing(
        carrier="ambetter",
        plan_id="61836WA0050003",
        plan_name="Ambetter Cascade Complete Gold",
        metal_level="Gold",
        network_name="Ambetter from Coordinated Care (WA)",
        plan_year=2027,
        deductible_individual=1700.0,
        oop_max_individual=7000.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.20,
        notes="WA Cascade Care standardized Gold plan via Coordinated Care (Ambetter).",
    ),
    # Community Health Plan of Washington — CHPW (Active 2027 King County)
    "18581WA0010001": PlanCostSharing(
        carrier="chpw",
        plan_id="18581WA0010001",
        plan_name="CHPW Cascade Select Bronze",
        metal_level="Bronze",
        network_name="CHPW Cascade Select WA",
        plan_year=2027,
        deductible_individual=7000.0,
        oop_max_individual=11800.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.40,
        notes="WA Cascade Select public-option Bronze plan via Community Health Plan of Washington.",
    ),
    "18581WA0010002": PlanCostSharing(
        carrier="chpw",
        plan_id="18581WA0010002",
        plan_name="CHPW Cascade Select Silver",
        metal_level="Silver",
        network_name="CHPW Cascade Select WA",
        plan_year=2027,
        deductible_individual=2800.0,
        oop_max_individual=11200.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.30,
        notes="WA Cascade Select public-option Silver plan via Community Health Plan of Washington.",
    ),
    "18581WA0010003": PlanCostSharing(
        carrier="chpw",
        plan_id="18581WA0010003",
        plan_name="CHPW Cascade Select Gold",
        metal_level="Gold",
        network_name="CHPW Cascade Select WA",
        plan_year=2027,
        deductible_individual=1700.0,
        oop_max_individual=7000.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.20,
        notes="WA Cascade Select public-option Gold plan via Community Health Plan of Washington.",
    ),
    # Wellpoint Washington (Active 2027 King County)
    "12435WA0010001": PlanCostSharing(
        carrier="wellpoint",
        plan_id="12435WA0010001",
        plan_name="Wellpoint Cascade Bronze",
        metal_level="Bronze",
        network_name="Wellpoint WA Individual EPO",
        plan_year=2027,
        deductible_individual=7000.0,
        oop_max_individual=11800.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.40,
        notes="WA Cascade Care standardized Bronze plan via Wellpoint Washington (Elevance).",
    ),
    "12435WA0010002": PlanCostSharing(
        carrier="wellpoint",
        plan_id="12435WA0010002",
        plan_name="Wellpoint Cascade Silver",
        metal_level="Silver",
        network_name="Wellpoint WA Individual EPO",
        plan_year=2027,
        deductible_individual=2800.0,
        oop_max_individual=11200.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.30,
        notes="WA Cascade Care standardized Silver plan via Wellpoint Washington (Elevance).",
    ),
    "12435WA0010003": PlanCostSharing(
        carrier="wellpoint",
        plan_id="12435WA0010003",
        plan_name="Wellpoint Cascade Complete Gold",
        metal_level="Gold",
        network_name="Wellpoint WA Individual EPO",
        plan_year=2027,
        deductible_individual=1700.0,
        oop_max_individual=7000.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.20,
        notes="WA Cascade Care standardized Gold plan via Wellpoint Washington (Elevance).",
    ),
    # Kaiser Permanente Washington (Active 2027 King County)
    "25768WA0010001": PlanCostSharing(
        carrier="kaiser",
        plan_id="25768WA0010001",
        plan_name="Kaiser Permanente WA Core Cascade Bronze",
        metal_level="Bronze",
        network_name="Kaiser Permanente WA Core (Contracted MRF)",
        plan_year=2027,
        deductible_individual=7000.0,
        oop_max_individual=11800.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.40,
        notes="WA Cascade Care standardized Bronze HMO plan via Kaiser Permanente WA (rates reflect contracted external/community MRF fee schedules).",
    ),
    "25768WA0010002": PlanCostSharing(
        carrier="kaiser",
        plan_id="25768WA0010002",
        plan_name="Kaiser Permanente WA Core Cascade Silver",
        metal_level="Silver",
        network_name="Kaiser Permanente WA Core (Contracted MRF)",
        plan_year=2027,
        deductible_individual=2800.0,
        oop_max_individual=11200.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.30,
        notes="WA Cascade Care standardized Silver HMO plan via Kaiser Permanente WA (rates reflect contracted external/community MRF fee schedules).",
    ),
    "25768WA0010003": PlanCostSharing(
        carrier="kaiser",
        plan_id="25768WA0010003",
        plan_name="Kaiser Permanente WA Core Cascade Gold",
        metal_level="Gold",
        network_name="Kaiser Permanente WA Core (Contracted MRF)",
        plan_year=2027,
        deductible_individual=1700.0,
        oop_max_individual=7000.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.20,
        notes="WA Cascade Care standardized Gold HMO plan via Kaiser Permanente WA (rates reflect contracted external/community MRF fee schedules).",
    ),
    # Molina Healthcare of Washington (Active 2027 King County)
    "84481WA0010001": PlanCostSharing(
        carrier="molina",
        plan_id="84481WA0010001",
        plan_name="WA Molina Cascade Bronze",
        metal_level="Bronze",
        network_name="Molina Healthcare of WA Marketplace",
        plan_year=2027,
        deductible_individual=7000.0,
        oop_max_individual=11800.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.40,
        notes="WA Cascade Care standardized Bronze plan via Molina Healthcare of Washington.",
    ),
    "84481WA0010002": PlanCostSharing(
        carrier="molina",
        plan_id="84481WA0010002",
        plan_name="WA Molina Cascade Silver",
        metal_level="Silver",
        network_name="Molina Healthcare of WA Marketplace",
        plan_year=2027,
        deductible_individual=2800.0,
        oop_max_individual=11200.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.30,
        notes="WA Cascade Care standardized Silver plan via Molina Healthcare of Washington.",
    ),
    "84481WA0010003": PlanCostSharing(
        carrier="molina",
        plan_id="84481WA0010003",
        plan_name="WA Molina Cascade Vital Gold",
        metal_level="Gold",
        network_name="Molina Healthcare of WA Marketplace",
        plan_year=2027,
        deductible_individual=1700.0,
        oop_max_individual=7000.0,
        dme_subject_to_deductible=True,
        dme_coinsurance=0.20,
        notes="WA Cascade Care standardized Gold plan via Molina Healthcare of Washington.",
    ),
}


def _load_all_cached_rates(cache: RateCache) -> list[NegotiatedRateRecord]:
    if not cache.db_path.exists():
        return []
    with sqlite3.connect(cache.db_path) as conn:
        rows = conn.execute("SELECT payload_json FROM negotiated_rates").fetchall()
    return [NegotiatedRateRecord.model_validate_json(r[0]) for r in rows]


def _pick_representative_rate(
    rates: list[NegotiatedRateRecord],
    preferred_modifier: str | None,
) -> tuple[float, list[str], str, float, float, str] | None:
    if not rates:
        return None

    dollar = [
        r
        for r in rates
        if r.negotiated_type.lower() not in ("percentage", "per diem")
        and r.negotiated_rate > 0
    ]
    if not dollar:
        return None

    prof = [r for r in dollar if r.billing_class.lower() == "professional"]
    pool = prof or dollar

    if preferred_modifier:
        mod = preferred_modifier.upper()
        mod_hits = [r for r in pool if mod in [m.upper() for m in r.billing_code_modifiers]]
        if mod_hits:
            pool = mod_hits
        else:
            unmod = [r for r in pool if not r.billing_code_modifiers]
            if unmod:
                pool = unmod
    else:
        unmod = [r for r in pool if not r.billing_code_modifiers]
        if unmod:
            pool = unmod

    exact = [r for r in pool if r.matched_npis]
    if exact:
        best = select_best_rate(exact, preferred_modifier=preferred_modifier)
        if best is not None:
            vals = sorted({r.negotiated_rate for r in pool})
            return (
                round(best.negotiated_rate, 2),
                best.billing_code_modifiers,
                best.business_name or "Matched Provider",
                round(vals[0], 2),
                round(vals[-1], 2),
                best.last_updated_on,
            )

    def _group_count(rec: NegotiatedRateRecord) -> int:
        bn = rec.business_name
        if "(+" in bn and "groups)" in bn:
            try:
                return int(bn.split("(+", 1)[1].split(" ", 1)[0]) + 1
            except ValueError:
                return 1
        return 1

    by_rate: dict[float, int] = {}
    sample_by_rate: dict[float, NegotiatedRateRecord] = {}
    for rec in pool:
        key = round(rec.negotiated_rate, 2)
        w = _group_count(rec)
        by_rate[key] = by_rate.get(key, 0) + w
        if key not in sample_by_rate or w > _group_count(sample_by_rate[key]):
            sample_by_rate[key] = rec

    vals = sorted(by_rate.keys())
    total_w = sum(by_rate.values())
    cum = 0
    rep_rate = vals[len(vals) // 2]
    for rate_val in vals:
        cum += by_rate[rate_val]
        if cum >= total_w / 2:
            rep_rate = rate_val
            break

    rep_rec = sample_by_rate[rep_rate]
    if by_rate[rep_rate] >= max(50, int(total_w * 0.5)):
        label = f"Standard WA Schedule ({by_rate[rep_rate]:,} groups)"
    else:
        label = f"WA In-Network Median ({total_w:,} groups)"

    return (
        round(rep_rate, 2),
        rep_rec.billing_code_modifiers,
        label,
        round(vals[0], 2),
        round(vals[-1], 2),
        rep_rec.last_updated_on,
    )


def export_static_site_data(out_dir: Path) -> dict:
    """Export deduplicated static JSON shards to `out_dir/data/` for GitHub Pages."""
    data_dir = out_dir / "data"
    rates_dir = data_dir / "rates"
    rates_dir.mkdir(parents=True, exist_ok=True)

    cache = RateCache()
    all_rates = _load_all_cached_rates(cache)

    by_carrier_code: dict[str, dict[str, list[NegotiatedRateRecord]]] = {}
    carrier_meta: dict[str, dict] = {}
    for r in all_rates:
        by_carrier_code.setdefault(r.carrier, {}).setdefault(r.billing_code.upper(), []).append(r)
        cm = carrier_meta.setdefault(
            r.carrier,
            {
                "carrier": r.carrier,
                "network_name": r.network_name,
                "last_updated_on": r.last_updated_on,
                "source_file": r.source_file,
                "exact_providers": set(),
            },
        )
        if r.last_updated_on and not cm["last_updated_on"]:
            cm["last_updated_on"] = r.last_updated_on
        if r.matched_npis and r.business_name:
            cm["exact_providers"].add(r.business_name)

    # 1. Write plans.json (enriched with upfront-visit copays + editable est. monthly premium)
    active_carriers = set(by_carrier_code.keys())
    all_plans = {**KNOWN_WA_PLANS, **EXTRA_SEATTLE_PLANS}
    plans_payload = []
    for p in sorted(all_plans.values(), key=lambda x: (x.carrier, x.deductible_individual, x.plan_name)):
        if active_carriers and p.carrier not in active_carriers:
            continue
        extras = PLAN_UI_EXTRAS.get(
            p.plan_id,
            {"upfront_visits_count": 0, "upfront_visit_copay": None, "est_monthly_premium": 520.0},
        )
        plans_payload.append({**p.model_dump(), **extras})
    (data_dir / "plans.json").write_text(json.dumps(plans_payload, indent=2), encoding="utf-8")

    # 2. Write catalog.json (including plain-English Virtual Care items backed by WA parity MRF rates)
    virtual_extra_items: dict[str, list[dict]] = {
        "visits": [
            {
                "code": "VIRTUAL_PCP",
                "base_code": "99213",
                "name": "Virtual Doctor Visit (Primary / Urgent Care)",
                "category": "Virtual Care",
                "typical_annual_qty": 3,
                "replacement_schedule": "Telehealth / video visit (in-network PCP or Doctor On Demand)",
                "preferred_modifier": None,
                "aca_preventive": False,
                "is_office_visit": True,
                "is_virtual_care": True,
                "keywords": "telehealth zoom video doctor online primary care urgent care sick visit doctor on demand",
                "retail_benchmark": {"price": 75.00, "source": "Typical cash telehealth visit (Amazon Clinic / Sesame)"},
            }
        ],
        "therapy": [
            {
                "code": "VIRTUAL_MH",
                "base_code": "90834",
                "name": "Virtual Mental Health / Therapy Session (45 min)",
                "category": "Virtual Care",
                "typical_annual_qty": 12,
                "replacement_schedule": "Telehealth therapy / counseling (in-network or Doctor On Demand)",
                "preferred_modifier": None,
                "aca_preventive": False,
                "is_office_visit": False,
                "is_virtual_care": True,
                "keywords": "telehealth therapy counselor psychologist mental health zoom video online anxiety depression",
                "retail_benchmark": {"price": 120.00, "source": "Typical cash online therapy session"},
            },
            {
                "code": "VIRTUAL_PSYCH",
                "base_code": "99214",
                "name": "Virtual Psychiatry / Medication Check-In",
                "category": "Virtual Care",
                "typical_annual_qty": 4,
                "replacement_schedule": "Telehealth psychiatry follow-up (in-network or Doctor On Demand)",
                "preferred_modifier": None,
                "aca_preventive": False,
                "is_office_visit": False,
                "is_virtual_care": True,
                "keywords": "telehealth psychiatrist medication adhd anxiety depression refill zoom video online",
                "retail_benchmark": {"price": 175.00, "source": "Typical cash online psychiatry follow-up"},
            },
        ],
    }

    catalog_payload = {
        "bundles": {
            **{
                key: {
                    "id": key,
                    "description": desc,
                    "items": virtual_extra_items.get(key, [])
                    + [
                        {
                            **item.model_dump(),
                            "aca_preventive": item.code.upper() in ACA_PREVENTIVE_CODES,
                            "is_office_visit": item.code.upper() in OFFICE_VISIT_CODES,
                            "is_virtual_care": False,
                            "is_medication": False,
                            "keywords": SERVICE_KEYWORDS.get(item.code.upper(), ""),
                            "retail_benchmark": RETAIL_BENCHMARKS.get(item.code.upper()),
                        }
                        for item in items
                    ],
                }
                for key, (desc, items) in BUNDLES.items()
            },
            "medications": {
                "id": "medications",
                "description": "Common Prescription Medications (30-Day Fills & WA Rx Tiers)",
                "items": [
                    {
                        "code": m["code"],
                        "code_type": "Rx",
                        "rx_code": m["rx_code"],
                        "name": m["name"],
                        "category": m["category"],
                        "typical_annual_qty": m["typical_annual_qty"],
                        "replacement_schedule": m["replacement_schedule"],
                        "preferred_modifier": None,
                        "aca_preventive": m["aca_preventive"],
                        "is_office_visit": False,
                        "is_virtual_care": False,
                        "is_medication": True,
                        "rx_tier": m["rx_tier"],
                        "insulin_cap": m["insulin_cap"],
                        "keywords": m["keywords"],
                        "retail_benchmark": m["retail_benchmark"],
                    }
                    for m in MEDICATION_CATALOG
                ],
            },
        }
    }
    (data_dir / "catalog.json").write_text(json.dumps(catalog_payload, indent=2), encoding="utf-8")

    # 3. Write sharded rates/<bundle>.json
    shards_written: list[str] = []
    all_computed_rates: dict[str, dict] = {}
    for bundle_key, (_, bundle_items) in BUNDLES.items():
        bundle_payload: dict[str, dict] = {}
        for item in bundle_items:
            code = item.code.upper()
            carriers_entry: dict[str, dict] = {}
            for carrier, code_map in sorted(by_carrier_code.items()):
                cands = code_map.get(code, [])
                picked = _pick_representative_rate(cands, item.preferred_modifier)
                if picked is None:
                    continue
                rate_val, mods, prov_label, r_lo, r_hi, updated = picked
                carriers_entry[carrier] = {
                    "rate": rate_val,
                    "modifiers": mods,
                    "provider_label": prov_label,
                    "range_low": r_lo,
                    "range_high": r_hi,
                    "last_updated_on": updated,
                }
            bundle_payload[code] = carriers_entry
            all_computed_rates[code] = carriers_entry
        # Populate virtual care rate entries using WA telehealth payment parity base CPT codes
        for v_item in virtual_extra_items.get(bundle_key, []):
            base_code = v_item["base_code"]
            if base_code in all_computed_rates:
                bundle_payload[v_item["code"]] = all_computed_rates[base_code]
        (rates_dir / f"{bundle_key}.json").write_text(
            json.dumps(bundle_payload, indent=2), encoding="utf-8"
        )
        shards_written.append(bundle_key)

    # Write medications.json shard (PBM negotiated pharmacy benchmark per carrier)
    meds_payload: dict[str, dict] = {}
    for m in MEDICATION_CATALOG:
        meds_payload[m["code"]] = {
            carrier: {
                "rate": m["pbm_rate"],
                "modifiers": [],
                "provider_label": "Est. WA PBM negotiated price",
                "range_low": round(m["pbm_rate"] * 0.85, 2),
                "range_high": round(m["pbm_rate"] * 1.15, 2),
                "last_updated_on": "2027-tier",
            }
            for carrier in sorted(by_carrier_code.keys())
        }
    (rates_dir / "medications.json").write_text(
        json.dumps(meds_payload, indent=2), encoding="utf-8"
    )
    shards_written.append("medications")

    # 4. Write providers.json (verified local Seattle provider/DME spotlights)
    (data_dir / "providers.json").write_text(
        json.dumps(VERIFIED_PROVIDER_SPOTLIGHTS, indent=2), encoding="utf-8"
    )

    # 5. Write meta.json
    meta_payload = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "region": "Seattle / King County, WA",
        "carriers": [
            {
                "carrier": cm["carrier"],
                "network_name": cm["network_name"],
                "last_updated_on": cm["last_updated_on"],
                "exact_providers": sorted(cm["exact_providers"]),
            }
            for cm in sorted(carrier_meta.values(), key=lambda x: x["carrier"])
        ],
        "bundles": shards_written,
        "plans_count": len(plans_payload),
        "codes_count": len(ITEMS_BY_CODE),
        "providers_spotlight_count": len(VERIFIED_PROVIDER_SPOTLIGHTS),
    }
    (data_dir / "meta.json").write_text(json.dumps(meta_payload, indent=2), encoding="utf-8")

    return meta_payload
