# Georgia Oscar network evidence, December 25, 2026

The [Georgia Access public files](https://georgiaaccess.gov/public-use-files/) link plan ID, network, service area and ZIP scope. The [network file](https://georgiaaccess.gov/wp-content/uploads/sites/4/2026/11/NTWRK-PUF_20261001161630_2027.csv) supplies each 2027 Oscar search network ID. [Oscar forms](https://www.hioscar.com/forms/2027/ga) independently confirm 62 on-exchange SBC URLs and plan titles after HTML and accent normalization. Product 58081GA001 alone is ambiguous.

| Network ID | Network and service area | 2027 individual designs | Counties | Plan-county listings |
| --- | --- | ---: | --- | ---: |
| 063 | GAN002 Guided Care, Select with Gwinnett Clinic, GAS002 | 21 | 3 partial | 63 |
| 065 | GAN001 HMO Open Access, GAS001 | 24 | 86 whole, 6 partial | 2,208 |
| 082 | GAN003 Premier Access, GAS004 | 17 | 6 whole, 10 partial | 272 |

The [December 2026 index](https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/20261201_oscar_index.json) contains medical files 063 and 065 for this product. Their labels are HMO and HMO Non-Gatekept. All base designs report no specialist referral requirement. Preserve the explicit network ID and year. A referral rule cannot identify the network. No 082 medical route was found for this product. Leave Premier separate. No new direct prices.

## Geographic checks

Select has 14 county-ZIP combinations. Barrow 13013 includes only 30680. DeKalb 13089 includes only 30084. Gwinnett 13135 includes 30019, 30024, 30044, 30045, 30046, 30047, 30052, 30078, 30092, 30096, 30097 and 30518. Twelve of these 14 combinations overlap with Open Access. The two Select-only combinations compared with Open Access are 13013/30680 and 13135/30045.

Read review.json by plans[HIOS].network_tag → routes[tag].counties[FIPS]. An absent county is excluded, an empty list is the entire county, and a populated list contains allowed ZIPs only. The [state service-area file](https://georgiaaccess.gov/wp-content/uploads/sites/4/2026/11/SA-PUF_20261001161627_2027.csv) defines member eligibility. Never infer a provider county or location from this list.

The [2027 issuer network overview](https://cdn.sanity.io/files/jnbz686p/hioscar_production/f81da6fee5b1c44967a0f93917244bef8028484d.pdf) distinguishes the three networks. The review retains page, vertical position, label and checked network IDs from pages 2–9. Among 68 entries, 68 show Open Access, 10 Select and 20 Premier. Page 5 visually confirms Northside Hospital Duluth and Northside Hospital Gwinnett show Open Access only. Hospital entries do not establish NPI, billing identity or clinician affiliation.

## Tier and clinic exceptions

All 258 plan variants carry the multiple-tier flag and a 44%/56% utilization split. Among 17,286 [state benefit rows](https://georgiaaccess.gov/wp-content/uploads/sites/4/2026/10/BENCS-PUF_20261001161616_2027-1.csv), every substantive second-tier copay or coinsurance is for generic drugs. The [on-exchange policy](https://d3ul0st9g52g6o.cloudfront.net/2027/GA/eoc/GA_IVLStandard_OnEx_2027.pdf) also discusses formulary tiers. A PREFERRED directory entry alone cannot assign medical cost sharing.

All 21 Select -01 designs mention in-person Gwinnett Clinic primary care exceptions. Twenty state rows also mention specialist exceptions. The [0139-01 SBC, page 2](https://d3ul0st9g52g6o.cloudfront.net/2027/GA/sbc/2027_58081GA001013901.pdf) explicitly adds full coverage of in-person Gwinnett Clinic specialist visits alongside diabetes-related exceptions omitted in part from the state row. Hold member liability pending provider and visit confirmation. Preserve the state and issuer wording separately.

## Replay

After required volume checks, use the retained Georgia state sources and issuer files in build/discovery-ga-oscar. The verifier reads public plan and benefit records only. It does not read membership, rates, or provider directories. Inputs are digest-pinned. Output remains private.

```sh
OPENBLAS_NUM_THREADS=1 python -B -m scripts.discovery_ga_oscar | sha256sum
python -B -m unittest tests.test_discovery_ga_oscar
```

Expected SHA-256 is d00fb974d638e52cfd687ce376ec8abee8247e1ce4f61b0f07042d38e39a242f.
