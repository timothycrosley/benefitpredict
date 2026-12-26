# Anthem Maine 2027 exchange identities

On December 25, 2026 the [Elevance index](https://www22.elevancehealth.com/cms-data-index-json/Elevance-Health-Data-Index.json)
linked a [Maine plan file](https://www22.elevancehealth.com/cms/PLANS_ME.json).
Separate the 27 records for 2026 from the 24 records for 2027. The latter
were updated December 12. For each unique summary URL use HTTPS and check
the English public result for the exchange indicator On, individual market,
ME, Maine HMO Tiered Options, New/Renew and calendar year 2027.
Each of eight codes has a distinct title. For example, [0AGB](https://www.sbc.anthem.com/dps/ccd0AGB)
identifies the [Bronze exchange certificate](https://eoc.anthem.com/eocdps/0AGBIND01012027).
The issuer routes certificates using the code followed by IND01012027.
Validate each PDF's exact title, three distinct HIOS IDs ending in -01,
network and enrollment conditions.

The October Plan Finder parents point to Off MP Twin documents with -00.
Keep those URLs out of the exchange benefit mapping. The [2027 issuer brochure](https://file.anthem.com/2027/1059937MUMESABS_2027.pdf)
supports issuer participation on CoverME. The certificates require Maine
residency and eligibility in the applicable service area. Their multistate
provider network cannot establish a county sales footprint. Preserve the
128 preliminary plan-county pairs as separate leads across MES003, MES005
and MES006. No individual pricing or covered geography is established by
this check.

The first argument is the retained evidence folder with directory-index.json,
PLANS_ME.json, checks.json and eight PDFs. The second is the preliminary
[service-area review](discovery-ky.md). The third is the integration team's
read-only Maine filings.json. Supply a fresh output path.

```sh
python -B -m scripts.discovery_me_anthem "$ME_EVIDENCE" build/discovery-ky/rbis "$ME_FILINGS" build/discovery-me/another-review.json
```
