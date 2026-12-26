# Antidote Health 2027 directory and disclosure review

Checked December 25, 2026. The [issuer transparency notice](https://www.antidotehealth.com/legal/transparency-in-coverage)
directs readers to [ClaimsBridge](https://antidote.mrf.claimsbridge.net/).
The [index](https://antidote.mrf.claimsbridge.net/Download.ashx?file=index.json)
dated December 24 names a **group** under EIN 341874064. The December 1
in-network files repeat that scope internally and provide a single
provider network label, Antidote. No individual exchange plan identifier
was established in the index or provider references.

## Directory comparisons

The [issuer provider page](https://www.antidotehealth.com/insurance/find-a-doctor)
describes 2027 tiers. Each issuer plan record lists TIERONE and TIERTWO.
Match the issuer's 14-character HIOS ID and year in each
`antidote-provider-<state>-2027.json` file. The table reports distinct
nonzero NPIs per on-exchange plan. Counts were identical within each
state. Each state ClaimsBridge ZIP's first 131,072 bytes covered all
provider references up to the in-network rates array.

| State and issuer plan source | On exchange | Tier one | Tier two | ClaimsBridge NPIs | Same plan NPIs in ClaimsBridge |
| --- | ---: | ---: | ---: | ---: | ---: |
| [10243GA001](https://api.antidotehealth.ai/antidote-plan-ga-2027.json) | 30 | 10,317 | 16 | 477 | 1 |
| [31981OH001](https://api.antidotehealth.ai/antidote-plan-oh-2027.json) | 28 | 15,274 | 1,474 | 527 | 18 |
| [11819TX003](https://api.antidotehealth.ai/antidote-plan-tx-2027.json) | 27 | 3,525 | 7,974 | 477 | 4 |
| [68445AZ001](https://api.antidotehealth.ai/antidote-plan-az-2027.json) | 28 | 4,509 | 0 | 2,027 | 1,577 |

The [Georgia](https://antidote.mrf.claimsbridge.net/Download.ashx?file=2026-12-01_AntidoteGA_in-Network-rates.json.zip)
and [Texas](https://antidote.mrf.claimsbridge.net/Download.ashx?file=2026-12-01_AntidoteTX_in-Network-rates.json.zip)
ZIPs contain **identical JSON**. SHA-256 for both 236,284,032-byte members
is `e346623f561e7f143f683cc8bc776c7ea15fb83fa3e8d2b35fe24aa7656a5d7a`.
Both overlap 355 Arizona directory NPIs. The same 355 count appears for
Ohio versus Arizona. Overlap alone cannot identify coverage or state.
Hold all 113 existing on-exchange plans and their 2,868 county listings
for prices. Two Georgia and eight Arizona filed plans absent from the
issuer directory are excluded. These checks do not validate benefits or
availability for those filings.

## SBC corrections and separate off-exchange leads

Ohio and Arizona each have four 2027 plan-directory rows whose summary
URLs point to another plan. The PDF identifier, coverage dates and metal
on page one agree with the URL filename and the issuer's filing for the
**document** ID. Use suffix 0010 for Bronze Standard, 0020 for Silver
Standard, 0030 for Gold Standard and 0050 for Catastrophic Standard,
each with variant 01. The report retains the issuer's mismatched field
as `rejected_summary_url` and verifies each of the eight corrected
`sbc` values against retained PDFs. These documents already existed
in the December 20 cache. The correction applies to references.

The Texas plan file also names 16 distinct off-exchange 2027 plan IDs,
variant 00, absent in the coordinator's catalog and filings when checked.
All 16 SBC links returned a PDF content type and HTTP 200 to HEAD.
Sampled [Silver Essential](https://antidotehealth.com/assets/docs/27/m-27-tx-en-ifp-sbc-11819TX0030090-00-s-essential--off.pdf)
and [Bronze Elite with dental](https://antidotehealth.com/assets/docs/27/m-27-tx-en-ifp-sbc-11819TX0030211-00-b-elite-d-off.pdf)
PDFs also confirmed HIOS ID, variant, metal and calendar year. No counties,
premiums, prices or marketplace credit assigned to these leads.

## Offline verification

Use the ignored discovery files and the existing read-only parity20
inputs. Requires pdftotext. The output retains source URLs, SHA-256
digests, `marketplace` and `off_exchange` maps keyed by HIOS ID, and a
separate list of filings missing plan evidence. The four provider
directories were already on disk. The default command uses pinned
aggregate overlap counts from a single streaming check. Optional
`--scan` recomputes them with ijson and checks the digest.

```sh
python -B -m scripts.discovery_antidote build/discovery-antidote \
    $BP_REFERENCE_BUILD/parity20 \
    > build/discovery-antidote/review.json
python -B -m unittest tests.test_discovery_antidote
```
