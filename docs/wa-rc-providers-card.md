---
license: cc-by-4.0
---
# Washington provider rates from RateCommons

BenefitPredict filtered and grouped [RateCommons](https://www.ratecommons.org/data)
October 2026 release data under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
BenefitPredict labels and structure use the same license. Provider locations
and specialties use the local Washington NPPES registry. CPT is a registered
trademark of the American Medical Association.

The pilot includes [Aetna](https://huggingface.co/datasets/ratecommons/aetna),
[Anthem](https://huggingface.co/datasets/ratecommons/anthem),
[BCBS](https://huggingface.co/datasets/ratecommons/bcbs),
[Cigna](https://huggingface.co/datasets/ratecommons/cigna) and
[UnitedHealthcare](https://huggingface.co/datasets/ratecommons/uhc).
Release month identifies the pack. Individual file dates vary.

Within each WA payer folder join prices to providers on provider_id and
routes on route. Interpret each hexadecimal mask as an integer. Bit net
(indexed from the least significant bit at zero) indicates an exact source
network in networks.parquet. File networks can overlap and plan names can
be ambiguous. IDs are local to this payer and snapshot.

Prices are cents per billing unit by county, billing organization, source
network, rate basis, specialty role and equipment modifier. A dash means
no requested equipment modifier. The sample uses fee-for-service terms
screened for price basis, setting, specialty, modifiers and outliers.
One group can span offices. An office count does not establish network
participation at every location. A disclosed rate cannot establish
eligibility, availability, coverage or out-of-pocket cost.

Only Washington provider matches are included. Source files can represent
out-of-state or individual products. This is not a catalog of plans sold
in Washington or exclusively employer-sponsored coverage. Do not combine
it with Marketplace estimates. Network exclusions and roster comparisons
are limited by available evidence and do not establish membership.
