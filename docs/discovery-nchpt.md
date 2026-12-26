# North Carolina hospital disclosure checks

Reviewed December 25, 2026. Run `python -B -m scripts.discovery_nchpt` with the
pinned [11512 plan review](discovery-nc.md) and private evidence in
`build/discovery-nchpt`. Keep samples and source descriptions private.
The output gives exact byte ranges, SHA-256 digests and ETags. Five
65,536-byte prefixes and 32 interior 8,192-byte samples all returned HTTP
206. Nothing here establishes the contents of unexamined portions.

[Atrium's 2027 individual marketplace page](https://atriumhealth.org/for-patients-visitors/open-enrollment/individual-market)
lists Blue Care and Blue Local with Atrium. [CaroMont's 2027 list](https://caromonthealth.org/patients-visitors/insurance/)
includes Blue Care HMO and excludes Blue Local in North Carolina. The
presence of a plan for sale in Gaston County cannot establish CaroMont
participation. These system pages do not identify individual HIOS IDs.

The [Wilkes disclosure index](https://www.wakehealth.edu/cms-hpt.txt)
links a single-location hospital file dated November 2, 2026. NPI
1881614071 and the North Wilkesboro street match its Wilkes facility
header. Seven interior samples contain 169 complete Blue Local Individual
rows. All are inpatient facility terms calculated as 55.40 percent of
billed charges with zero reported count. There is no positive usage
evidence or unconditional negotiated amount. No outpatient terms with
this label appeared in the samples. Keep the county and network as
context only, including 11512NC0410101.

The [Lincoln and Cleveland index](https://atriumhealth.org/cms-hpt.txt)
links separate files. Lincoln's sampled outpatient rows identify generic
HMO-PPO or Local Group Commercial. Neither supports an individual Blue
Care or Blue Local attribution. Cleveland includes Kings Mountain under
one file. [Gastonia](https://caromonthealth.org/cms-hpt.txt) showed Blue
Value in a sampled segment. [Ballantyne](https://www.novanthealth.org/cms-hpt.txt)
has six BlueCare labels in the prefix and all belong to BCBSFL. None of
these samples establishes prices for 11512NC0410130 or Blue Care. No
rates were added.
