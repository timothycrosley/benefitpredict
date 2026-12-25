# Centene S9083 research, December 25, 2026

Hold all findings. The five-state facility and group directory subset has 8,086 rows from prior gap research. It contains no explicit urgent care designation in the role fields. A business name does not settle the service setting. All name-matched sites below are in split ZIPs.

| State | Directory NPIs linked to S9083 | Directory rows also matching organization name, exchange label and POS 20 |
| --- | ---: | ---: |
| IN | 4 | 1, rural health clinic |
| TN | 33 | 38 |
| KS, MO and MS | 0 | 0 |

## Wilson County candidate

Tennessee 70111 lists Crossroads Urgent Care PLLC, organization NPI 1366644361, at 4024 N Mount Juliet Rd, Mount Juliet 37122. Group directory part 3 row 2149 updated December 11 has 19 preferred plan IDs for 2027. The [Wilson County street file](https://www2.census.gov/geo/tiger/TIGER2025/ADDRFEAT/tl_2025_47189_addrfeat.zip) matches TLID 89695117, left side even 4000–4110. [Land face](https://www2.census.gov/geo/tiger/TIGER2025/FACES/tl_2025_47189_faces.zip) 224094026 corroborates county 47189 and 37122. The other two ZIP counties yielded no competing range. No suite on this entry.

December 2 panel 6ed94c9e980384f0335c95504b0e4710a3dd1d9d9bd2f0e12b4c5b556feacdfc uses provider group 3172 and rate group 17253. Labels are Exchange Solutions and Exchange TN. S9083 is professional outpatient, FFS negotiated, no modifiers and POS 20 only. December 31, 9999 is a sentinel. No effective 2027 assignment follows. Across the panel the NPI has one normalized EIN and name. That EIN maps to two business names and 50 provider groups. Four groups carry this code at one amount, including the peer name Ascension Saint Thomas Urgent Care. Check actual site-specific billing independently. Never add parallel visit codes to this amount.

Of the seven Crossroads directory locations, Tullahoma, Cookeville and Dayton also have separate rural health facility listings at the street and suite key. Murfreesboro and Hermitage have candidate ranges outside Wilson. No transfer across sites. AFC Physicians of TN at 355 Pleasant Grove Rd also matches Wilson, with conflicting suite detail. Keep it separate.

## Offline validation

Use the existing ignored build/discovery-census/centene-acute extracts. The provider projection in scripts/discovery_centene_acute.py is a one-time bounded scan. Do not rerun over the existing output. Its per-state billing keys are local only. Masked peer counts are source row counts. The validity indicator checks EIN format only. Source provider hashes are declared from pinned typed manifests, without a second provider scan.

Run `python -B -m scripts.discovery_centene_urgent_ranges` to recheck projected providers, full retained S9083 terms, directory and Census. Original ranges.json SHA256 345bf61cbcd280fb3fd9fdbe12ff906d2163973b663469f21a00dc3ae41d9e6e. The smaller urgent.json omits range and full billing-group checks. Keep these private files separate from pricing and eligibility.

## Tennessee organization taxonomy

In the retained staging/national-providers-20261220/registry.parquet, project npi, state, kind and tax with state TN and kind 2. The lookup used only those columns and the organization IDs below. Crossroads Urgent Care PLLC 1366644361 lists 207Q00000X, 261QP2300X, 261QU0200X, 363A00000X, 363L00000X and 363LF0000X. The urgent care taxonomy supports an organizational role but cannot assign it to Wilson or identify the location billed.

AFC Physicians of TN 1114234523 lists 208D00000X, 261QP2300X and 261QU0200X. Urgent Care Enterprise 1477087658 lists only 261QU0200X, but the Murfreesboro range falls outside Wilson. Crossroads Medical Group 1073539607 lists only 261Q00000X. The other organizations at Tullahoma 1306579008, Cookeville 1114650819 and Dayton 1326771023 list both 261QR1300X and 261QU0200X. Keep the rural health conflicts. This lookup was separate from the replay script.
