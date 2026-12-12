# BenefitPredict

**Estimate your medical bill before you get care.** For people on (or choosing) a King County, WA marketplace plan.

- **I have a plan (2026 or 2027):** pick a service, medicine, or piece of equipment. Get a predicted explanation of benefits and a list of the clinics that charge least on your plan.
- **I'm choosing a plan (2027):** enter ages, income, and the care you expect. Every plan is ranked by what the whole year would cost.

It's a static site. Calculations run locally. The host can see requests for service-specific price files. Comparison links contain household and care details.

## Where the numbers come from

| What | Source |
|---|---|
| Clinic prices | Negotiated-rate files all 10 insurers must publish (Transparency in Coverage) |
| Clinic names, specialties, locations | Federal provider registry (NPPES) |
| Plans and premiums | Rate schedules approved by the WA Insurance Commissioner: all 52 King County exchange plans for 2027 and 63 for 2026 |
| Deductibles, copays, limits | Each plan's Summary of Benefits, linked in the app |
| Tax credits | IRS Rev. Proc. 2026-26, plus Cascade Care Savings amounts |
| Drug prices | CMS pharmacy cost survey (NADAC) plus $10 dispensing; cash prices from Cost Plus Drugs |

### Known limits

- **Premera Preferred Gold and Bronze** use the [2027 on-exchange booklets](https://www.premera.com/visitor/summary-benefits-coverage/individual). Primary care estimates assume a designated PCP.
- **2026 and 2027 share one set of prices:** the latest files insurers have published. Contracts can change in January.
- **Non-standard Silver plans** (such as UHC Silver Copay Focus): the income-based Silver variants aren't included, so they show standard cost sharing.
- **Thin local data:** when an insurer lists fewer than 3 clinics for a service, its typical price is borrowed from the other insurers and marked as such. This is most common for UnitedHealthcare and CHPW.
- **Networks:** rate files can list providers outside a plan's network. `networks.py` removes hospital systems missing from an insurer's published list (LifeWise leaves out UW Medicine and six others). Kaiser's file lists outside groups it pays on referral, so those don't count as keeping your doctor. Regence's BlueCard-only entries are hidden by default, except local equipment suppliers its directory confirms (`BLUECARD_CONFIRMED`).
- **Missing prices:** some insurers list a group in network without its prices: PacMed, Swedish, and Providence at Regence, and most groups at UnitedHealthcare. The site tags these Estimated. For Regence it uses the group's BlueCard price. Other insurers use the middle of what other insurers pay the group.
- **Ambetter** has two networks in one file. Cascade Select plans use the smaller one, which leaves out PacMed.
- **Video visits** are on by default and count only what an insurer documents (`virtual_care` in `benefits.py`). Molina, Premera, LifeWise, and BridgeSpan have nothing cheaper on file.
- **Hospital facility fees** on scans and procedures use typical prices from Regence and CHPW files plus the plan's outpatient facility share. Whole hospital systems are marked, so some freestanding sites are marked too.
- **Cascade Care Savings** follow the final 2027 policy: Cascade Silver and Gold, plus Cascade Bronze for people who can't get federal credits. Insurers must also sell Cascade Bronze, so Wellpoint is excluded.
- **Apple Health:** adults who are pregnant, or were in the past 12 months, are left out of plan prices up to 215% of the poverty line, counting an unborn baby. After-Pregnancy Coverage ends 12 months after the month the pregnancy ended, but the whole year is left out. Adults under 138% see "likely" if they have a child under 14 and "may" otherwise, because of the 2027 work rules.
- **Children under 19** are left out of plan prices at or below 317% of the poverty line, where Apple Health for Kids applies.
- **Hospital fees** (ER, births, scopes) are typical county amounts from Regence and CHPW files, not one hospital's price.
- **Pharmacies can't be ranked.** Insurers don't publish usable pharmacy prices, so prices are national averages.
- **Drug lists** are read from each insurer's PDF (`druglists.py`). Where the PDF is unclear, the site says so instead of guessing. Molina hadn't posted 2027 when this was built, so its October 2026 list stands in.
- **Rows an SBC doesn't spell out** (often chiropractic, acupuncture, allergy) use the closest match. See `assumed` in `benefits.py`.

## How it's built

```
src/costcare/kingcounty/
  services.py   what people buy: plain-English services as bundles of billing codes
  benefits.py   cost sharing for every plan, transcribed from its SBC
  filings.py    premiums parsed from state PDFs
  registry.py   who and where (NPPES)
  prices.py     insurer files + registry -> price per clinic
  medicines.py  common medicines, generic and brand
  druglists.py  each insurer's drug list: tiers, prior authorization, step therapy
  drugs.py      prescription prices
  fetch.py      downloads; build.py writes site/data
site/engine.js  the benefits math (pure functions)
site/app.js     the interface
ingest/         Rust converter for multi-GB rate files
```

Insurers publish rates for services a clinic doesn't offer, such as an MRI price for a dermatologist. `prices.py` keeps a clinic only if its registered specialties fit the service and it has a real King County presence.

## Run it

```bash
python3 -m http.server 8000 --directory site      # view the site

cargo build --release --manifest-path ingest/Cargo.toml
uv run benefitpredict build-site                  # refresh data (about 8 GB of downloads, cached)
uv run benefitpredict refresh-pharmacies         # refresh only directories (about 7 GB, requires Poppler)
uv run benefitpredict build-site --pharmacies     # include directories in the full build
uv run benefitpredict build-site --skip-rates     # rebuild without re-ingesting rate files
uv run benefitpredict import-filings ./pdfs --year 2027  # re-read premiums from the state's PDFs

node --test tests/*.test.mjs
uv run --with pytest pytest
```

The rest of the `benefitpredict` CLI queries one provider or billing code directly.

Estimates only, provided as is with no warranty. Not insurance, medical, or legal advice, and not affiliated with any insurer or the state. See the [terms of use](site/terms.html).

## License

[MIT](LICENSE)

## Support

Made by [Timothy Crosley](https://timothycrosley.com). Want to support projects like this? Buy one of my educational games for kids at [pnw.kids](https://pnw.kids).

## Coverage guides

The drug list in `site/data/services.json` drives preapproval warnings. A missing flag does not establish unrestricted coverage. The bill estimator scopes manual tier changes to the plan, year and medicine. Annual comparisons use published tiers and check the priced medicine after any substitution.

`site/coverage.js` links to insurer pharmacy tools and preventive benefit booklets. Check the year, plan ID and service setting before adding a note. The diagnostic mammogram estimate assumes a covered in-network exam evaluating an abnormality under [Washington’s breast examination rules](https://app6.leg.wa.gov/rcw/default.aspx?cite=48.43.076). For HSA plans without verified no-charge language it uses ordinary imaging rules and displays a warning.

### Annual rewards

Comparison estimates exclude rewards by default. Opting in subtracts the estimated face value from each annual scenario before ranking, with a $0 floor. It leaves premiums, medical bills and subsidies unchanged. Review the insurer links and age rules in `site/rewards.js` when updating plan years. Some program pages are ongoing and may change during the year.

Only covered members count. The model assumes the two oldest Regence adults are the policyholder and partner, counts adults for Ambetter, and assumes eligibility for all age-appropriate CHPW screenings. Actual eligibility and redemption restrictions vary. A documented program without a clear amount gets a $100 estimate per eligible member. An unknown program contributes $0.

### Pharmacy directories

The comparison matches individual stores, independently of medical provider networks. Pharmacy filters are opt-in because an unverified store may participate. Always check drug-specific, specialty and supply rules.

**CHPW Cascade Select** publishes a pharmacy list. Both the [2026 directory](https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content/member/directory/2026/CHPW_CS_RX011_Pharmacy_Directory.pdf) and [2027 directory](https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content/member/directory/2027/CHPW_CS_RX011_Pharmacy_Directory.pdf) were updated November 2, 2026. They have the same 226 distinct King County listings after removing duplicate name/address rows. The star in each directory indicates 90-day supply availability. Confirm the exact prescription with the pharmacy.

**Ambetter** provides [machine-readable facility data](https://www.ambetterhealth.com/en/wa/json-file-directory/). The importer streams all facility files, keeps Washington pharmacies in the site's King County ZIP list, and matches each record's HIOS plan IDs and years to the local catalog. These listings include specialty, hospital, and mail-order pharmacies. They do not establish walk-in access or prices. Multiple NPIs can refer to one store. Directory rows are joined on ZIP with matching name and address, or matching phone and street. Review ambiguous suites and aliases manually.

**Kaiser** facility links in `src/costcare/kingcounty/pharmacies.py` identify locations to check. They don't count toward plan matches. Other insurers have lookup links in the guide.

### Monthly refresh

Run `uv run benefitpredict refresh-pharmacies` from the project root with Poppler's `pdftotext` available. Use `--out` for another site folder with existing plan and ZIP data. The command downloads both CHPW PDFs and the Ambetter facility files into temporary storage. It reads publication dates from the sources and replaces `site/data/pharmacies.json` only after validation.

The **Refresh pharmacy directories** workflow runs on the fifth of each month at 14:17 UTC on the default branch. You can also run it manually. Review the `pharmacy-directory` artifact and commit the updated JSON to include it in the next deployment. The workflow has read-only repository access. Kaiser facility links still require manual review.

If CHPW listings diverge across years, split the shared lookup before importing. Investigate older dates, missing files or plans, and location count drops over 10% before updating the baseline. Review the 90-day supply legend and aliases when directory layouts change.

The homepage shows the cost dataset build date from `meta.json`. Cached sources may be older. A pharmacy-only refresh changes only the pharmacy dates in the guide and the source notes.

### Supplemental pharmacy finders

The monthly workflow also produces a separate `pharmacy-finders` artifact. It uses public searches in [Regence](https://www.shop.regence.com/individual/pharmacy), [BridgeSpan’s Prime locator](https://www.bridgespanhealth.com/member/members/drug-list) and [UnitedHealthcare’s Marketplace locator](https://www.uhc.com/member-resources/pharmacy-benefits/aca-marketplace-plans), plus [Wellpoint's Washington Base West directory](https://www.wellpoint.com/pharmacy/rx-networks). Review changes before updating `site/data/pharmacy-finders.json`. The collection and matching commands are in `.github/workflows/refresh-pharmacies.yml`. Use an empty scratch directory. The collector's `--sample` option checks just Seattle for development.

These searches sample nearby stores. The app matches them to existing locations by NPI, ZIP and building number or by unambiguous street address and ZIP. A change to the saved store key drops the old match. Check the finder’s selected network and year when refreshing. On December 11, 2026, the Regence shopping finder used a 2026 Oregon code even after a Seattle ZIP and 2027 quote. These results only suggest stores to verify. The optional comparison filter includes them separately from plan-year listings. Premera, LifeWise and Molina have lookup links only.
