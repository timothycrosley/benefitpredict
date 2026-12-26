# CareSource Georgia exchange home health review

Reviewed December 25, 2026. The exact 2027 limited Gold variant covers conditional home health services. No 2027 price, institutional code assignment or agency territory follows from the benefit.

## Exact variant

The [Georgia Access plan file](https://georgiaaccess.gov/wp-content/uploads/sites/4/2026/11/PLAN-PUF_20261106095934_2027.csv) lists 60224GA0010002 variants 01, 02 and 03 on GAN001 and GAS001 for calendar 2027. The [limited SBC](https://www.caresource.com/documents/Marketplace-2027-GA-StandardGeorgia-GoldLimited-Basic-sum) page 1 prints 60224GA001000203, Core Gold HMO 1700 $20 LCS. Page 5 gives the following home benefit.

| Provider | 03 terms |
| --- | --- |
| Indian Health Care Provider | $0 copay |
| Other in-network | 25% coinsurance after deductible |
| Other out-of-network | No coverage in this row |

Combined home health and home infusion maximum of 120 visits annually. An agency visit up to two hours counts as one. Avoid the separate outpatient rehabilitation limit. The [standard schedule](https://www.caresource.com/documents/marketplace-2027-ga-standardgeorgia-gold-onex-basic-schedule.pdf#page=4) is 01. The [September 2026 archive](discovery-facilities.md) shares the 03 identifier. That agreement does not extend the rates into 2027 or into other products.

## Service and setting

The [2027 Georgia policy](https://www.caresource.com/documents/polmp-ga2027-evidence-of-coverage.pdf#page=32) page 32 defines an agency as a state-licensed facility responsible for home services supervised under a written plan prescribed and approved by the attending physician. Confirm licensing separately from taxonomy 251E00000X. [Pages 66–67](https://www.caresource.com/documents/polmp-ga2027-evidence-of-coverage.pdf#page=66) require medically necessary confinement and physical inability to obtain outpatient services. Delivery is at the member's residence. An agency office ZIP cannot establish service geography. Check network status, actual service area and employment or approved arrangements. Physician charges billed through the agency and manipulation therapy are excluded under this benefit.

The [2027 authorization list](https://www.caresource.com/documents/ga-exc-m-6302477-2027-ga-mp-pa-list.pdf#page=16) page 16 identifies the following home services. Page 17 also lists these treatments under outpatient care. Preserve assignment uncertainty when the rate lacks setting.

| Home discipline | Requested numbers requiring authorization |
| --- | --- |
| Physical and occupational | 97110, 97112, 97140, 97530 |
| Speech | 92507, 97140, 97530 |

The assessment and evaluation exception on page 16 is category-level. The table does not identify 97161, 97162, 97163 or 97165 individually. Keep 97140 subject to actual technique and exclusions. Authorization rules alone cannot establish reimbursement, units or billing class.

## Billing

The [Georgia Marketplace provider manual](https://www.caresource.com/documents/ga-marketplace-provider-manual.pdf#page=18) currently linked by the [issuer](https://www.caresource.com/ga/providers/tools-resources/provider-manual/marketplace/) carries December 2023 on PDF page 92. Use as historical guidance. PDF pages 18–19 describe facility CMS 1450 / UB-04 and institutional 837I with billing NPI and tax ID. Professional 837P separates billing and rendering NPIs. PDF pages 30–31 include agencies in organizational credentialing, with regulatory standing and accreditation reviewed every three years. These checks do not identify any particular agency as credentialed. No explicit 99497 or 99490 assignment found in that manual, the policy or authorization list. Hold family practice billing class, setting, billing identity and amount. The [reimbursement index](https://www.caresource.com/ga/providers/tools-resources/health-partner-policies/reimbursement-policies/marketplace/) supplied no Georgia exchange schedule resolving these questions.

Run `python -B -m scripts.discovery_ga_home` offline for pinned Georgia Access, SBC 03 and policy page checks. The small PDFs are in ignored build/discovery-ga-home. The manual, authorization list and 01 schedule were reviewed through public web pages only. Page numbers refer to PDF positions. No transfer from public-program rules.
