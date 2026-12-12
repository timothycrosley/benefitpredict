"""Common medicines, with the generic and the brand as separate choices.

Prices come from CMS's NADAC survey, so each version names its exact NADAC description. ``match`` finds the
version in an insurer's drug list; it defaults to the name itself.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Version:
    label: str
    nadac: str
    match: str = ""
    """Regular expression for the start of its name. A leading ``=`` means it is itself a combination."""

    @property
    def combined(self) -> bool:
        return self.match.startswith("=")

    @property
    def pattern(self) -> str:
        return self.match.lstrip("=") or re.escape(self.label.lower())


@dataclass(frozen=True)
class Medicine:
    key: str
    dose: str
    qty: float
    """NADAC units in a 30-day supply."""
    generic: Version | None = None
    brand: Version | None = None
    form: str = "tab"
    release: str = "ir"
    """ir (reject extended release), er (require it), or any."""
    strength: float | None = None
    words: str = ""
    note: str = ""
    tiers: tuple[int, int] = (1, 3)
    """Usual tier of the generic and the brand, used only when a drug list doesn't settle it."""
    preventive: bool = False
    insulin: bool = False
    brand_first: bool = False
    """The plain id belongs to the brand, as it did before both versions were listed."""
    cost_plus: tuple[str, str, str, float] | None = field(default=None)
    """(medication_name, strength, form contains, units for 30 days)."""

    def versions(self) -> list[tuple[str, str, Version]]:
        """``(id, "generic" or "brand", version)`` for each version sold."""
        plain, other = f"rx_{self.key}", "generic" if self.brand_first else "brand"
        both = bool(self.generic and self.brand)
        return [
            (plain if not both or (kind == "brand") == self.brand_first else f"{plain}_{other}", kind, version)
            for kind, version in (("generic", self.generic), ("brand", self.brand)) if version
        ]


V, M = Version, Medicine
_WEIGHT = "Plans rarely cover medicines for weight loss."
_DIABETES = "Covered for diabetes, not weight loss."
_INHALER = "Washington caps some asthma inhalers at $35 a month."
_CARD = "The manufacturer's copay card can cut this sharply."

MEDICINES: list[Medicine] = [
    # Heart and cholesterol
    M("atorvastatin", "20 mg", 30, V("Atorvastatin", "ATORVASTATIN 20 MG TABLET"), V("Lipitor", "LIPITOR 20 MG TABLET"), strength=20, words="cholesterol statin heart", note="The generic is often $0 as preventive care at ages 40–75 with heart risk.", cost_plus=("Atorvastatin", "20mg", "Tablet", 30)),
    M("rosuvastatin", "10 mg", 30, V("Rosuvastatin", "ROSUVASTATIN CALCIUM 10 MG TAB"), V("Crestor", "CRESTOR 10 MG TABLET"), strength=10, words="cholesterol statin heart", cost_plus=("Rosuvastatin", "10mg", "Tablet", 30)),
    M("simvastatin", "20 mg", 30, V("Simvastatin", "SIMVASTATIN 20 MG TABLET"), V("Zocor", "ZOCOR 20 MG TABLET"), strength=20, words="cholesterol statin heart", cost_plus=("Simvastatin", "20mg", "Tablet", 30)),
    M("pravastatin", "40 mg", 30, V("Pravastatin", "PRAVASTATIN SODIUM 40 MG TAB"), strength=40, words="cholesterol statin heart pravachol", cost_plus=("Pravastatin", "40mg", "Tablet", 30)),
    M("ezetimibe", "10 mg", 30, V("Ezetimibe", "EZETIMIBE 10 MG TABLET"), V("Zetia", "ZETIA 10 MG TABLET"), strength=10, words="cholesterol", cost_plus=("Ezetimibe", "10mg", "Tablet", 30)),
    M("repatha", "140 mg, 2 pens", 2, None, V("Repatha", "REPATHA 140 MG/ML SURECLICK"), form="inj", words="cholesterol injection evolocumab pcsk9", tiers=(1, 2)),
    M("praluent", "75 mg, 2 pens", 2, None, V("Praluent", "PRALUENT 75 MG/ML PEN"), form="inj", words="cholesterol injection alirocumab pcsk9"),
    M("lisinopril", "10 mg", 30, V("Lisinopril", "LISINOPRIL 10 MG TABLET"), V("Zestril", "ZESTRIL 10 MG TABLET"), strength=10, words="blood pressure prinivil", cost_plus=("Lisinopril", "10mg", "Tablet", 30)),
    M("amlodipine", "5 mg", 30, V("Amlodipine", "AMLODIPINE BESYLATE 5 MG TAB"), V("Norvasc", "NORVASC 5 MG TABLET"), strength=5, words="blood pressure", cost_plus=("Amlodipine", "5mg", "Tablet", 30)),
    M("losartan", "50 mg", 30, V("Losartan", "LOSARTAN POTASSIUM 50 MG TAB"), V("Cozaar", "COZAAR 50 MG TABLET"), strength=50, words="blood pressure", cost_plus=("Losartan", "50mg", "Tablet", 30)),
    M("valsartan", "80 mg", 30, V("Valsartan", "VALSARTAN 80 MG TABLET"), V("Diovan", "DIOVAN 80 MG TABLET"), strength=80, words="blood pressure", cost_plus=("Valsartan", "80mg", "Tablet", 30)),
    M("metoprolol_er", "50 mg", 30, V("Metoprolol succinate ER", "METOPROLOL SUCC ER 50 MG TAB", r"metoprolol succ\w*"), V("Toprol XL", "TOPROL XL 50 MG TABLET"), release="any", strength=50, words="blood pressure beta blocker", cost_plus=("Metoprolol Succinate", "50mg", "Tablet", 30)),
    M("metoprolol", "25 mg, twice daily", 60, V("Metoprolol tartrate", "METOPROLOL TARTRATE 25 MG TAB", r"metoprolol tart\w*"), strength=25, words="blood pressure beta blocker lopressor", cost_plus=("Metoprolol Tartrate", "25mg", "Tablet", 60)),
    M("carvedilol", "6.25 mg, twice daily", 60, V("Carvedilol", "CARVEDILOL 6.25 MG TABLET"), strength=6.25, words="blood pressure heart failure coreg", cost_plus=("Carvedilol", "6.25mg", "Tablet", 60)),
    M("propranolol", "20 mg, twice daily", 60, V("Propranolol", "PROPRANOLOL 20 MG TABLET"), strength=20, words="blood pressure migraine anxiety inderal", cost_plus=("Propranolol", "20mg", "Tablet", 60)),
    M("hctz", "25 mg", 30, V("Hydrochlorothiazide", "HYDROCHLOROTHIAZIDE 25 MG TAB"), strength=25, words="blood pressure water pill diuretic hctz", cost_plus=("Hydrochlorothiazide", "25mg", "Tablet", 30)),
    M("furosemide", "40 mg", 30, V("Furosemide", "FUROSEMIDE 40 MG TABLET"), V("Lasix", "LASIX 40 MG TABLET"), strength=40, words="water pill diuretic swelling", cost_plus=("Furosemide", "40mg", "Tablet", 30)),
    M("spironolactone", "50 mg", 30, V("Spironolactone", "SPIRONOLACTONE 50 MG TABLET"), strength=50, words="acne blood pressure hormone aldactone", cost_plus=("Spironolactone", "50mg", "Tablet", 30)),
    M("clonidine", "0.1 mg, twice daily", 60, V("Clonidine", "CLONIDINE HCL 0.1 MG TABLET"), strength=0.1, words="blood pressure catapres"),
    M("clopidogrel", "75 mg", 30, V("Clopidogrel", "CLOPIDOGREL 75 MG TABLET"), V("Plavix", "PLAVIX 75 MG TABLET"), strength=75, words="blood thinner stent stroke", cost_plus=("Clopidogrel", "75mg", "Tablet", 30)),
    M("ticagrelor", "90 mg, twice daily", 60, V("Ticagrelor", "TICAGRELOR 90 MG TABLET"), V("Brilinta", "BRILINTA 90 MG TABLET"), strength=90, words="blood thinner stent"),
    M("warfarin", "5 mg", 30, V("Warfarin", "WARFARIN SODIUM 5 MG TABLET"), strength=5, words="blood thinner coumadin"),
    M("eliquis", "5 mg, twice daily", 60, None, V("Eliquis", "ELIQUIS 5 MG TABLET"), strength=5, words="blood thinner clot apixaban afib", tiers=(1, 2)),
    M("xarelto", "20 mg", 30, None, V("Xarelto", "XARELTO 20 MG TABLET"), strength=20, words="blood thinner clot rivaroxaban", tiers=(1, 2)),
    M("sacubitril", "49/51 mg, twice daily", 60, V("Sacubitril-valsartan", "SACUBITRIL-VALSARTAN 49-51 MG", r"=sacubitril"), V("Entresto", "ENTRESTO 49 MG-51 MG TABLET"), words="heart failure", tiers=(1, 3)),
    # Diabetes and weight
    M("metformin", "500 mg, twice daily", 60, V("Metformin", "METFORMIN HCL 500 MG TABLET"), strength=500, words="diabetes blood sugar glucophage", cost_plus=("Metformin", "500mg", "Tablet", 60)),
    M("metformin_er", "500 mg, twice daily", 60, V("Metformin ER", "METFORMIN HCL ER 500 MG TABLET", r"metformin"), release="er", strength=500, words="diabetes blood sugar glucophage xr", cost_plus=("Metformin ER", "500mg", "Tablet", 60)),
    M("glipizide", "5 mg", 30, V("Glipizide", "GLIPIZIDE 5 MG TABLET"), strength=5, words="diabetes glucotrol", cost_plus=("Glipizide", "5mg", "Tablet", 30)),
    M("sitagliptin", "100 mg", 30, V("Sitagliptin", "SITAGLIPTIN 100 MG TABLET"), V("Januvia", "JANUVIA 100 MG TABLET"), strength=100, words="diabetes", tiers=(1, 2)),
    M("jardiance", "10 mg", 30, None, V("Jardiance", "JARDIANCE 10 MG TABLET"), strength=10, words="diabetes heart empagliflozin", tiers=(1, 2)),
    M("dapagliflozin", "10 mg", 30, V("Dapagliflozin", "DAPAGLIFLOZIN 10 MG TABLET"), V("Farxiga", "FARXIGA 10 MG TABLET"), strength=10, words="diabetes heart failure kidney", cost_plus=("Dapagliflozin Propanediol", "10mg", "Tablet", 30)),
    M("ozempic", "1 mg weekly", 3, None, V("Ozempic", "OZEMPIC 1 MG/DOSE (4 MG/3 ML) PEN"), form="inj", words="glp1 semaglutide diabetes", note=_DIABETES, tiers=(1, 2)),
    M("mounjaro", "5 mg weekly", 2, None, V("Mounjaro", "MOUNJARO 5 MG/0.5 ML PEN"), form="inj", words="glp1 tirzepatide diabetes", note=_DIABETES, tiers=(1, 2)),
    M("trulicity", "1.5 mg weekly", 2, None, V("Trulicity", "TRULICITY 1.5 MG/0.5 ML PEN"), form="inj", words="glp1 dulaglutide diabetes", note=_DIABETES, tiers=(1, 2)),
    M("rybelsus", "7 mg", 30, None, V("Rybelsus", "RYBELSUS 7 MG TABLET"), strength=7, words="glp1 semaglutide diabetes pill", note=_DIABETES, tiers=(1, 2)),
    M("liraglutide", "1.8 mg daily", 9, V("Liraglutide", "LIRAGLUTIDE 3-PAK 18 MG/3 ML"), V("Victoza", "VICTOZA 3-PAK 18 MG/3 ML PEN"), form="inj", words="glp1 diabetes", note=_DIABETES, tiers=(1, 3)),
    M("wegovy", "2.4 mg weekly", 3, None, V("Wegovy", "WEGOVY 2.4 MG/0.75 ML PEN"), form="inj", words="glp1 semaglutide weight loss obesity", note=_WEIGHT),
    M("zepbound", "5 mg weekly", 2, None, V("Zepbound", "ZEPBOUND 5 MG/0.5 ML PEN"), form="inj", words="glp1 tirzepatide weight loss obesity sleep apnea", note=_WEIGHT),
    M("lantus", "1 vial", 10, V("Insulin glargine-yfgn", "INSULIN GLARGINE-YFGN U100 VL", r"=insulin glargine(?!-(lix|aglr))"), V("Lantus", "LANTUS 100 UNIT/ML VIAL", r"lantus(?! solostar)"), form="inj", brand_first=True, words="diabetes long acting semglee", insulin=True, tiers=(1, 2)),
    M("lispro", "1 vial", 10, V("Insulin lispro", "INSULIN LISPRO 100 UNIT/ML VL", r"=insulin lispro(?!.*(prot|mix|junior))"), V("Humalog", "HUMALOG 100 UNIT/ML VIAL", r"humalog(?!.*(mix|junior))"), form="inj", words="diabetes rapid acting", insulin=True, tiers=(1, 2)),
    M("aspart", "1 vial", 10, V("Insulin aspart", "INSULIN ASPART 100 UNIT/ML VL", r"=insulin aspart(?!.*(prot|mix))"), V("NovoLog", "NOVOLOG 100 UNIT/ML VIAL", r"novolog(?!.*mix)"), form="inj", words="diabetes rapid acting", insulin=True, tiers=(1, 2)),
    M("degludec", "3 pens", 9, V("Insulin degludec", "INSULIN DEGLUDEC FLEXTOUCH 100 UNIT/ML PEN", r"=insulin degludec(?!-)"), V("Tresiba", "TRESIBA FLEXTOUCH 100 UNIT/ML"), form="inj", words="diabetes long acting", insulin=True, tiers=(1, 2)),
    # Thyroid, hormones, bones
    M("levothyroxine", "50 mcg", 30, V("Levothyroxine", "LEVOTHYROXINE 50 MCG TABLET"), V("Synthroid", "SYNTHROID 50 MCG TABLET"), strength=50, words="thyroid hypothyroidism levoxyl unithroid", cost_plus=("Levothyroxine", "50mcg", "Tablet", 30)),
    M("armour", "60 mg", 30, None, V("Armour Thyroid", "ARMOUR THYROID 60 MG TABLET"), strength=60, words="thyroid natural desiccated"),
    M("estradiol", "1 mg", 30, V("Estradiol tablet", "ESTRADIOL 1 MG TABLET", r"estradiol"), strength=1, words="menopause hormone estrogen estrace", cost_plus=("Estradiol", "1mg", "Tablet", 30)),
    M("estradiol_patch", "0.05 mg, twice weekly", 8, V("Estradiol patch", "ESTRADIOL 0.05 MG PATCH (2/WK)", r"estradiol"), V("Vivelle-Dot", "VIVELLE-DOT 0.05 MG PATCH"), form="patch", release="any", strength=0.05, words="menopause hormone estrogen climara"),
    M("progesterone", "100 mg", 30, V("Progesterone", "PROGESTERONE 100 MG CAPSULE"), V("Prometrium", "PROMETRIUM 100 MG CAPSULE"), form="cap", strength=100, words="menopause hormone", cost_plus=("Progesterone", "100mg", "Capsule", 30)),
    M("testosterone", "200 mg/mL, 4 mL", 4, V("Testosterone cypionate", "TESTOSTERONE CYP 200 MG/ML", r"testosterone cyp\w*"), V("Depo-Testosterone", "DEPO-TESTOSTERONE 200 MG/ML"), form="inj", strength=200, words="hormone trt gender affirming"),
    M("testosterone_gel", "1.62%, 1 pump", 75, V("Testosterone gel", "TESTOSTERONE 1.62% GEL PUMP", r"=testosterone(?! (cyp|enan|prop|und))"), form="cream", strength=None, words="hormone trt gender affirming androgel"),
    M("alendronate", "70 mg weekly", 4, V("Alendronate", "ALENDRONATE SODIUM 70 MG TAB"), V("Fosamax", "FOSAMAX 70 MG TABLET"), strength=70, words="osteoporosis bones"),
    # Mental health and sleep
    M("sertraline", "50 mg", 30, V("Sertraline", "SERTRALINE HCL 50 MG TABLET"), V("Zoloft", "ZOLOFT 50 MG TABLET"), strength=50, words="depression anxiety ssri antidepressant", cost_plus=("Sertraline", "50mg", "Tablet", 30)),
    M("escitalopram", "10 mg", 30, V("Escitalopram", "ESCITALOPRAM 10 MG TABLET"), V("Lexapro", "LEXAPRO 10 MG TABLET"), strength=10, words="depression anxiety ssri antidepressant", cost_plus=("Escitalopram", "10mg", "Tablet", 30)),
    M("fluoxetine", "20 mg", 30, V("Fluoxetine", "FLUOXETINE HCL 20 MG CAPSULE"), V("Prozac", "PROZAC 20 MG PULVULE"), form="cap", strength=20, words="depression anxiety ssri antidepressant", cost_plus=("Fluoxetine", "20mg", "Capsule", 30)),
    M("citalopram", "20 mg", 30, V("Citalopram", "CITALOPRAM HBR 20 MG TABLET"), V("Celexa", "CELEXA 20 MG TABLET"), strength=20, words="depression anxiety ssri antidepressant", cost_plus=("Citalopram", "20mg", "Tablet", 30)),
    M("venlafaxine", "75 mg", 30, V("Venlafaxine ER", "VENLAFAXINE HCL ER 75 MG CAP", r"venlafaxine"), V("Effexor XR", "EFFEXOR XR 75 MG CAPSULE"), form="cap", release="er", strength=75, words="depression anxiety snri antidepressant", cost_plus=("Venlafaxine ER", "75mg", "Capsule", 30)),
    M("duloxetine", "60 mg", 30, V("Duloxetine", "DULOXETINE HCL DR 60 MG CAP"), V("Cymbalta", "CYMBALTA 60 MG CAPSULE"), form="cap", release="any", strength=60, words="depression anxiety nerve pain snri", cost_plus=("Duloxetine", "60mg", "Capsule", 30)),
    M("bupropion", "150 mg", 30, V("Bupropion XL", "BUPROPION HCL XL 150 MG TABLET", r"bupropion"), None, release="er", strength=150, words="depression antidepressant wellbutrin", cost_plus=("Bupropion XL", "150mg", "Extended", 30)),
    M("trazodone", "50 mg", 30, V("Trazodone", "TRAZODONE 50 MG TABLET"), strength=50, words="sleep insomnia depression", cost_plus=("Trazodone", "50mg", "Tablet", 30)),
    M("mirtazapine", "15 mg", 30, V("Mirtazapine", "MIRTAZAPINE 15 MG TABLET"), V("Remeron", "REMERON 15 MG TABLET"), strength=15, words="depression sleep", cost_plus=("Mirtazapine", "15mg", "Tablet", 30)),
    M("buspirone", "10 mg, twice daily", 60, V("Buspirone", "BUSPIRONE HCL 10 MG TABLET"), strength=10, words="anxiety buspar", cost_plus=("Buspirone", "10mg", "Tablet", 60)),
    M("trintellix", "10 mg", 30, None, V("Trintellix", "TRINTELLIX 10 MG TABLET"), strength=10, words="depression antidepressant vortioxetine"),
    M("auvelity", "45/105 mg, twice daily", 60, None, V("Auvelity", "AUVELITY ER 45-105 MG TABLET"), release="any", words="depression antidepressant dextromethorphan"),
    M("lamotrigine", "100 mg", 30, V("Lamotrigine", "LAMOTRIGINE 100 MG TABLET"), V("Lamictal", "LAMICTAL 100 MG TABLET", r"lamictal(?! (xr|odt))"), strength=100, words="bipolar seizure mood", cost_plus=("Lamotrigine", "100mg", "Tablet", 30)),
    M("aripiprazole", "5 mg", 30, V("Aripiprazole", "ARIPIPRAZOLE 5 MG TABLET"), V("Abilify", "ABILIFY 5 MG TABLET", r"abilify(?! (asim|maint|mycite))"), strength=5, words="bipolar depression schizophrenia", cost_plus=("Aripiprazole", "5mg", "Tablet", 30)),
    M("quetiapine", "50 mg", 30, V("Quetiapine", "QUETIAPINE FUMARATE 50 MG TAB"), V("Seroquel", "SEROQUEL 50 MG TABLET", r"seroquel(?! xr)"), strength=50, words="bipolar sleep schizophrenia", cost_plus=("Quetiapine", "50mg", "Tablet", 30)),
    M("lurasidone", "40 mg", 30, V("Lurasidone", "LURASIDONE HCL 40 MG TABLET"), V("Latuda", "LATUDA 40 MG TABLET"), strength=40, words="bipolar schizophrenia"),
    M("vraylar", "3 mg", 30, None, V("Vraylar", "VRAYLAR 3 MG CAPSULE"), form="cap", strength=3, words="bipolar depression cariprazine"),
    M("rexulti", "1 mg", 30, None, V("Rexulti", "REXULTI 1 MG TABLET"), strength=1, words="depression schizophrenia brexpiprazole"),
    M("caplyta", "42 mg", 30, None, V("Caplyta", "CAPLYTA 42 MG CAPSULE"), form="cap", strength=42, words="bipolar depression lumateperone"),
    M("lithium", "300 mg, 3 times daily", 90, V("Lithium carbonate", "LITHIUM CARBONATE 300 MG CAP"), form="cap", strength=300, words="bipolar mood"),
    M("alprazolam", "0.5 mg, 30 tablets", 30, V("Alprazolam", "ALPRAZOLAM 0.5 MG TABLET"), V("Xanax", "XANAX 0.5 MG TABLET", r"xanax(?! xr)"), strength=0.5, words="anxiety panic benzodiazepine"),
    M("lorazepam", "0.5 mg, 30 tablets", 30, V("Lorazepam", "LORAZEPAM 0.5 MG TABLET"), strength=0.5, words="anxiety panic benzodiazepine ativan"),
    M("clonazepam", "0.5 mg, 30 tablets", 30, V("Clonazepam", "CLONAZEPAM 0.5 MG TABLET"), V("Klonopin", "KLONOPIN 0.5 MG TABLET"), strength=0.5, words="anxiety panic seizure benzodiazepine"),
    M("hydroxyzine", "25 mg, 30 tablets", 30, V("Hydroxyzine", "HYDROXYZINE HCL 25 MG TABLET", r"hydroxyzine h\w*"), strength=25, words="anxiety itching allergy atarax"),
    M("zolpidem", "10 mg", 30, V("Zolpidem", "ZOLPIDEM TARTRATE 10 MG TABLET"), V("Ambien", "AMBIEN 10 MG TABLET", r"ambien(?! cr)"), strength=10, words="sleep insomnia"),
    M("belsomra", "10 mg", 30, None, V("Belsomra", "BELSOMRA 10 MG TABLET"), strength=10, words="sleep insomnia suvorexant"),
    M("modafinil", "200 mg", 30, V("Modafinil", "MODAFINIL 200 MG TABLET"), V("Provigil", "PROVIGIL 200 MG TABLET"), strength=200, words="sleep apnea narcolepsy wake"),
    M("armodafinil", "150 mg", 30, V("Armodafinil", "ARMODAFINIL 150 MG TABLET"), V("Nuvigil", "NUVIGIL 150 MG TABLET"), strength=150, words="sleep apnea narcolepsy wake"),
    # ADHD
    M("adderall", "20 mg", 30, V("Adderall XR generic", "DEXTROAMP-AMPHET ER 20 MG CAP", r"=(amphetamine-dextroamphet|dextroamp\w*[- ](saccharate[- ])?amph\w*)"), V("Adderall XR", "ADDERALL XR 20 MG CAPSULE"), form="cap", release="er", strength=20, words="adhd stimulant amphetamine mixed salts"),
    M("adderall_ir", "20 mg, twice daily", 60, V("Adderall generic", "DEXTROAMP-AMPHETAMIN 20 MG TAB", r"=(amphetamine-dextroamphet|dextroamp\w*[- ](saccharate[- ])?amph\w*)"), V("Adderall", "ADDERALL 20 MG TABLET", r"adderall(?! xr)"), strength=20, words="adhd stimulant amphetamine mixed salts"),
    M("vyvanse", "30 mg", 30, V("Lisdexamfetamine", "LISDEXAMFETAMINE 30 MG CAPSULE"), V("Vyvanse", "VYVANSE 30 MG CAPSULE"), form="cap", strength=30, words="adhd stimulant"),
    M("concerta", "36 mg", 30, V("Methylphenidate ER", "METHYLPHENIDATE ER 36 MG TAB", r"methylphenidate"), V("Concerta", "CONCERTA ER 36 MG TABLET"), release="er", strength=36, words="adhd stimulant ritalin"),
    M("ritalin", "10 mg, twice daily", 60, V("Methylphenidate", "METHYLPHENIDATE 10 MG TABLET"), V("Ritalin", "RITALIN 10 MG TABLET", r"ritalin(?! la)"), strength=10, words="adhd stimulant"),
    M("atomoxetine", "40 mg", 30, V("Atomoxetine", "ATOMOXETINE HCL 40 MG CAPSULE"), V("Strattera", "STRATTERA 40 MG CAPSULE"), form="cap", strength=40, words="adhd non-stimulant"),
    M("guanfacine", "2 mg", 30, V("Guanfacine ER", "GUANFACINE HCL ER 2 MG TABLET", r"guanfacine"), V("Intuniv", "INTUNIV ER 2 MG TABLET"), release="er", strength=2, words="adhd non-stimulant"),
    M("qelbree", "200 mg", 30, None, V("Qelbree", "QELBREE ER 200 MG CAPSULE"), form="cap", release="any", strength=200, words="adhd non-stimulant viloxazine"),
    # Asthma and allergy
    M("albuterol", "inhaler", 8.5, V("Albuterol", "ALBUTEROL HFA 90 MCG INHALER"), V("Ventolin HFA", "VENTOLIN HFA 90 MCG INHALER"), form="inhaler", words="asthma rescue proair", note=_INHALER, cost_plus=("Albuterol HFA", "90mcg", "Inhaler", 1)),
    M("advair", "250/50", 60, V("Fluticasone-salmeterol (Wixela)", "FLUTICASONE-SALMETEROL 250-50", r"=(wixela|fluticasone[- ]salmeterol)"), None, form="inhaler", words="asthma copd controller advair diskus", note=_INHALER),
    M("symbicort", "160/4.5", 10.2, V("Budesonide-formoterol", "BUDESONIDE-FORMOTEROL 160-4.5", r"=(budesonide[- /&]+formoterol|breyna)"), V("Symbicort", "SYMBICORT 160-4.5 MCG INHALER"), form="inhaler", words="asthma copd controller breyna", note=_INHALER),
    M("trelegy", "100/62.5/25", 60, None, V("Trelegy Ellipta", "TRELEGY ELLIPTA 100-62.5-25", r"trelegy"), form="inhaler", words="asthma copd controller", tiers=(1, 2)),
    M("breo", "100/25", 60, V("Fluticasone-vilanterol", "FLUTICASONE-VILANTEROL 100-25", r"=fluticasone[- /&]+(furoate ?[-/&]? ?)?vilanterol"), V("Breo Ellipta", "BREO ELLIPTA 100-25 MCG INHALR", r"breo"), form="inhaler", words="asthma copd controller"),
    M("montelukast", "10 mg", 30, V("Montelukast", "MONTELUKAST SOD 10 MG TABLET"), V("Singulair", "SINGULAIR 10 MG TABLET"), strength=10, words="allergy asthma", cost_plus=("Montelukast", "10mg", "Tablet", 30)),
    M("fluticasone", "nasal spray", 16, V("Fluticasone", "FLUTICASONE PROP 50 MCG SPRAY", r"=fluticasone (propionate|prop|\(nasal\))"), form="nasal", words="allergy sinus flonase", note="Also sold over the counter.", cost_plus=("Fluticasone Propionate", "50mcg", "Nasal", 1)),
    M("azelastine", "nasal spray", 30, V("Azelastine", "AZELASTINE 0.1% (137 MCG) SPRY", r"=azelastine(?!.*(flutic|ophth))"), form="nasal", words="allergy sinus astepro astelin", note="Also sold over the counter.", cost_plus=("Azelastine HCl", "0.10%", "Nasal", 1)),
    M("epinephrine", "0.3 mg, 2 pens", 2, V("Epinephrine auto-injector", "EPINEPHRINE 0.3 MG AUTO-INJECT", r"epinephrine"), V("Auvi-Q", "AUVI-Q 0.3 MG AUTO-INJECTOR"), form="inj", strength=0.3, words="allergy anaphylaxis epipen"),
    # Stomach
    M("omeprazole", "20 mg", 30, V("Omeprazole", "OMEPRAZOLE DR 20 MG CAPSULE"), form="cap", release="any", strength=20, words="acid reflux heartburn gerd prilosec", note="Also sold over the counter.", cost_plus=("Omeprazole", "20mg", "Capsule", 30)),
    M("pantoprazole_20", "20 mg", 30, V("Pantoprazole", "PANTOPRAZOLE SOD DR 20 MG TAB"), V("Protonix", "PROTONIX DR 20 MG TABLET"), release="any", strength=20, words="acid reflux heartburn gerd", cost_plus=("Pantoprazole", "20mg", "Tablet", 30)),
    M("pantoprazole", "40 mg", 30, V("Pantoprazole", "PANTOPRAZOLE SOD DR 40 MG TAB"), V("Protonix", "PROTONIX DR 40 MG TABLET"), release="any", strength=40, words="acid reflux heartburn gerd", cost_plus=("Pantoprazole", "40mg", "Tablet", 30)),
    M("esomeprazole", "40 mg", 30, V("Esomeprazole", "ESOMEPRAZOLE MAG DR 40 MG CAP"), V("Nexium", "NEXIUM DR 40 MG CAPSULE"), form="cap", release="any", strength=40, words="acid reflux heartburn gerd"),
    M("famotidine", "20 mg, twice daily", 60, V("Famotidine", "FAMOTIDINE 20 MG TABLET"), strength=20, words="acid reflux heartburn pepcid", note="Also sold over the counter.", cost_plus=("Famotidine", "20mg", "Tablet", 60)),
    M("ondansetron", "4 mg ODT, 10 tablets", 10, V("Ondansetron", "ONDANSETRON ODT 4 MG TABLET"), release="any", strength=4, words="nausea vomiting zofran", cost_plus=("Ondansetron ODT", "4mg", "Tablet", 10)),
    M("linzess", "145 mcg", 30, None, V("Linzess", "LINZESS 145 MCG CAPSULE"), form="cap", strength=145, words="ibs constipation linaclotide", tiers=(1, 2)),
    # Pain, migraine, nerves
    M("sumatriptan", "50 mg, 9 tablets", 9, V("Sumatriptan", "SUMATRIPTAN SUCC 50 MG TABLET"), strength=50, words="migraine headache imitrex", cost_plus=("Sumatriptan", "50mg", "Tablet", 9)),
    M("rizatriptan", "10 mg, 9 tablets", 9, V("Rizatriptan", "RIZATRIPTAN 10 MG TABLET"), V("Maxalt", "MAXALT 10 MG TABLET", r"maxalt(?!.?mlt)"), strength=10, words="migraine headache", cost_plus=("Rizatriptan", "10mg", "Tablet", 9)),
    M("topiramate", "50 mg, twice daily", 60, V("Topiramate", "TOPIRAMATE 50 MG TABLET"), V("Topamax", "TOPAMAX 50 MG TABLET"), strength=50, words="migraine seizure", cost_plus=("Topiramate", "50mg", "Tablet", 60)),
    M("nurtec", "8 tablets", 8, None, V("Nurtec", "NURTEC ODT 75 MG TABLET"), release="any", words="migraine rimegepant"),
    M("ubrelvy", "100 mg, 10 tablets", 10, None, V("Ubrelvy", "UBRELVY 100 MG TABLET"), strength=100, words="migraine ubrogepant"),
    M("qulipta", "60 mg", 30, None, V("Qulipta", "QULIPTA 60 MG TABLET"), strength=60, words="migraine prevention atogepant"),
    M("aimovig", "70 mg monthly", 1, None, V("Aimovig", "AIMOVIG 70 MG/ML AUTOINJECTOR"), form="inj", words="migraine injection cgrp erenumab"),
    M("emgality", "120 mg monthly", 1, None, V("Emgality", "EMGALITY 120 MG/ML PEN"), form="inj", words="migraine injection cgrp galcanezumab"),
    M("ajovy", "225 mg monthly", 1.5, None, V("Ajovy", "AJOVY 225 MG/1.5 ML AUTOINJECT"), form="inj", words="migraine injection cgrp fremanezumab"),
    M("gabapentin", "300 mg, 3 times daily", 90, V("Gabapentin", "GABAPENTIN 300 MG CAPSULE"), V("Neurontin", "NEURONTIN 300 MG CAPSULE"), form="cap", strength=300, words="nerve pain seizure", cost_plus=("Gabapentin", "300mg", "Capsule", 90)),
    M("pregabalin", "75 mg, twice daily", 60, V("Pregabalin", "PREGABALIN 75 MG CAPSULE"), V("Lyrica", "LYRICA 75 MG CAPSULE", r"lyrica(?! cr)"), form="cap", strength=75, words="nerve pain fibromyalgia", cost_plus=("Pregabalin", "75mg", "Capsule", 60)),
    M("cyclobenzaprine", "10 mg, 30 tablets", 30, V("Cyclobenzaprine", "CYCLOBENZAPRINE 10 MG TABLET"), strength=10, words="muscle relaxer spasm flexeril", cost_plus=("Cyclobenzaprine", "10mg", "Tablet", 30)),
    M("celecoxib", "200 mg", 30, V("Celecoxib", "CELECOXIB 200 MG CAPSULE"), V("Celebrex", "CELEBREX 200 MG CAPSULE"), form="cap", strength=200, words="arthritis pain nsaid", cost_plus=("Celecoxib", "200mg", "Capsule", 30)),
    M("meloxicam", "15 mg", 30, V("Meloxicam", "MELOXICAM 15 MG TABLET"), strength=15, words="arthritis pain nsaid mobic", cost_plus=("Meloxicam", "15mg", "Tablet", 30)),
    M("ibuprofen", "800 mg, 60 tablets", 60, V("Ibuprofen", "IBUPROFEN 800 MG TABLET"), strength=800, words="pain nsaid motrin", cost_plus=("Ibuprofen", "800mg", "Tablet", 60)),
    M("naproxen", "500 mg, 60 tablets", 60, V("Naproxen", "NAPROXEN 500 MG TABLET"), strength=500, words="pain nsaid naprosyn aleve", cost_plus=("Naproxen", "500mg", "Tablet", 60)),
    M("tramadol", "50 mg, 30 tablets", 30, V("Tramadol", "TRAMADOL HCL 50 MG TABLET"), strength=50, words="pain opioid ultram"),
    M("buprenorphine", "8/2 mg, twice daily", 60, None, V("Suboxone film", "SUBOXONE 8 MG-2 MG SL FILM", r"suboxone"), form="film", words="opioid addiction recovery buprenorphine naloxone"),
    M("naltrexone", "50 mg", 30, V("Naltrexone", "NALTREXONE 50 MG TABLET"), strength=50, words="alcohol opioid recovery"),
    M("levetiracetam", "500 mg, twice daily", 60, V("Levetiracetam", "LEVETIRACETAM 500 MG TABLET"), V("Keppra", "KEPPRA 500 MG TABLET", r"keppra(?! xr)"), strength=500, words="seizure epilepsy", cost_plus=("Levetiracetam", "500mg", "Tablet", 60)),
    M("colchicine", "0.6 mg", 30, V("Colchicine", "COLCHICINE 0.6 MG TABLET"), V("Colcrys", "COLCRYS 0.6 MG TABLET"), strength=0.6, words="gout"),
    M("allopurinol", "300 mg", 30, V("Allopurinol", "ALLOPURINOL 300 MG TABLET"), strength=300, words="gout zyloprim", cost_plus=("Allopurinol", "300mg", "Tablet", 30)),
    # Infections
    M("amoxicillin", "500 mg, 30 capsules", 30, V("Amoxicillin", "AMOXICILLIN 500 MG CAPSULE"), form="cap", strength=500, words="antibiotic strep ear infection"),
    M("amox_clav", "875/125 mg, 20 tablets", 20, V("Amoxicillin-clavulanate", "AMOX-CLAV 875-125 MG TABLET", r"=amox\w*[- /&]+(pot\w* )?(clav|k clav)"), strength=875, words="antibiotic sinus infection augmentin"),
    M("azithromycin", "250 mg, 6 tablets", 6, V("Azithromycin", "AZITHROMYCIN 250 MG TABLET"), V("Zithromax", "ZITHROMAX 250 MG TABLET"), strength=250, words="antibiotic z-pak"),
    M("doxycycline", "100 mg, 20 capsules", 20, V("Doxycycline hyclate", "DOXYCYCLINE HYCLATE 100 MG CAP"), form="cap", strength=100, words="antibiotic acne"),
    M("cephalexin", "500 mg, 28 capsules", 28, V("Cephalexin", "CEPHALEXIN 500 MG CAPSULE"), form="cap", strength=500, words="antibiotic skin keflex"),
    M("valacyclovir", "500 mg", 30, V("Valacyclovir", "VALACYCLOVIR HCL 500 MG TABLET"), V("Valtrex", "VALTREX 500 MG CAPLET"), strength=500, words="herpes cold sore", cost_plus=("Valacyclovir", "500mg", "Tablet", 30)),
    M("oseltamivir", "75 mg, 10 capsules", 10, V("Oseltamivir", "OSELTAMIVIR PHOS 75 MG CAPSULE"), V("Tamiflu", "TAMIFLU 75 MG CAPSULE"), form="cap", strength=75, words="flu influenza"),
    M("paxlovid", "5-day pack", 30, None, V("Paxlovid", "PAXLOVID 300-100 MG DOSE PACK"), words="covid"),
    M("prep", "200/300 mg", 30, V("PrEP, generic Truvada", "EMTRICITABINE-TENOFOVIR DISOPROXIL FUMARATE 200-300 MG TAB", r"=emtricitabine[- ]teno\w*( df|\s+disoproxil)?(?!.*alaf)"), V("Truvada", "TRUVADA 200 MG-300 MG TABLET"), strength=300, words="hiv prevention", note="Ask your plan how to get preventive coverage for HIV prevention (PrEP).", preventive=True),
    M("descovy", "200/25 mg", 30, None, V("Descovy", "DESCOVY 200-25 MG TABLET"), strength=25, words="hiv prevention prep", note="If generic Truvada isn't right for you, ask about a preventive coverage exception."),
    M("biktarvy", "50/200/25 mg", 30, None, V("Biktarvy", "BIKTARVY 50-200-25 MG TABLET"), strength=50, words="hiv treatment", tiers=(1, 4)),
    # Reproductive and urologic
    M("birth_control", "0.25-0.035 mg", 28, V("Birth control pill, generic Ortho-Cyclen", "NORG-ETHIN ESTRA 0.25-0.035 MG", r"=(sprintec|estarylla|mono-linyah|previfem|norgestimate)"), words="contraceptive oral contraception sprintec", preventive=True),
    M("yaz", "3-0.02 mg", 28, V("Drospirenone-ethinyl estradiol", "DROSPIRENONE-EE 3-0.02 MG TAB", r"=(drospirenone ?[-/& ]+ ?(ethin|ee|eth|e\.)|loryna|nikki|vestura|jasmiel)"), V("Yaz", "YAZ 28 TABLET", r"yaz\b"), words="contraceptive birth control pill", preventive=True),
    M("lo_loestrin", "1-10", 28, None, V("Lo Loestrin Fe", "LO LOESTRIN FE 1-10 TABLET", r"lo loestrin"), words="contraceptive birth control pill"),
    M("slynd", "4 mg", 28, None, V("Slynd", "SLYND 4 MG TABLET"), words="contraceptive birth control pill progestin"),
    M("nuvaring", "1 ring", 1, V("Vaginal ring, generic", "ETONOGESTREL-EE VAGINAL RING", r"=(etonogestrel|eluryng|enilloring|haloette)"), V("NuvaRing", "NUVARING VAGINAL RING"), form="", words="contraceptive birth control", preventive=True),
    M("xulane", "3 patches", 3, V("Birth control patch", "XULANE 150-35 MCG/DAY PATCH", r"=(xulane|zafemy|norelgestromin)"), form="", words="contraceptive birth control xulane", preventive=True),
    M("tamsulosin", "0.4 mg", 30, V("Tamsulosin", "TAMSULOSIN HCL 0.4 MG CAPSULE"), form="cap", release="any", strength=0.4, words="prostate flomax", cost_plus=("Tamsulosin", "0.4mg", "Capsule", 30)),
    M("finasteride", "5 mg", 30, V("Finasteride", "FINASTERIDE 5 MG TABLET"), V("Proscar", "PROSCAR 5 MG TABLET"), strength=5, words="prostate", cost_plus=("Finasteride", "5mg", "Tablet", 30)),
    M("sildenafil", "50 mg, 10 tablets", 10, V("Sildenafil", "SILDENAFIL 50 MG TABLET"), V("Viagra", "VIAGRA 50 MG TABLET"), strength=50, words="erectile dysfunction ed", note="Many plans exclude this.", cost_plus=("Sildenafil", "50mg", "Tablet", 10)),
    M("tadalafil", "5 mg", 30, V("Tadalafil", "TADALAFIL 5 MG TABLET", r"tadalafil(?!.*\(pah)"), V("Cialis", "CIALIS 5 MG TABLET"), strength=5, words="erectile dysfunction ed prostate", note="Many plans cover this only for an enlarged prostate.", cost_plus=("Tadalafil", "5mg", "Tablet", 30)),
    # Skin, eyes, immune
    M("tretinoin", "0.025% cream, 45 g", 45, V("Tretinoin cream", "TRETINOIN 0.025% CREAM", r"tretinoin(?!.*(oral|caps|cap |microsph|chemo))"), form="cream", strength=0.025, words="acne retin-a"),
    M("triamcinolone", "0.1% cream, 80 g", 80, V("Triamcinolone cream", "TRIAMCINOLONE 0.1% CREAM", r"triamcinolone"), form="cream", strength=0.1, words="eczema rash steroid kenalog"),
    M("cyclosporine_eye", "0.05% eye drops", 60, V("Cyclosporine eye drops", "CYCLOSPORINE 0.05% EYE EMULSION", r"=cyclosporine.*(ophth|eye|op emul|emul)"), V("Restasis", "RESTASIS 0.05% EYE EMULSION", r"restasis(?! multi)"), form="", words="dry eye"),
    M("xiidra", "5% eye drops", 60, None, V("Xiidra", "XIIDRA 5% EYE DROPS"), form="", words="dry eye lifitegrast"),
    M("latanoprost", "eye drops", 2.5, V("Latanoprost", "LATANOPROST 0.005% EYE DROPS"), V("Xalatan", "XALATAN 0.005% EYE DROPS"), form="", words="glaucoma"),
    M("prednisone", "10 mg, 21 tablets", 21, V("Prednisone", "PREDNISONE 10 MG TABLET"), strength=10, words="steroid inflammation"),
    M("hydroxychloroquine", "200 mg, twice daily", 60, V("Hydroxychloroquine", "HYDROXYCHLOROQUINE 200 MG TAB"), strength=200, words="lupus arthritis plaquenil"),
    M("methotrexate", "2.5 mg, 6 weekly", 24, V("Methotrexate", "METHOTREXATE 2.5 MG TABLET"), strength=2.5, words="arthritis psoriasis"),
    M("dupixent", "300 mg, 2 pens", 4, None, V("Dupixent", "DUPIXENT 300 MG/2 ML PEN"), form="inj", words="eczema asthma biologic specialty dupilumab", note=_CARD, tiers=(1, 4)),
    M("humira", "40 mg, 2 pens", 2, V("Humira biosimilar (adalimumab)", "ADALIMUMAB-AATY(CF) 40 MG/0.4 ML AUTOINJECTOR", r"=(adalimumab|hadlima|hyrimoz|cyltezo|amjevita|yusimry|simlandi|yuflyma|idacio|hulio)"), V("Humira", "HUMIRA PEN 40 MG/0.8 ML"), form="inj", brand_first=True, words="arthritis crohn's psoriasis biologic specialty", note=_CARD, tiers=(4, 4)),
    M("enbrel", "50 mg weekly", 4, None, V("Enbrel", "ENBREL 50 MG/ML SURECLICK"), form="inj", words="arthritis psoriasis biologic specialty etanercept", note=_CARD, tiers=(1, 4)),
    M("skyrizi", "150 mg every 12 weeks", 1, None, V("Skyrizi", "SKYRIZI 150 MG/ML PEN"), form="inj", words="psoriasis crohn's biologic specialty risankizumab", note="Priced per dose, about every 12 weeks. " + _CARD, tiers=(1, 4)),
    M("rinvoq", "15 mg", 30, None, V("Rinvoq", "RINVOQ ER 15 MG TABLET"), release="any", strength=15, words="arthritis eczema specialty upadacitinib", note=_CARD, tiers=(1, 4)),
    M("otezla", "30 mg, twice daily", 60, None, V("Otezla", "OTEZLA 30 MG TABLET"), strength=30, words="psoriasis specialty apremilast", note=_CARD, tiers=(1, 4)),
    M("xeljanz", "5 mg, twice daily", 60, V("Tofacitinib", "TOFACITINIB 5 MG TABLET"), V("Xeljanz", "XELJANZ 5 MG TABLET", r"xeljanz(?! xr)"), strength=5, words="arthritis colitis specialty", tiers=(4, 4)),
    M("varenicline", "1 mg, twice daily", 60, V("Varenicline", "VARENICLINE 1 MG TABLET"), strength=1, words="quit smoking chantix", note="Check preventive coverage and treatment limits for quitting smoking.", preventive=True),
]
