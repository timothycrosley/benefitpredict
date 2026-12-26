# Ohio and Georgia emergency street review

This retained-only screen yields one Ohio research lead and no new price credit. No independent clinician billing corroboration or raw disclosure verification is claimed.

Run `python -B -m scripts.discovery_ed_registry` for aggregate results under the coordinated retained read limits. The directory is a private 2027 PREFERRED individual subset, observed December 11, 2026. The geographic reference is [CMS Hospital General Information](https://data.cms.gov/provider-data/dataset/xubh-q36u) with Emergency Services Yes. Require one matching hospital identifier across all matching street aliases within the same state, ZIP and normalized city. The address must start with a number. This can miss alternate streets, secondary facilities and address variants.

The initial professional outpatient unmodified POS 23 screen checks 99282 through 99285 on groups previously observed for other services. Accepting directory records must match the NPI, plan, city, ZIP, date and shard with blank suite. Of 35 Georgia Premier and 34 Ohio clinician leads, 18 and 30 remained after checking CMS county agreement and requiring a unique street and suite per NPI, plan, city and ZIP. These cover 13 and 17 hospital identifiers. All 48 registry localities agreed. Four Georgia and one Ohio clinician had further plan address alternatives. Only one Ohio clinician had taxonomy 207P00000X and the single address and CCN checks also passed. The registry has no street column or primary-specialty flag. Its county uses postal geography. County agreement is therefore dependent on that geography.

## Ohio billing review

`python -B -m scripts.discovery_ed_oh` creates an exclusive private output directory `build/discovery-va-consumer/oh-ed` and refuses reuse. The OH-only run uses size guards for the state-filtered registry and addresses. The broader registry run verifies the complete address digest. Both runs pin the CMS file. The Ohio projection verifies provider and term hashes and groups competitors on each of the candidate's billing identifiers. No tax numbers are written. The business name consistency test checks internal agreement only.

| Code | Provider groups | Schedules | Amounts | Status |
| --- | ---: | ---: | ---: | --- |
| 99282 | 1 | 1 | 1 | Alternate group only, held |
| 99283 | 2 | 2 | 2 | Conflict |
| 99284 | 7 | 7 | 5 | Conflict |
| 99285 | 5 | 5 | 4 | Conflict |

The site rows arise solely from a 99285 group overlapping earlier service evidence, across 19 plans in one county. The clinician has 117 groups under three billing identities. The 99282 group appears only in the expanded review. Its billing identity needs separate exact clinician, emergency role, address, suite and independent organization evidence, along with source terms, plan and network confirmation. The other group's billing identity cannot be transferred. CMS street agreement does not establish facility network participation.

Private projection SHA-256 values follow.

- `site.parquet` — `b36d5002580c254c68bab5a8a4c5303836487666b8d5e4e9d28fde8e5748f234`
- `peers.parquet` — `e94519ad267d4e53c57b69a8fbd0cc271607618141f5a471d021f2bec01ea13f`

`python -B -m unittest tests.test_discovery_ed_registry tests.test_discovery_centene_ed` checks synthetic roster, registry and rate conflicts.

## Arkansas and Alabama specialty selection

`python -B -m scripts.discovery_ed_ar_al` reuses the directory and CMS comparison with state-filtered reads. It pins the directory manifest and checks the directory and registry file sizes. It refuses to overwrite an existing private projection. The initial scan covered professional POS 23 terms on groups previously observed for other services. Arkansas had 11 clinicians at seven emergency-capable hospitals across six counties and Alabama had six at six hospitals across four counties. All matched registry city, state, postal code and county. Two Arkansas clinicians had other plan addresses. One Arkansas clinician and no Alabama clinician had a 207P taxonomy. The Arkansas match included 207P00000X, had a single address and hospital, and connected to 15 plan–county pairs. The other-service subset showed 2, 2, 3 and 1 groups for 99282 through 99285 respectively.

These are selected leads. A provider who appears only on emergency service groups cannot enter this screen. Earlier panels selected office and other service roles. Exact taxonomy 207P00000X may also omit clinicians with emergency subspecialties, differently classified physicians, nurse practitioners and physician assistants. The registry lists all available taxonomy codes without confirming a primary role, training or actual service at that location. The lack of an Alabama match cannot establish lack of provider availability.

A professional POS 23 term and individual preferred directory evidence apply to the clinician. A CMS hospital match indicates that emergency services exist on the street, without establishing that the clinician works in the emergency department or that the hospital participates in the plan. A facility fee needs separate facility participation, billing and terms evidence. No professional or facility price is credited.

The private output `build/discovery-va-consumer/ar-al-professional.parquet` has SHA-256 `2b19a292ac7cefa93470f3508425a31d1828aecc483708f9e0d0eef7c108d683`.

## Arkansas billing conflicts

Run `python -B -m scripts.discovery_ed_ar_peers` once with the private site projection. It verifies the state source and projects every row sharing a billing identifier with the candidate, replacing those identifiers with private ordinal keys. The clinician links to 141 provider groups under four billing identities. Across all potentially applicable unmodified professional terms, the competing group counts for 99282, 99283, 99284 and 99285 were 12, 9, 13 and 6. The respective distinct amount counts were 7, 7, 7 and 4. All four codes remain held. The single 99285 group in the earlier screen cannot establish a unique amount. No DAC records were accessed.

The private file `build/discovery-va-consumer/ar-peers.parquet` has SHA-256 `422be0ccbf806e17b46f70a7a4cdcb860a409efacb1f5e93e5c83bd621b6bf4a`.
