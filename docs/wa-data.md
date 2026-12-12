# Washington county data

The 2027 comparison uses [county-specific filings](../scripts/state_filings.md), [benefit designs](../scripts/state_benefits.md) and a [separate verification pass](wa-county-review.md). The [county report](wa-coverage.md) summarizes the latest results. It counts the whole exchange menu before age and other filters.

## Refreshing the statewide files

Run from the repository root with Poppler installed. Use a fresh cache for each review. The monthly workflow uses the same steps and opens a draft pull request for review.

```sh
cache=$(mktemp -d)
uv run --frozen python -m benefitpredict.regions.wa.state_filings --cache "$cache"
uv run --frozen python scripts/audit_wa_counties.py --cache "$cache"
uv run --frozen python -m benefitpredict.regions.wa.state_benefits
uv run --frozen python scripts/wa_drugs.py
uv run --frozen python scripts/wa_places.py
python3 scripts/wa_report.py > docs/wa-coverage.md
uv run --frozen --with pytest python -m pytest -q
node --test tests/*.test.mjs
```

Run `uv run --frozen python scripts/wa_pages.py` after changing the shared HTML template or county routes. The root still opens King County and preserves comparison links. The county selector links to the directory at `/wa/`. The other 38 pages reuse the same comparison code. These pages never read saved King household inputs.

## What the estimates mean

- The county determines which products are available. The rating area determines prices. Filter choices never change the county benchmark used for the estimated premium tax credit.
- Benefit models use the exact plan ID, or a standard Cascade design where documented. A review of the rate files cannot detect a benefit change in a revised insurer booklet. Recheck the benefit sources when the plan year or issuer documents change.
- County comparisons apply each design to prices the user enters, with all visits assigned to one member over a full year. These scenarios use the same in-network price under every insurer. They do not represent actual local contracts. Verify network status and procedure codes. Use freestanding prices for scans and labs. Separate charges must be entered separately.
- The full King calculator has its own 2026 and 2027 rates, local providers, maps and pharmacy listings. Its clinic prices and provider contracts are never substituted in another county.
- The other counties use [CMS Hospital General Information](https://data.cms.gov/provider-data/dataset/xubh-q36u) and [HRSA health centers](https://findahealthcenter.hrsa.gov/). Facility records are grouped by the source county. Missing records are possible. A location is not evidence of network membership.
- Drug coverage uses exact formulary keys from the 2027 drug import, stripped of prices. The full rates job refreshes those base lists. The statewide job separately refreshes the [LifeWise M4 list](https://www.lifewisewa.com/documents/052167_2027.pdf), which excludes zero-cost-sharing tribal variants. The 2027 Cascade Select Complete Gold SBC links to an older list. The 2027 M4 document states its scope on page one.
- The [Kaiser Northwest reference](https://www.kp.org/waformulary) shows a January 21 effective date, and the [Oregon metallic reference](https://regence.myprime.com/content/dam/prime/memberportal/WebDocs/2027/Formularies/HIM/2027_RBO_Four_Tier_Drug_List_Metallic.pdf) does not confirm the exact Clark County network. These plans have manual links with cautions. No Washington affiliate's formulary is substituted.
