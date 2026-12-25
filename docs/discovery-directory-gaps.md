# 2027 directory IDs absent from current listings

Replayed December 25 on the immutable SQLite snapshot in
`staging/national-coverage/review-bzrm25or`. The index named
`directory_plan` covers all kinds of records in `directory_lead`.
Only the file kind `plan` specifically denotes an issuer plan file.

```sql
WITH missing AS (
    SELECT d.state, d.plan, max(f.kind = 'plan') AS issuer_plan
    FROM directory_lead d JOIN directory_file f USING(name)
    WHERE d.year = 2027 AND NOT EXISTS (
        SELECT 1 FROM current_basket b WHERE b.plan = d.plan
    )
    GROUP BY d.state, d.plan
)
SELECT state, count(*) AS absent, sum(issuer_plan) AS absent_plan_file,
       sum(plan IN (SELECT canonical_plan FROM current_basket)) AS aliases,
       sum(plan IN (SELECT plan FROM filing)) AS filings,
       sum(plan IN (SELECT plan FROM catalog WHERE year=2027)) AS in_catalog
FROM missing GROUP BY state ORDER BY state;
```

Of 1,241 distinct base IDs absent from the primary plan key, 700 across
27 states appear in a plan file. None of the 1,241 is in the 2027 catalog
under the missing ID or in the withdrawal table. This set may include
off-market, group, obsolete and duplicate records. Directory presence
alone cannot establish exchange eligibility.

## Filed subset

The 59 missing IDs also in `filing` divide into four sets.

- Six New Jersey and nine Nevada HIOS IDs already appear as
  `current_basket.canonical_plan`. Exclude these aliases.
- Twenty-four Maine Anthem IDs have preliminary exchange flag Both
  and names ending Off MP Twin. The 128 preliminary county links across
  MES003, MES005 and MES006 remain held. All nine Nevada aliases and
  the Maine group account for the entire 33-ID filed subset with a plan file.
- Eleven Regence Idaho HIOS IDs occur in three 2027 Cambia sources.
  Six ICON and five PREF filings agree in count with six ICON and five
  PREF local IDs. The inventory does not establish an individual mapping
  from a family name alone. Do not duplicate the local entries.
- Nine further filing IDs have no 2027 plan-file match. See below.

Fourteen Georgia UnitedHealthcare IDs outside the filed subset also match
the historical 2026 catalog. Their 2027 evidence is a pharmacy directory
and does not establish current offers.

## Nine filing leads without plan files

| HIOS | 2027 evidence in directory tables |
|---|---|
| 10243GA0010066, 10243GA0010067 | Clinicians |
| 22013UT2650017 | Clinicians, groups and facilities |
| 34762MO0590029, 94248KS0560020 | Pharmacies |
| 67926FL0010007 | Drug list and provider |
| 38246LA0010007, 17414NC0010012, 73107SC0010007 | Drug list |

The [Antidote Georgia plan JSON](https://api.antidotehealth.ai/antidote-plan-ga-2027.json)
retained separately at `build/discovery-antidote/ga.json` has SHA-256
`8abc257cc8cdb025cc75be706e37e929bdc2a1db24879e9807509f654ee1a54a`.
It contains 30 base IDs. Both Saver Bronze filings from URR-10243GA-2027-10
are absent. Their [clinician source](https://api.antidotehealth.ai/antidote-provider-ga-2027.json)
is recorded as `clinicians-7a33f993d4017412`. Neither has an issuer rate
route here. The 30 existing plans have 870 Georgia county listings.

Utah filing URR-22013UT-2027-10 includes 22013UT2650017 Bronze Basic 10K.
The [clinician](https://cms-machine-readable.cambiahealth.com/providers.json),
[group](https://cms-machine-readable.cambiahealth.com/group_providers.json)
and [facility](https://cms-machine-readable.cambiahealth.com/facility_providers.json)
directory leads list eight 2027 IDs for this issuer. The benefit library
has seven. Do not transfer the -01 evidence for Silver 6500 under
22013UT2630017 merely because the last four digits agree.

## Independent exchange plan checks

Compare the first 14 characters of PlanId across variants for the target
issuer and state. Both retained 2027 inputs were verified before review.

- [Georgia Access plan attributes](https://georgiaaccess.gov/wp-content/uploads/sites/4/2026/11/PLAN-PUF_20261106095934_2027.csv),
  SHA-256 `660976bbcc293f523ad4c9accaf076c8edfe32bcd6a5bf41b0691342e9336751`.
  The 30 distinct 10243GA base IDs coincide with the issuer file. Neither
  0066 nor 0067 occurs as a base plan.
- [CMS plan attributes](https://download.cms.gov/marketplace-puf/2027/plan-attributes-puf.zip),
  SHA-256 `25bee7b3122ebf9fb49c3b4eee6fbbf65e9c099785c4e019477ab71b363bdcd9`.
  Distinct base IDs count seven for 22013UT, fourteen for 34762MO and
  eight each for 94248KS, 67926FL, 38246LA, 17414NC and 73107SC.
  None of the seven target base IDs occurs in these records.

No exchange plan or county additions are supported. Absence does not
classify any of these nine as withdrawn or off-marketplace.
