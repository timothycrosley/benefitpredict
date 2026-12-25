# Aspirus Signature scope for Wisconsin

Reviewed December 25, 2026 from indexed public results and small retained inventory queries. No source documents were downloaded for this review. These are corroborating references, with no new pricing, participation, availability or ZIP credit. No refreshed file digests are claimed.

## On-exchange identifiers

The issuer's indexed 2027 [HMO table](https://aspirushealthplan.com/insurance/TwentySevenPlanInformationIndHMO) and [POS table](https://www.aspirushealthplan.com/insurance/TwentySevenPlanInformationIndPOS) distinguish on-marketplace rows from off-marketplace rows. The table below gives the base SBC identifier and a compact design description. The coverage document column can show a corresponding -00 identifier even when the SBC is -01. Select the on-marketplace section and keep the suffix and document type. Do not join on marketing name or use a -00 contract alone as evidence of an offer.

| Base SBC | Design |
| --- | --- |
| 86584WI0010001-01 | HMO Silver 6600 |
| 86584WI0010007-01 | HMO Gold 2700 |
| 86584WI0010008-01 | HMO Catastrophic 12000, three free PCP visits |
| 86584WI0010009-01 | HMO Bronze 11750 |
| 86584WI0010011-01 | HMO Bronze 7500 |
| 86584WI0010012-01 | HMO Silver 6400 |
| 86584WI0010013-01 | HMO HDHP Silver 5900 |
| 86584WI0010015-01 | HMO Gold 2500 |
| 86584WI0010016-01 | HMO Bronze, zero medical deductible |
| 86584WI0020001-01 | POS Silver 6400 |
| 86584WI0020003-01 | POS Bronze 8500 |
| 86584WI0020005-01 | POS Bronze 7500 |

Indexed issuer SBC URLs explicitly include [0010001-01](https://aspirushealthplan.com/aspirus/SBCs/2027/86584WI0010001-01.pdf), [0010007-01](https://aspirushealthplan.com/aspirus/SBCs/2027/86584WI0010007-01.pdf) and [0010012-01](https://aspirushealthplan.com/aspirus/SBCs/2027/86584WI0010012-01.pdf). Search results expose identifiers without all target URLs. The [brochure carrying 0020003-01](https://aspirushealthplan.com/aspirus/brochures/2027/86584WI0020003-01.pdf) contains multiple HMO and POS designs. Its filename alone cannot determine scope.

## Sales geography and network

The [individual Signature sheet](https://www.aspirushealthplan.com/webdocs/30010-AHP-Signature-Network-Tipsht_Ind.pdf) identifies the following individual sales counties. The indexed passage alone does not date that list to a specific plan year. All 12 Wisconsin identifiers above have exactly the same 20 counties in the retained 2027 inventory.

| FIPS | County | FIPS | County |
| --- | --- | --- | --- |
| 55001 | Adams | 55077 | Marquette |
| 55019 | Clark | 55085 | Oneida |
| 55021 | Columbia | 55097 | Portage |
| 55037 | Florence | 55099 | Price |
| 55041 | Forest | 55111 | Sauk |
| 55051 | Iron | 55115 | Shawano |
| 55057 | Juneau | 55119 | Taylor |
| 55067 | Langlade | 55125 | Vilas |
| 55069 | Lincoln | 55137 | Waushara |
| 55073 | Marathon | 55141 | Wood |

The [individual enrollment page](https://aspirushealthplan.com/individual/) describes Signature in-network access in 50 Wisconsin counties. That measures access to care. Hospitals named in Michigan or elsewhere do not add sales counties. This review establishes no partial ZIP boundaries.

The read-only inventory at `/mnt/benefitpredict/reports/national-discovery/inventory.sqlite` had 240 Wisconsin rows with offering.name = Signature and a null internal network key. All had zero services. There were no WI 86584 rows in official_supply at this snapshot. The tracked `scripts/national_groups.txt` references a 2027 ASPIRUSSIGN provider file. A filename cannot establish plan membership, TIN participation or a unique rate index route.

```sql
SELECT state, issuer, plan, name, network, COUNT(DISTINCT county), SUM(services)
FROM offering
WHERE (state='WI' AND issuer='86584') OR (state='MN' AND issuer='19541')
GROUP BY state, issuer, plan, name, network ORDER BY plan;
```

## Legal entity and administration

[Wisconsin OCI](https://oci.wi.gov/Pages/Consumers/Comprehensive-Health-Rates-for-2027.aspx) and [Minnesota Commerce](https://www.commerce.mn.gov/commerce/insurance/health/consumer-protections/rates/approved/2027/) both list Aspirus Health Plan, Inc. Wisconsin OCI [identifies the Wisconsin domestic insurer](https://oci.wi.gov/Documents/Companies/AcqAspirusHPFormA.pdf#page=2). Minnesota reports a new issuer in 2027. Shared legal naming does not establish a common disclosure route. There was no independently verified shared EIN or NAIC join in this review. Minnesota's 19541MN001 uses Aspirus Autograph Network in the retained inventory, 12 designs across Carlton, Cook, Itasca, Lake and St. Louis. Keep its [individual table](https://aspirushealthplan.com/insuranceMN/TwentySevenPlanInformationIndHMO) separate.

[OCI's historical examination, pages 9–10](https://oci.wi.gov/Documents/Companies/FinAspirusAriseHealth.pdf#page=9) describes WPS management through 2020 and a PreferredOne arrangement from 2021 through 2024 with conditional two-year renewals. The [issuer privacy policy](https://aspirushealthplan.com/insurance/PrivacyPolicy/) also names PreferredOne Administrative Services. Neither establishes a 2027 Signature rate publisher. The [legacy PreferredOne bulletin](https://p1.aspirushealthplan.com/provider-newsletters/Sept-2023/) describes termination of PreferredOne network contracts from January 2024. Treat it as specific to that network. A [provider tip sheet](https://www.aspirushealthplan.com/webdocs/60041-AHP-Provider-Tipsheet.pdf#page=1) lists claims routing identifier 41147, while [clearinghouse guidance](https://p1.aspirushealthplan.com/providers/edi.aspx) explains that identifiers vary. Neither is a plan-level HIOS key. No alternate administrator was independently tied to these Wisconsin products for 2027.

## Retained CMS machine-readable directory and plan links

This supplement uses previously retained December 20 metadata from `/mnt/benefitpredict/raw/parity20/` and the separate parity20 manifest. The [CMS MR-PUF dictionary](https://www.cms.gov/files/document/machinereadable-datadictionary-py27.pdf) describes issuer directory, plan and formulary links. Keep them separate from negotiated prices.

The retained [Aspirus index](https://www.aspirushealthplan.com/group-individual/files/json/index.json), file `mr86584WI-0ace7a3ebeeea707`, SHA-256 `f48cd744baedd3dee9427bbd6bc7f19f07d3d2d4d695e55733401a5505031f68`, gives two provider routes, two drug routes and 2021 through 2027 plan files. Neither provider URL identifies ASPIRUSAUTO.

| Retained file | Evidence | SHA-256 |
| --- | --- | --- |
| `plan-f28b2663e159becd` | [2027 plans](https://www.aspirushealthplan.com/group-individual/files/json/plans-2027.json), 59,103 bytes | `11c2777da5469c73dbe24243f32847d639324c4cbd1e3ef674f2f33e37693a4d` |
| `provider-e1f91db6c85c0928` | [Signature 2027](https://www.aspirushealthplan.com/group-individual/files/json/providers-ASPIRUSSIGN-2027.json), 92,751,701 bytes | `103452cc9638288733f33667a19b358a29983a614df1c42a229eed21bba25811` |
| `provider-03b586ac964746df` | [Signature unversioned](https://www.aspirushealthplan.com/group-individual/files/json/providers-ASPIRUSSIGN.json), 93,476,700 bytes | `6e2db10b04615b03dbeaaf526618903afa9ba5ffdd325209567154c402fc6a3d` |

The index and plan hashes were recomputed locally. Provider hashes are manifest values. Only the first record of the 2027 provider file was sampled. It names ASPIRUSSIGN for all 12 Wisconsin plan IDs with 2027 among their years. Eight additional entries omit 2027. The sample carries a February 29, 2024 update date. A year in a plan array cannot establish current participation by itself. No conclusion follows about remaining records.

The complete Wisconsin plan JSON lists 48 distinct summary URLs dated September 9, 2026 in records for 2027. Twelve -01 URLs have the format `https://www.aspirushealthplan.com/group-individual/files/sbcs/2027/{plan_id}-01.pdf`. Their plan IDs exactly match the 12 retained offering identifiers above. All 48 network entries use PARTICIPATING-PROVIDERS. ASPIRUSSIGN appears in the sampled provider record, so keep these two labels in their separate source fields.

## Minnesota network and service distinction

The indexed [2027 MNsure network page](https://www.mnsure.org/shop-compare/networks/aspirus-networks.jsp) places the 12 individual designs under Autograph and names the five counties Carlton 27017, Cook 27031, Itasca 27061, Lake 27075 and Saint Louis 27137. The page identifies plans by title. The [issuer plan table](https://aspirushealthplan.com/insuranceMN/TwentySevenPlanInformationIndHMO) and the retained official supply table provide the HIOS identifiers. In ascending order the 19541MN001 suffixes are 0001, 0002, 0003, 0004, 0007, 0008, 0009, 0011, 0012, 0013, 0015 and 0016. The inventory has five rows per identifier. ZIP status remains unverified. No Wisconsin POS route transfers to this product.

The [issuer's Minnesota enrollment page](https://aspirushealthplan.com/individualMN/) retained in `raw/national-coverage/mn2027aspirus/index.html` links ASPIRUSAUTO at line 497, the [Autograph network sheet](https://aspirushealthplan.com/webdocs/90012-AHP-Autograph-Network-Tipsht-Ind.pdf) and [network adequacy waiver information](https://aspirushealthplan.com/webdocs/90053-MN-AHP-Network-Adequacy-Waiver.pdf). The waiver contents were not reviewed. All 12 Minnesota plans have the same issuer search destination in official_resource. The indexed [Autograph search description](https://p1.aspirushealthplan.com/find-a-doctor/find-a-doctor.aspx?Network=ASPIRUSAUTO) limits First Health for individual products to emergency care. A First Health match alone cannot support office services.

Indexed static directories show [Autograph](https://p1.aspirushealthplan.com/shared/Aspirus/ProviderDirectory/Autograph.pdf) as of November 19, 2026 and [Signature](https://p1.aspirushealthplan.com/shared/aspirus/ProviderDirectory/Signature.pdf) as of November 23, 2026. These are network-level leads. No portal session, provider query or external download was performed. No separate Minnesota CMS JSON roster was established.

## Dated drug references

The 48 Wisconsin plan records have blank formulary URLs. Each includes one PREFERRED-GENERIC entry with mail-order and cost-sharing fields. No formulary identifier or drug code appears in that object. These records cannot establish a full tier list or drug coverage.

The index links [JSON_Drugs_ASPIRUS_hix](https://www.aspirushealthplan.com/group-individual/files/json/JSON_Drugs_ASPIRUS_hix.json) and [XNVAHX_drugs](https://www.aspirushealthplan.com/group-individual/files/json/XNVAHX_drugs.json) without dates in their URLs. The earlier manifest marks the second as missing eligible plan links. Neither prior cache entry carried a SHA-256 in that manifest. No drug rows were reviewed. The manifest also identifies [AspirusDrugFormulary2027.PDF](https://www.aspirushealthplan.com/aspirus/Formularies/AspirusDrugFormulary2027.PDF), file `sbc-d59596e75aea8617`, SHA-256 `2ff8b42199e0dee4ff486edca064a5ed134a1e2fb5b6969f27bbb9c9e419932c`. Its filename gives a year without plan-specific attribution.

Minnesota official_resource points to the issuer's [2027 exchange comprehensive list, v12](https://aspirushealthplan.com/webdocs/2027_Aspirus_Health_Exchange_Comprehensive_PDF_24180_v12_11132026.pdf), with November 13, 2026 in the filename. Eleven rows have issuer-list status and one additionally flags a different SBC index. The original missing-file entries remain separate. No new drug or price credit is claimed.
