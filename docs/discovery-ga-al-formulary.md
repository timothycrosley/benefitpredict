# Dated issuer pharmacy tiers in Georgia and Alabama

The December 25 review used `staging/national-coverage/review-89ij5u66/inventory.sqlite`.
Select the two plan files by `directory_file.name`, validate the declared
SHA-256, then select HIOS-PLAN-ID rows with years equal to [2027] in the
JSON. Intersect `directory_lead` on file name, year and plan, and restrict
to distinct `current_basket.plan` IDs. The dates below are issuer
last_updated_on fields. Retrieval time is absent. These are tier schedules,
without drug-level participation or geographic fields.

| Issuer file and local name | Date | SHA-256 |
| --- | --- | --- |
| [Elevance](https://www22.elevancehealth.com/cms/PLANS_GA.json) plan-d3fbfb20bbb2f326 | 2026-12-12 | 319a08eefb45598ea6aa9cce3628ec74e12a82eeb9ce50bc9b48cba683b484bb |
| [Alabama Blue](https://www.bcbsal.org/cms/data/plans.json) plan-d9542cf59aa10318 | 2026-08-07 | 56fd3616ff381db6e52a1159dbbb43456c0b26b7a2606bbfe4b38e84748e195f |

## Georgia

- 45334GA002 endings 0001, 0002, 0004, 0005, 0008, 0009, 0011 and
  0012 have four tiers each. Existing geography covers 111 counties each.
- 49046GA070 endings 0001, 0002, 0004, 0007, 0014, 0018, 0021,
  0024, 0053, 0054 and 0063 have four tiers each. Existing geography
  covers 159 counties each.
- Exclude the 59 plan records for 2026. Clinician lead IDs 49046GA0540003
  through 49046GA0540006 lack matching 2027 plan rows here.

Each tier lists monthly retail and three-month mail terms in costSharing.
The network value PARTICIPATING cannot distinguish service areas. Existing
[Georgia Access public files](https://georgiaaccess.gov/public-use-files/)
supply geography. The issuer JSON adds no county evidence. For the
catastrophic plan 49046GA0700001 a zero copay field accompanies 1.0
coinsurance after deductible. Hold the combined meaning pending contract
review. The JSON alone cannot identify free prescriptions.

## Alabama

For issuer 46944AL, all base IDs below end in 0001 after the three-digit
product. All 16 summary URLs agree with the existing library_design SBCs
after case folding. Tier counts agree with their already recorded Prime
four- and six-tier links. This adds dated cost_sharing fields for one-month
retail and three-month mail, without a new drug list.

- Four tiers for 072, 073, 074, 075, 078 and 080.
- Six tiers for 037, 041, 046, 047, 056, 065, 066, 071, 077 and 079.
- Exclude business products 028, 034, 038, 043, 067, 068 and 076,
  and all 21 plan rows for 2026.

For all ten six-tier designs both payment options read NO-CHARGE for
three-month mail on tiers five and six. Do not infer free or available
mail dispensing. The indexed [2027 Blue Value Silver booklet, page 40](https://www.bcbsal.org/bb/2027vsi.pdf?frm=alabamablue.com#page=40)
for product 041 also describes precertification and FlexAccess assistance
conditions. Do not extend those conditions to other designs without evidence.

The indexed [Birmingham EPO guide, page 1](https://providers.bcbsal.org/portal/documents/10226/306297/EPO%2BPlans%2BQuick%2BReference%2BGuide.pdf/10b8af91-0d76-e82b-fe4a-9bbddaa8d618#page=1)
ties Blue Saver Silver EPO (071) and Blue Standardized Silver EPO (074)
by name to BlueHPN and identifies Bibb, Blount, Chilton, Jefferson,
St. Clair, Shelby and Walker. These agree with both existing seven-county
sets. The guide uses 2027 sample cards and omits HIOS IDs. Treat this as
name-based corroboration only. Do not transfer it to statewide EPO designs.
The other 14 designs each have 67 existing counties.

No newly verified offerings, drug prices or medical rates. No external
files downloaded. Indexed guides have no local digest.
