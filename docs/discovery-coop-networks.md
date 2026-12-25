# Mountain Health CO-OP 2027 network checks

The [December 2, 2026 index](https://mrf.mmsanalytics.com/talon-mrf-generation/tocs/spyglass/mountain-health-co-op/2026-12-02_mountain-health-co-op_master_index.json)
is represented by SHA-256
`20c2469fe43cfbe3d985394e4c6264d23a4afc1b7b70a89dec920fd33835bc10`
in `build/market-links.json`, SHA-256
`7c90b80f744cfe415d7ab8be98b3ffcb82467caea963788fdecda141e8b937f1`.
Use individual HIOS rows only and deduplicate base IDs before counting
zero-service county entries from matched. The inventory snapshot is
`review-szr868bk`. No rate files were opened.

| Base prefix | Distinct matched plans | Empty pairs | Empty pairs with indexed 01 | URL sets |
| --- | ---: | ---: | ---: | --- |
| 32225MT009 Peak PPO | 7 | 119 | 119 | 88a7b60e (453), 726af2fa (470) |
| 32225MT015 Rocky Mountain | 5 | 5 | 4 | d8460993 (28) |
| 38128ID010 Link | 6 | 24 | 24 | b48d355f (69) |
| 38128ID016 Access | 5 | 5 | 5 | ca203129 (39) |

The 153 empty pairs include one under 32225MT0150008, which is labeled
exact in current_basket but appears only as 32225MT015000806 in this
index. The issuer's [2027 silver summary](https://mountainhealth.coop/wp-content/uploads/plans/2027/Montana/Individual/Rocky-Mountain/2027_ROCKY_MOUNTAIN_PPO_SILVER_SBC.pdf)
is recorded for variant 01 in library_design. A 06-only route does not
independently validate variant 01. Recheck the three populated counties
under the same base before using this index as proof. The other Rocky
Mountain plan 32225MT0150007 has a network-name match only and one
additional empty pair outside the 153.

All 453 Peak URL hashes occur in the larger set. For endings 0005,
0011 and 0012, both sets occur across variants. The standard 01 version
of 0005 uses the smaller set, while 0011 and 0012 use the larger set.
Only the 453 common links span all observed variants of each of these
three bases. The metadata does not prove individual provider participation
or a rate at a particular location.

## Network geography

The [September 2026 provider bulletin](https://mountainhealth.coop/september-2026-provider-newsletter/)
distinguishes the 2027 Montana and Idaho products. Montana replaces Plus
with [Peak PPO statewide](https://mountainhealth.coop/montana-peak-network-2027/).
The 17 empty Peak counties are 30001, 30017, 30019, 30021, 30025,
30037, 30041, 30045, 30055, 30059, 30065, 30069, 30079, 30085,
30095, 30103 and 30109. [Rocky Mountain](https://mountainhealth.coop/montana-rocky-mountain-network-2027/)
explicitly includes Musselshell (30065), the sole gap, along with Carbon,
Sweet Grass and Yellowstone. Its Billings hospital example supplies no
service proof in Musselshell.

Idaho discontinues Peak / Engage and retains two narrow networks.
[Link](https://mountainhealth.coop/idaho-link-network-2027/) associates
St. Luke's with the network and explicitly lists Cassia, Gem, Jerome
and Lincoln, all four empty counties. [Access](https://mountainhealth.coop/idaho-access-network-2027/)
associates Saint Alphonsus with the network and lists Gem, its sole gap.
No particular site, billing entity or price was inferred.

**Minidoka exception.** Outside these empty listings, the 2027 Link sales
page names 17 counties and omits Minidoka (16067). The issuer's
[general directory](https://mountainhealth.coop/find-a-doctor/) includes
Minidoka in an 18-county list matching current_basket, but it also discusses
prior offerings. Verify all six Minidoka Link listings against dated
exchange records before changing geography. Omission alone is inconclusive.
