# Harvard Pilgrim New Hampshire provider directory

The 1,348-byte retained index `raw/parity20/mr59025NH-eb15f9ffbd65dba3`
has verified SHA-256 `3008ff76f7f22e7c09e4362bf7d919bb6b8802bcb6083deb10731feff8136a03`.
All nine entries in provider_urls share the public path
`https://www.harvardpilgrim.org/cmsjson/rest/providers.json`.
Preserve the original strings privately. The shared path alone cannot identify a page.

For each original URL in the index, take the page number supplied by the
issuer and independently hash the entire original URL as UTF-8 with SHA-256.
Prefix the first 16 lowercase hex characters with `provider-`. In the
immutable `review-bzrm25or/inventory.sqlite` snapshot, require an exact
directory_file name and path basename, provider kind and public path match.
Pages 1 through 9 occur once each and account for every directory_file row
for this URL. All reported file digests are distinct.

| Page | Filename | Records | SHA-256 recorded in directory_file |
|---:|---|---:|---|
| 1 | `provider-05230d1d673f07c7` | 5,000 | `415c8bf335c286e6bca1cb037f301362e36efb848593e715c846541f582812be` |
| 2 | `provider-d1696d6b42b36cb9` | 5,000 | `2aca8afccf03dec3d213b68fe6d3217d5f2a2a636771debc79da45b179b2ff59` |
| 3 | `provider-69cf7c5250dad02a` | 5,000 | `cc81a4322193968a7b866024c713ee559496a20a12902b321b17ba1677c2ecdb` |
| 4 | `provider-b3d41999428df883` | 5,000 | `7a3d0b4ac5cf781fa6a731bbe4a29789eee85960dfc05c586caab30c75bb15e1` |
| 5 | `provider-8358d02c1ae05116` | 5,000 | `49d04b7f69044908a8aac272eb49355d5bb897ae4f24233aaac8e4eb8aa0642f` |
| 6 | `provider-d01a2bdda3b57d27` | 5,000 | `4b00916ccdf02ab3937fec543f939ae848343cd7cff5f24b18c947bd1620b0c9` |
| 7 | `provider-1f4a5018928767ee` | 5,000 | `9fb9a542e8799b36bee3562655deac97518ee820ce9814ee4b4bf2c067274011` |
| 8 | `provider-976662d43b4df7af` | 5,000 | `e041a103abd9463024b4ffd3006def998b982192b832240df18c736d527b5ed7` |
| 9 | `provider-34483804799d28fc` | 4,732 | `230f74354b849e8524cfd129b244fb7a5127276288b4ae31a53084e3acbdc009` |

All nine files have the same set of 2027 directory_lead plan IDs, matching
the nine current basket IDs with prefix 59025NH037 and endings
0110, 0111, 0113, 0115, 0117, 0118, 0119, 0120, 0121.
These plans already span 90 county listings.

The 44,732 reported rows are a sum across pages. No provider payload was
opened or independently hashed. The metadata cannot establish unique
providers, current address-level participation, assignment to a particular
county, billing identity, actual services or negotiated prices. No
additional listings or prices are credited.
